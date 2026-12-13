# Воспроизведение аудита

Это команды исторических экспериментов на нескольких деревьях.
Для полного продолжения действует [новая фиксация SHA и бюджета](follow-up.md).
Указанные в конце локальные пути Mutmut в новой среде отсутствуют;
их наличие в прежнем протоколе не подтверждает доступный кеш продолжения.

База `04d33f1392cd406a60faad0ee1410c3c7ed11487` имеет то же дерево
`fda6e71a4a571e1ff89ab37f9bbe7b3d8ecd968c`, что и финальная версия PR №80.
Для каждой версии и каждого независимого эксперимента нужна своя временная копия.
Команды рассчитаны на Bash, Linux, Python 3.13.9, Node 26.13.1 и pnpm 12.21.0.
Не переносить токены провайдера в рабочую копию. Все изменения окружения ниже
действуют только в текущей оболочке.

```sh
base=04d33f1392cd406a60faad0ee1410c3c7ed11487
work=$(mktemp -d)
git archive "$base" | tar -xC "$work"
cd "$work"
unset SAA_LLM__MODEL SAA_LLM__BASE_URL SAA_LLM__API_KEY
export SAA_MODE=test UV_CACHE_DIR="$work/.uv-cache" PNPM_HOME="$work/.pnpm-home"
uv sync --locked --project backend --python 3.13.9
export PATH="$work/backend/.venv/bin:$PATH"
pytest --collect-only -q --import-mode=importlib backend/tests
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend exec playwright test --list
```

Для времени использовать обычный проект без экспериментальных пакетов.
Повторять в обеих версиях с теми же workers и тем же отдельным каталогом
на протяжении серии. У каждого теста сохраняется собственная БД.

```sh
PYTEST_ADDOPTS=--durations=0 python -m tools.quality backend-integration --coverage
PYTEST_ADDOPTS=--durations=0 python -m tools.quality backend-integration --reuse --workers 0 -- backend/tests/integration/test_chat.py::test_manual_title_survives_late_answer_and_replay
python -m tools.quality integration-stop
python -m tools.quality e2e
```

## Mutmut

Запуск из backend меняет относительные пути. Ссылки в одноразовой копии
возвращают тестам реальные архивы, конфигурацию, launcher и фикстуры. Без
этого pytest останавливается при сборе статистики. Отключение сокетов
действует в unit и adapters, Unix-сокеты нужны asyncio.

```sh
cd "$work/backend"
uv pip install mutmut==3.10.0
export PYTHONPATH="$work"
export PYTEST_ADDOPTS="-o faulthandler_timeout=45"
for item in docs start.sh docker-compose*.yml .env.example .env.quality config scripts experiments
do
  ln -s "$work/$item" "$item"
done
mkdir -p backend mutants/backend
ln -s ../tests backend/tests
ln -s ../tests mutants/backend/tests
ln -s ../../docs mutants/docs
ln -s ../../config mutants/config
cat >>pyproject.toml <<'TOML'

[tool.mutmut]
source_paths = ["src/solution_architect_ai"]
also_copy = ["test_helpers"]
pytest_add_cli_args = ["--disable-socket","--allow-unix-socket","--import-mode=importlib"]
pytest_add_cli_args_test_selection = ["tests/unit","tests/adapters"]
TOML
mutmut run --max-children 2
mutmut export-cicd-stats
mutmut results --all true >results.txt
```

Для продолжения в той же копии повторить последние три команды, сохранив
`mutants/` на месте. Для другого дерева или после изменения общей фикстуры
использовать новую копию. `mutmut show ИМЯ` показывает конкретную подмену.
Отчёт `mutants/mutmut-cicd-stats.json` нужно читать вместе с полным списком
статусов, поскольку total включает ещё не проверенные мутации.

Для изолированного сравнения заменить последнюю строку TOML следующими
двумя и использовать `--max-children 1`. Между базой и правками отдельно
проверить базу без функции `test_config_rejects_output_budget_consumed_by_service_tokens`
и её единственного импорта LLMSettings в test_backend_value_invariants.py.

```toml
pytest_add_cli_args_test_selection = ["tests/unit/test_backend_invariant_contracts.py","tests/unit/test_backend_value_invariants.py","tests/unit/test_adaptive_context.py"]
only_mutate = ["src/solution_architect_ai/domain/values.py","src/solution_architect_ai/token_budget.py"]
```

Для настоящего Git использовать отдельную копию с установленным git и
следующей заменой той же строки. Запускать с одним дочерним процессом.

```toml
pytest_add_cli_args_test_selection = ["tests/infrastructure/test_architecture_git.py","tests/infrastructure/test_git_ref_guard.py"]
only_mutate = ["src/solution_architect_ai/infrastructure/git/git_objects.py"]
```

## StrykerJS

В копии frontend для полного прогона увеличить только время ожидания
инструментированной сборки. В vite.config.ts в объект test добавить
`testTimeout: 30000, hookTimeout: 30000,`. В src/test/setup.ts импортировать
configure из @testing-library/react и перед afterEach выполнить
`configure({ asyncUtilTimeout: 10000 });`. Исходный лимит dry run истёк
через пять минут. Во второй попытке истекло ожидание карточки эскиза
при восстановлении из индекса. Обычный CI использует штатные лимиты.

```sh
cd "$work/frontend"
pnpm add -DE @stryker-mutator/core@10.1.1 @stryker-mutator/vitest-runner@10.1.1
cat >stryker.config.json <<'JSON'
{"testRunner":"vitest","plugins":["@stryker-mutator/vitest-runner"],"vitest":{"configFile":"vite.config.ts"},"mutate":["src/**/*.{ts,tsx,js,jsx}","!src/**/*.test.{ts,tsx}","!src/test/**","!src/**/*test-fixtures.ts","!src/**/*test-network-fixtures.ts"],"reporters":["clear-text","progress","json","html"],"coverageAnalysis":"perTest","incremental":true,"concurrency":2,"dryRunTimeoutMinutes":25,"timeoutMS":10000}
JSON
pnpm exec stryker run
```

При прерывании послать один SIGINT процессу Stryker и дождаться записи
`reports/stryker-incremental.json`. В той же копии повторить
`pnpm exec stryker run`. В свежей копии той же базы сначала поместить
извлечённый файл в reports под тем же именем. При изменении окружения,
setup, транзитивных зависимостей или конфигурации начать в чистой копии.
Не переносить результаты базы в изменённое дерево без повторной проверки.

Адресный эксперимент выполнялся без изменений таймаутов в исходниках
Vitest. Заменить JSON целиком, запускать ту же команду. Сохранить
`reports/mutation/mutation.{html,json}` после каждого прогона.

```json
{"testRunner":"vitest","plugins":["@stryker-mutator/vitest-runner"],"vitest":{"configFile":"vite.config.ts"},"mutate":["src/shared/api/resources/model-export.ts"],"testFiles":["src/shared/api/resources/model-export.test.ts"],"reporters":["clear-text","progress","json","html"],"coverageAnalysis":"perTest","disableBail":true,"concurrency":1,"timeoutMS":10000}
```

Три состояния — база, база с двумя дополнительными проверками отсутствующего
Content-Type и ошибки 502, затем итоговый код и тесты. Отдельно на старом
коде запустить все семь сценариев командой
`pnpm exec vitest run src/shared/api/resources/model-export.test.ts`.
Ошибка на text/html-template останавливает dry run, поэтому этот сценарий
входит только в итоговое мутационное сравнение после исправления.

## Дополнительные проверки

Для проверки порядка файлов в Git использовать секцию предыдущего
Git-эксперимента, указать только
`pytest_add_cli_args_test_selection = ["tests/unit/test_git_object_encoding.py"]`.
Запустить `mutmut run --max-children 1 '*x_encode_tree*'` и экспортировать оба
отчёта. Из 98 мутаций модуля только 19 относятся к функции. Оставшиеся
79 записаны как not checked. Эталонный порядок проверяется независимо.

```sh
git init --bare -q "$work/oracle"
cd "$work/oracle"
blob=$(printf content | git hash-object -w --stdin)
tree=$(git mktree </dev/null)
printf '100644 blob %s\tb.txt\n040000 tree %s\ta\n100644 blob %s\ta0\n100644 blob %s\tb\n100644 blob %s\ta.txt\n' "$blob" "$tree" "$blob" "$blob" "$blob" | git mktree | xargs git ls-tree
```

Для независимой проверки перекрытия тестов на базе выполнить из корня.

```sh
pytest -q --disable-socket --allow-unix-socket --cov=solution_architect_ai.token_budget --cov=solution_architect_ai.config.models --cov-context=test --cov-report= backend/tests/unit/test_backend_{invariant_contracts,value_invariants}.py -k 'test_config_and_context_share_budget_boundaries or test_config_rejects_output_budget_consumed_by_service_tokens'
coverage json --show-contexts -o contexts.json
```

## Список чатов на PostgreSQL

В двух временных копиях backend с соответствующими тестами (before и after)
задать вместо основной секции следующие параметры.

```toml
[tool.mutmut]
source_paths = ["src/solution_architect_ai"]
also_copy = ["test_helpers"]
pytest_add_cli_args = ["--disable-socket","--allow-unix-socket","--allow-hosts=127.0.0.1,localhost","--import-mode=importlib","-k","pin_and_unpin_preserve_other_chat or pinned_list_and_updates_are_isolated_by_task or unknown_chat_and_invalid_input_are_rejected"]
pytest_add_cli_args_test_selection = ["tests/integration/test_chat.py"]
only_mutate = ["src/solution_architect_ai/persistence/queries.py"]
```

Из корня проекта с доступным Docker и Mutmut в PATH выполнить следующий код
в Python, указав пути к копиям. Контекст проекта создаёт и убирает свой
Compose-проект. Каждая проверка получает клон мигрированной БД.

```python
from tools.quality import ROOT, isolated_runtime, migrate, run
from pathlib import Path
with isolated_runtime(ROOT, integration_only=True) as runtime:
    migrate(runtime.backend)
    for name in ("before", "after"):
        project = Path("/tmp/pg-" + name)
        env = {**runtime.backend, "PYTHONPATH": str(project)}
        run(name, ["mutmut", "run", "--max-children", "1", "*list_chats__mutmut_*"], env, cwd=project / "backend")
```

В обеих копиях из backend выполнить `mutmut export-cicd-stats` и
`mutmut results --all true`. Сравнивать только строки list_chats.

Для третьей точки сравнения использовать тест из коммита ad3eb0b
в отдельной копии final, подставив в цикл `("final",)`.
В after тест из 2f9bc2b, в before исходный тест main. Изменения
синхронизации fake LLM не касаются выбранных операций.

Для основного прогона Mutmut использована поправка к двум дедлайнам
из ad3eb0b. Сначала воспроизвести исходную проблему в чистой копии,
затем в другой копии до запуска взять исправленный файл из Git
командой из исходного репозитория.

```sh
git show ad3eb0b:backend/tests/unit/test_worker_retry.py >"$work/backend/tests/unit/test_worker_retry.py"
```

Учитывать, что повторный запуск Mutmut после успешного сбора статистики
может использовать прежнюю карту тестов. При замене файла сохранённая
mutmut-stats.json была вынесена из mutants перед повторной проверкой.
Файлы генерации без выполненных мутаций остались на месте.

## Целостность анализа

Для сравнения selection-before и selection-after в секции Mutmut использовать
следующие строки вместо общей выборки и запустить с одним дочерним процессом.

```toml
pytest_add_cli_args_test_selection = ["tests/unit/test_application_result_policies.py"]
only_mutate = ["src/solution_architect_ai/application/internal/architecture/analysis/analysis_readiness.py"]
```

selection-before извлечён командой `grep '\.analysis_readiness\.' results.txt`
из основного прогона. В карте Mutmut для всех функций этого файла присутствовал
только указанный тестовый модуль. Для selection-after запущены все его тесты
в чистой копии.

В отдельной копии frontend без изменений таймаутов в конфигурации
адресного эксперимента задать `"mutate":["src/features/chat/chat.tsx:76-76"]`
и `"testFiles":["src/features/chat/chat.test.tsx"]`. Оставить disableBail,
отключить incremental. Запустить для обеих версий и сохранить отчёты отдельно.

HTML промежуточного результата общего запуска создаётся штатным HtmlReporter
той же установленной версии StrykerJS из сохранённого JSON, без изменения
данных. Выполнить из frontend.

```sh
node --input-type=module -e 'import {HtmlReporter} from "./node_modules/@stryker-mutator/core/dist/src/reporters/html-reporter.js"; import report from "./reports/stryker-incremental.json" with {type:"json"}; await new HtmlReporter({htmlReporter:{fileName:"stryker-partial.html"}},console).generateReport(report)'
```

## Полная инвентаризация Stryker

Частичный JSON не перечисляет ещё не запущенные варианты. Для получения
полного плана в отдельной копии исходного frontend с теми же настройками
инструментирования использован штатный event-recorder. Изменяется только
конфигурация этого дополнительного запуска. Ограничение testFiles сокращает
подготовку. Из плана использованы исключительно места и количество мутаций.
Поля покрытия и фильтры тестов в нём к основному прогону не относятся.

```sh
jq '.incremental=false | .reporters=["event-recorder"] | .eventReporter={"baseDir":"events"} | .testFiles=["src/shared/api/resources/model-export.test.ts"]' stryker.config.json > plan.conf.json
pnpm exec stryker run plan.conf.json
```

После записи onMutationTestingPlanReady остановить процесс. Сохранить этот
файл как generation-only-ts.json. Полный список с повторами и список
оставшихся мутаций по файлам можно получить из каталога распакованных данных.

```sh
jq -r '.mutantPlans[].mutant.fileName' generation-only-ts.json | sed 's|^.*/frontend/|frontend/|' | sort >all-ts
jq -r '.files|to_entries[]|.key as $path|.value.mutants[]|$path' stryker-incremental.json | sed 's|^|frontend/|' | sort >done-ts
comm -23 all-ts done-ts | uniq -c
grep ': not checked$' full-python.txt
```

## Возобновление Mutmut после правок

Перед заменой тестов в основной копии сохранить base-python.txt
и base-python.json штатными командами results и export-cicd-stats.
Из исходного репозитория скопировать только изменения unit и adapters.
Тесты интеграции в основной набор не входят.

```sh
git diff --name-only "$base" e094ea8 -- backend/tests/unit backend/tests/adapters |
while read -r path
do
  git show "e094ea8:$path" >"$work/$path"
done
cd "$work/backend"
mutmut run --max-children 2
mutmut export-cicd-stats
mutmut results --all true >full-python.txt
```

Инструмент обнаружил изменения пяти существующих файлов, собрал статистику
174 новых и изменённых случаев с учётом нового файла adapters, сбросил
1409 затронутых результатов и запустил чистую проверку. Все 568 файлов
исходников остались неизменными. При наличии отдельного архива состояния
mutmut-base.tar.gz его можно распаковать в backend перед повторным запуском
на той же версии, восстановив пути из первой секции. Архив состояния
не входит в Git. Без него доступны запуск с нуля и команды продолжения
в рабочей копии.

Для адресной проверки отмены в отдельных копиях e094ea8 и 1b8cf04 использовать
в секции Mutmut две строки вместо общей выборки.

```toml
pytest_add_cli_args_test_selection = ["tests/unit/test_structured.py"]
only_mutate = ["src/solution_architect_ai/application/internal/workflows/structured_output_generator.py"]
```

```sh
mutmut run --max-children 1 '*ǁgenerate__mutmut_7' '*ǁgenerate__mutmut_8' '*ǁ_invoke_once__mutmut_10'
```

## Изменения после PR №79

Выгрузить ec8379b вместо исходной базы в две свежие копии.
Отдельно из репозитория подготовить списки для изменения конфигураций.

```sh
git diff --name-only 04d33f1 cd23897 -- backend/src/ | sed 's|^backend/||' | jq -R . | jq -sc . > "$work/p03py"
git diff --name-only 04d33f1 cd23897 -- frontend/src/ | sed 's|^frontend/||' | grep -vE '(\.test\.|/test/|test-fixtures\.ts|test-network-fixtures\.ts|\.css$)' | jq -R . | jq -sc . > "$work/p03ts"
```

В backend сразу после добавления основной секции Mutmut и до запуска
дописать `printf 'only_mutate = %s\n' "$(cat "$work/p03py")" >>pyproject.toml`.
Запустить с --max-children 1. Архив содержит p03-python.txt и p03-python.json.
В frontend начать с основной конфигурации Stryker и увеличенных ожиданий
временной копии. Использовать отдельный каталог reports для каждого запуска.

```sh
jq --slurpfile paths "$work/p03ts" '.mutate=$paths[0] | .concurrency=1 | .vitest.related=false | .reporters+=["event-recorder"] | .eventReporter={"baseDir":"events-full"}' stryker.config.json >stryker.full.conf.json
pnpm exec stryker run stryker.full.conf.json
```

После прерывания этого пакета повторить команду в чистой копии. Для будущего возобновления использовать только его собственный incremental JSON,
не отчёт базы 04d33f1. Для полного нового прогона ec8379b использовать
исходные конфигурации с полными путями и чистыми каталогами. Это потребует
новых измерений после изменения исходников, включая общие схемы.

Для повторной проверки формы исправления цитаты использовать адресную
конфигурацию Stryker с disableBail и стандартными таймаутами Vitest
на ec8379b и в последней версии PR. Вместо путей model-export указать
`"mutate":["src/features/requirements/evidence-recovery.tsx:85-108"]`
и `"testFiles":["src/features/requirements/extraction-retry.test.tsx"]`.
Эта выборка проверяет точность ссылки и условия доступности сохранения.
Она не покрывает весь компонент.

## Конфликт порта тестового сервера

В checkout с историей Git и Docker использовать обычные locked-зависимости.
Из корня повторить на 135bf75 и после исправления. В PATH должен находиться
backend/.venv/bin. Команда открывает только локальный сокет и освобождает
его после завершения дочернего процесса. Если порт уже занят, запускать
тест без дополнительного слушателя.

```sh
PYTEST_ADDOPTS=--durations=0 python - <<'PY'
import socket
import subprocess
import sys
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 55440))
    sock.listen()
    print("Holding 127.0.0.1:55440", flush=True)
    sys.exit(subprocess.call([
        sys.executable, "-m", "tools.quality", "backend-integration",
        "--workers", "0", "--",
        "backend/tests/integration/test_evidence_recovery_upgrade.py",
    ]))
PY
```

Состояние повторного прогона Mutmut сохранено вне Git в рабочей среде
как `/workspace/shared/mutmut-resume.tar.gz`. В исходной копии
`/tmp/audit/backend` уже есть изменения тестов e094ea8 и конфигурация.
Для продолжения без повторной генерации при сохранённой среде выполнить
следующие команды.

```sh
cd /tmp/audit/backend
unset SAA_LLM__MODEL SAA_LLM__BASE_URL SAA_LLM__API_KEY
export SAA_MODE=test PYTHONPATH=/tmp/audit PATH="$PWD/.venv/bin:$PATH"
export PYTEST_ADDOPTS="-o faulthandler_timeout=45"
mutmut run --max-children 2
mutmut export-cicd-stats
mutmut results --all true >full-python.txt
```

При восстановлении из архива подготовить исходную копию с настройками
и заменой тестов e094ea8 выше. Распаковать архив из backend до mutmut run.
Рабочая среда может быть удалена. За её пределами понадобятся чистый запуск
Mutmut и сохранённые в PR отчёты для сравнения.

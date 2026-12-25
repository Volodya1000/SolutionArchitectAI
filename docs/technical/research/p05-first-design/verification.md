# Проверки исследования и границы доказательств

[Исследование](README.md) · [Аудит](audit.md) · [Будущий план тестов](implementation.md#план-проверки)

Продуктовый код не менялся. Проверенный application SHA:
`037b367c900e4474c911be63c777b4a8af0d1ce2` (`main` после #83).
P04 на `32c969d` читался через отдельный remote ref; его код не запускался
и не менялся. Production/runtime, PostgreSQL, Compose и браузерный E2E для нового
P05 не поднимались: функция ещё не написана. Зелёный unit-тест не считается K6.

Перед публикацией ветка обновлена на `main@c32778e` после #81. Перечитаны его
diff и [ограничения тестового аудита](../../evidence/full-test-audit/README.md).
Он меняет MIME-проверку скачивания HTML и тесты/инфраструктуру имитации;
исследованные backend analysis/proposal/Domain-контракты и входы не изменились.
214 тестов и JSON-замер остаются результатами `037b367`, не новыми прогонами.
Конфликт CHANGELOG разрешён с сохранением записи #81 и отдельным добавлением P05.

## Выполнено 13 декабря 2026

| Проверка                                                                                       | Фактический результат                                                                                | Что это доказывает                                                                                    |
| ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| Адресные unit по каталогу, design/data/interaction, preflight, acceptance и analysis integrity | **168 passed**, 4,76 с, pytest запрещает внешние сокеты                                              | Существующие pure contracts, fake generation и preview поддерживают описанную опору                   |
| Fake/evaluation unit и structured adapter                                                      | **46 passed**, 2,15 с, внешние сокеты запрещены                                                      | Сохранённые fixtures, независимость annotations от input, transport roles и decoder                   |
| Валидация `design-reporting-v1`, без `--real`                                                  | **9 cases**, `model_calls=0`, `semantic_acceptance=open`                                             | Фиксированные входы/пины/модели пригодны для проверки прежнего узкого агента                          |
| Штатный DocumentParser для A/B/C                                                               | 189/21/21 фрагмент, SHA совпали с pilot/cases.md                                                     | Исходники доступны и физические locators, в том числе DOCX table cells, воспроизводимы                |
| Текущий fake-agent contract с пустым каталогом                                                 | DR-01 с очищенными objects/relationships: **needs_input**, нет владельца/подтверждённых обязанностей | Даже после предоставления fixture view остаётся отдельный барьер каталога/owner; это не генерация P05 |
| Schema introspection StartProposal                                                             | Обязательны requirement_id, requirement_revision, view_id; scopes только три старых                  | Нет текущего публичного режима первоначального проекта на весь анализ                                 |

Всего завершились **214 тестов**, без платных LLM-вызовов.
Технические выводы не требуют считать fake ответ реальным проектом.
[Полный validation-only report](design-validation.json) и
[parser/schema/fake probe](current-contract-probe.json) сохранены рядом.

Первая попытка набора 168 в sandbox остановлена вручную: 38 passed, затем
asyncio ожидал selector без завершения, итог `KeyboardInterrupt` через 80,01 с.
Она не засчитывается успешной. Тот же набор вне sandbox с тем же запретом
внешних сокетов завершился за 4,76 с. После этого повторные успешные запуски
не выполнялись. Эта особенность среды не исправлялась в коде проекта.

## Команды

Зависимости установлены `uv sync --locked --project backend`, Python 3.13.9.
В Cloud использовались `UV_PYTHON_INSTALL_DIR=/workspace/.cache/p05-python`
и `uv --cache-dir /workspace/.cache/p05-uv`, чтобы не писать в read-only home.
Эти пути не добавлялись в конфигурацию репозитория. Для сети установки и
повтора asyncio-тестов использовалось разрешённое исполнение вне sandbox;
pytest во всех тестовых прогонах блокировал внешние сокеты.

На исходном коммите `037b367c` набор проектирования был в
`backend/tests/unit/test_design_core.py`. Для повторения с закреплёнными зависимостями
после переноса сценариев запускайте из корня те же проверки в каталоге `design`.

```sh
uv run --locked --offline --project backend pytest -c backend/pyproject.toml \
  backend/tests/unit/test_catalog_import.py \
  backend/tests/unit/design \
  backend/tests/unit/test_design_agent.py \
  backend/tests/unit/test_data_flows.py \
  backend/tests/unit/test_interactions.py \
  backend/tests/unit/test_proposal_preflight.py \
  backend/tests/unit/test_proposal_acceptance.py \
  backend/tests/unit/test_architecture_analysis_integrity.py \
  --disable-socket --allow-unix-socket -q -o faulthandler_timeout=30

uv run --locked --offline --project backend pytest -c backend/pyproject.toml \
  backend/tests/unit/test_fake_design.py \
  backend/tests/unit/test_design_evaluation.py \
  backend/tests/adapters/test_structured_adapter.py \
  --disable-socket --allow-unix-socket -q -o faulthandler_timeout=30

uv run --locked --offline --project backend python -m tools.design_evaluation \
  --output-dir .build/p05-research/design-validation
```

Output directory последней команды должен быть новым: сохранённые результаты
не перезаписывать. Никаких `--real`, реального endpoint или LLM-пробы не было.
Вызовы установки пакетов и чтения GitHub не являются LLM-прогонами.

### Воспроизведение parser и барьера каталога

Следующий офлайн-фрагмент повторяет существенную часть probe. Зафиксированные
locators/цитаты и список required fields находятся в JSON. У fixture намеренно
оставлен существующий named view: отсутствие view — более ранний отдельный
барьер, а здесь проверяется отсутствие каталога после него. Аннотация не входит
в вызов `design_answer`; источники A/B/C вообще не передаются fake-генератору.

```python
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from solution_architect_ai.application.internal.architecture.design.design_context import build_context
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from tools.design_evaluation.dataset import DATASET_ROOT, load_dataset
from tools.fake_llm.design import design_answer

inputs = (
    ("A", "docs/technical/evidence/example-live-audit/parts-i-ii.pdf", "application/pdf"),
    ("B", "docs/technical/pilot/inputs/rooms.md", "text/markdown"),
    ("C", "docs/technical/pilot/inputs/equipment.docx",
     "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
)
for key, name, mime in inputs:
    content = Path(name).read_bytes()
    parsed = DocumentParser().parse(
        uuid5(NAMESPACE_URL, "p05-document-" + key),
        uuid5(NAMESPACE_URL, "p05-version-" + key),
        content, Path(name).name, mime,
    )
    print(key, sha256(content).hexdigest(), len(parsed.fragments), parsed.parser_version)

case = load_dataset(DATASET_ROOT).cases[0]
model = replace(
    case.model, objects=(), relationships=(), decisions=(), selected_object_ids=(),
    views=tuple(replace(view, nodes=(), edges=(), groups=()) for view in case.model.views),
    scope=replace(case.model.scope, selected_object_ids=()) if case.model.scope else None,
)
context = build_context(
    model, case.input.selected_requirement, case.input.selected_view_id,
    "Предложить первый состав по требованиям.",
)
print(design_answer({"messages": [{"role": "user", "content": context.manifest_json}]}))
```

Это диагностический fixture, не новый продуктовый pipeline и не разметка для
реальной генерации A/B/C. Чистый parser ничего не пишет в БД/архитектурные refs.

## Прочитанные сохранённые реальные результаты

| Материал                                                                                                                                                                            | Вывод для плана P05                                                                                                                                                         |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Узкий design-agent, 2 декабря](../../evidence/stage6-json-fix-2026-12-02.md)                                                                                                       | Реальный accept/replay/publication получен с заранее подготовленной базой; 16/27 ready, 7 ошибок; native schema отвергалась Google, json_text не отменяет строгую валидацию |
| [P01, A1/B/C/A2 на одной сборке](../../evidence/pilot-P01/rehearsal-2026-12-12/README.md)                                                                                           | 60 реальных обращений; A1/A2 failed, B после ответов completed с неверной смысловой связью, C остаётся на вопросах; проект/схемы/архив не получены                          |
| [P04 README на frozen SHA](https://github.com/Volodya1000/SolutionArchitectAI/blob/32c969d3085736efb5e9ca34f69a3ecc799cc8f4/docs/technical/evidence/pilot-P04/README.md)            | Технический C после двух реальных ответов/restart готов к design entry; P05 не вызывался; общий semantic verdict отрицательный                                              |
| [P04 open findings](https://github.com/Volodya1000/SolutionArchitectAI/blob/32c969d3085736efb5e9ca34f69a3ecc799cc8f4/docs/technical/evidence/pilot-P04/review/p04-open-findings.md) | A evidence_invalid, ложные blockers B/C, недостоверные нормы/ссылки и незавершённые variants; нельзя принять текущую проекцию за окончательный контракт                     |
| [Design entry](../../evidence/design-entry/README.md), [данные](../../evidence/data-flows-stage11/README.md), [взаимодействия](../../evidence/interactions-stage12/README.md)       | Работают прежние инженерные маршруты с импортом/fake или ручной моделью; они не доказывают вывод первого состава реальной LLM                                               |

Исторические метрики приведены как результаты их собственных SHA/профилей;
это не новые прогоны на `037b367` и не общий процент качества.

Непосредственно перечитаны и исходные JSON #82 на frozen SHA, не только описание PR:

| Сохранённый run                                                                                                                                                                                              | Фактическое состояние                                                                                                                                    |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [final-A](https://github.com/Volodya1000/SolutionArchitectAI/blob/32c969d3085736efb5e9ca34f69a3ecc799cc8f4/docs/technical/evidence/pilot-P04/results/final-A.json), `b8b5adf4-fb43-4790-83be-5af85426741d`   | failed, 64 requirements, processed 189/189, coverage.complete=false, clarification не initialized, 0 вопросов                                            |
| [final-B](https://github.com/Volodya1000/SolutionArchitectAI/blob/32c969d3085736efb5e9ca34f69a3ecc799cc8f4/docs/technical/evidence/pilot-P04/results/final-B.json), `7bb12f29-a8a3-4edf-b6fd-0f9cea5d86b9`   | waiting_input, 12 requirements, 21/21, два открытых blocking вопроса                                                                                     |
| [final-C](https://github.com/Volodya1000/SolutionArchitectAI/blob/32c969d3085736efb5e9ca34f69a3ecc799cc8f4/docs/technical/evidence/pilot-P04/results/final-C.json), `e016da2b-98bb-48d1-bc53-a80fc026b167`   | waiting_input, 14 requirements, 21/21, два blocking вопроса, срок 24/48 ещё не разрешён                                                                  |
| [C-before-restart](https://github.com/Volodya1000/SolutionArchitectAI/blob/32c969d3085736efb5e9ca34f69a3ecc799cc8f4/docs/technical/evidence/pilot-P04/results/C-before-restart.json), тот же C после ответов | completed, cycle=0, resume_version=3, 14 requirements, два answers, mandatory_conflict_resolved=true; это последующее состояние C, не независимый повтор |

Количество обработанных фрагментов A не равно успешно завершённому анализу.
Эти записи нельзя автоматически импортировать в новые успешные fixtures P05,
заменив status: отрицательное evidence сохраняет свой исход.

## Не проверено на этом этапе

- Генерация/принятие P05 в приложении: реализации ещё нет.
- Новые PostgreSQL transactions, миграции, freshness race, browser E2E/restart
  именно P05: перечислены в будущем тест-плане.
- Качество нового packet/prompt на Gemini, реальное количество токенов/стоимость
  и повторяемость: нужны реализация и отдельное разрешение.
- Самостоятельный маршрут архитектора, K6 и приёмка P05/P04: статусы не менялись.

Документационные проверки выполнены: markdownlint-cli2 0.24.2 — 216 файлов после обновления базы,
0 ошибок; `tools.check_links` — успешно; Prettier 3.10.1 для новых Markdown/JSON
и `git diff --cached --check` — успешно. Проверены существование явно названных
test functions и отсутствие production-файлов/roadmap в staged diff.
Это самопроверка исследования, не независимое архитектурное ревью.
Обязательный GitHub Actions `verify` нужно читать на итоговом HEAD этого PR;
успешные прежние SHA не заменяют такую проверку. Полный локальный CI не повторяется.

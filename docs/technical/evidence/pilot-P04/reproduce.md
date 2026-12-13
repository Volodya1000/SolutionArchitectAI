# Воспроизведение P04

Команды выполняются из корня репозитория. Нужны Docker, Python/uv, Node и pnpm
из AGENTS.md. Для семантического эксперимента нужен настоящий разрешённый ключ,
переданный окружением серверного процесса. Не включайте shell tracing.

## Профиль и бюджет

```sh
export SAA_LLM__MODEL=gemini-3.1-flash-lite
export SAA_LLM__BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
read -rs -p 'Gemini API key: ' SAA_LLM__API_KEY
export SAA_LLM__API_KEY
uv sync --locked --project backend
docker run -d --name saa-p04-postgres -e POSTGRES_USER=solution_architect -e POSTGRES_PASSWORD=p04-isolated-only -p 127.0.0.1:55404:5432 postgres:18-alpine
uv run --locked --project backend python docs/technical/evidence/pilot-P04/stand.py --state .build/p04/local --database p04_local --port 8010
```

Если контейнер уже создан, достаточно `docker start saa-p04-postgres`. Это
изолированный тестовый пароль и loopback-порт. Production-данные не используются.
`stand.py` не печатает ключ, сохраняет SHA/dirty status и маскированный публичный
профиль. Перед прогоном проверить version.json: context 12288, output 6912,
temperature 0.2, approximate_chars_per_token 2, service_tokens 256, json_text,
concurrency 1, network_retries 1, validation_retries 2, max_total_requests 128,
deadline 1800, request_timeout 600, backoff 60. Несовпадение профиля не исправлять
увеличением лимитов; записать его и остановить сравнение.

В отдельном терминале, с тем же checkout:

```sh
uv run --locked --project backend python docs/technical/evidence/pilot-P04/series.py primary --state .build/p04/local
```

Каждому A/B/C создаётся отдельная чистая задача. В модель поступает только
исходный файл. `cases.md`, эталон и ответ пользователя не передаются. Скрипт
ждёт terminal status одного анализа перед запуском следующего. Любой failed
сохраняется. Для устойчивости после окончания всех фоновых review:

```sh
uv run --locked --project backend python docs/technical/evidence/pilot-P04/series.py repeat --state .build/p04/local
```

Это один повтор, не цикл до удачной генерации. Бюджет: одна основная тройка,
одна повторная тройка, одна копия B3 и ответы на фактически заданные вопросы C.
Новая попытка исправления должна иметь отдельный label, SHA и записанную причину.
Выполненные попытки, включая ранние отрицательные, находятся в results/index.md.

## Исторический baseline

Не переносить новый production-код в main. Сохранённый runner можно запустить
из отдельного checkout основной версии; его bootstrap использует текущую рабочую
директорию и установленный editable backend. Пути ниже не содержат ключей.

```sh
git worktree add --detach /tmp/saa-p04-baseline cd23897c36a24f6ee45d1558b620c4bb2d84641a
cp docs/technical/evidence/pilot-P04/stand.py /tmp/p04-stand.py
cp docs/technical/evidence/pilot-P04/experiment.py /tmp/p04-experiment.py
cd /tmp/saa-p04-baseline
uv sync --locked --project backend
uv run --locked --project backend python /tmp/p04-stand.py --state .build/p04/baseline --database p04_baseline_reproduction --port 8011
```

В другом терминале из baseline checkout последовательно:

```sh
uv run --locked --project backend python /tmp/p04-experiment.py baseline-A docs/technical/evidence/example-live-audit/parts-i-ii.pdf --state .build/p04/baseline --origin http://127.0.0.1:8011
uv run --locked --project backend python /tmp/p04-experiment.py baseline-B docs/technical/pilot/inputs/rooms.md --state .build/p04/baseline --origin http://127.0.0.1:8011
uv run --locked --project backend python /tmp/p04-experiment.py baseline-C docs/technical/pilot/inputs/equipment.docx --state .build/p04/baseline --origin http://127.0.0.1:8011
```

## Ответы C, новые редакции и footer

Сначала прочитать `.build/p04/local/primary-C.json`: выбрать настоящий открытый
UUID вопроса о двух сроках. Только после этого:

```sh
uv run --locked --project backend python docs/technical/evidence/pilot-P04/answer-cycle.py .build/p04/local/primary-C.json QUESTION_UUID 'Применяем 24 часа с момента подтверждения. Это решение заменяет срок 48 часов' --basis 'Ответ архитектора на противоречие исходного документа' --output .build/p04/local/C-answer.json --resume
```

`QUESTION_UUID` заменяется фактическим ID, не фиксируется в продукте. Если ещё
есть заданный вопрос об отказе склада, отдельно ответить ему текстом
`Не подтверждать новый резерв до ответа склада`; передать `--resume` последнему
ответу. Не отвечать вместо пользователя на другие вопросы. HTTP 409 сохраняется
как отрицательный результат, а не обходится SQL или искусственным допущением.

```sh
uv run --locked --project backend python docs/technical/evidence/pilot-P04/make-variants.py
uv run --locked --project backend python docs/technical/evidence/pilot-P04/experiment.py B3 .build/p04/variants/rooms-3s.md --state .build/p04/local --replace-record .build/p04/local/primary-B.json
uv run --locked --project backend python docs/technical/evidence/pilot-P04/footer-check.py .build/p04/variants/equipment-with-footer.docx --output .build/p04/local/footer.json
```

B3 отличается ровно одним байтом, исходный B не меняется. Проверяется прежний
GET результата и clarifications, точная новая версия/sha всех новых оснований,
история версий. Footer-проверка не делает LLM-вызовов: получает явный 422,
заменяет документ новой MD-версией с полным текстом/таблицей/footer и сравнивает
скачанные первоначальные байты.

## UI и технические регрессии

Frontend запускается через pnpm 12.21.0. Для обычного локального запуска можно
использовать штатный порт backend 8000. Для стенда 8010 создайте локальный
Vite config с proxy `/api` на `http://127.0.0.1:8010`, не меняя production config.

```sh
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend exec playwright install chromium
P04_UI_ORIGIN=http://127.0.0.1:5174 node docs/technical/evidence/pilot-P04/capture.cjs .build/p04/local/primary-A.json after-A
P04_UI_ORIGIN=http://127.0.0.1:5174 node docs/technical/evidence/pilot-P04/source-navigation.cjs .build/p04/local/primary-A.json after-A
uv run --locked --project backend python docs/technical/evidence/pilot-P04/summarize.py docs/technical/evidence/pilot-P04/results/baseline-A.json .build/p04/local/primary-A.json --output .build/p04/local/metrics.json
uv run --locked --project backend python -m pytest backend/tests/unit/test_requirement_inventory.py backend/tests/unit/test_answer_review_context.py backend/tests/unit/test_conflict_requirement_targets.py backend/tests/unit/test_clarification_evidence_closure.py backend/tests/unit/test_extraction_boundary_context.py -q
uv run --locked --project backend python -m tools.quality backend-static
```

PostgreSQL upgrade и recovery используют отдельную test database и fake HTTP
адаптер. Исторический SHA — `04d33f1392cd406a60faad0ee1410c3c7ed11487`,
протокол [P03 0027 → 0028](../pilot-P03/upgrade-0028.md).
В отдельном терминале запустить `FAKE_LLM_PORT=8055 uv run --locked --project backend python -m tools.fake_llm.server`, затем:

```sh
SAA_MODE=test SAA_DATABASE__HOST=127.0.0.1 SAA_DATABASE__PORT=55404 SAA_DATABASE__USER=solution_architect SAA_DATABASE__CREDENTIALS__PASSWORD=p04-isolated-only SAA_DATABASE__DATABASE=p04_template_test SAA_LLM__BASE_URL=http://127.0.0.1:8055/v1 SAA_LLM__MODEL=fake-chat SAA_LLM__API_KEY=fake SAA_LLM__CONNECTION_MODE=fake uv run --locked --project backend python -m pytest backend/tests/integration/test_evidence_recovery_upgrade.py backend/tests/integration/test_pr20_continuation_failure.py backend/tests/integration/test_extraction_retry.py backend/tests/integration/test_clarification_cycle_recovery.py -q
```

Обычный PR CI не использует платную модель. Полный список результатов и
ограничения — в README и review.

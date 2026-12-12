# P03: продолжение после ошибки основания

[PR #79](https://github.com/Volodya1000/SolutionArchitectAI/pull/79) · [Карточка](../../pilot/03-recovery.md) · [Контракт](../../extraction-retry.md) · [Измерения](measurements.json).

Архитектор может открыть сохранённый реестр и исходную редакцию, исправить точное место цитаты с причиной либо повторить сбойный шаг уточнений. Команда продолжает тот же LangGraph; готовые части не генерируются снова. Требования остаются кандидатами. K3–K5, FR-01/02/12, AC-02/18 проверены в границе восстановления, без полной предметной приёмки этих условий.

## Причина и минимальный повтор

В [историческом прогоне](../extraction-retry-live/README.md) Gemini склеила строку `30-дневное` с текстом другого PDF-фрагмента. Alias был известен, mapper не менял цитату, но она не являлась непрерывной подстрокой указанного фрагмента. Чтение, разбиение на 189 фрагментов, извлечение и нормализация 53 кандидатов были завершены. Остановилась проверка основания при формировании уточнения; готовых вопросов/ответов ещё не было. Валидатор сработал правильно.

На исходном main `b4e1e347ce7d28d53b066c823241d9c069805ba7` после #78 управляемый ответ воспроизводит тот же класс ошибки: дословная цитата соседнего фрагмента A приписана другому alias. Сохранены 8 частей / 189 синтетических кандидатов; после 11 вызовов — `evidence_invalid`, публичный retry закрыт (`error_not_retryable`). Это воспроизведение механизма, а не исторического сырого ответа. Склеенная цитата отдельно проверена unit-тестом: ручной перенос недопустим.

Новая команда использует прежний отложенный узел и кэш шагов. При ручной поправке меняется только fragment ID; сервер заново строит точный контекст и валидирует **весь** ответ. Совпадение текста допустимо только в том же файле/версии/SHA. Общие бюджеты и две явные попытки сохраняются. Неудачный payload и аудит автора/причины/старого и нового источника неизменяемы. Миграция `0028` аддитивная; каналы, стадии и ключи checkpoint не менялись. Проверка upgrade с исторического checkpoint не запускалась и не заявляется.

## Управляемый A: до и после

| До, исходный main | После поправки, restart и reload |
| --- | --- |
| ![До: повтор запрещён](baseline-A-before-1440-light.png) | ![После: тот же реестр](controlled-A-current-1440-light.png) |

На P03 отказ виден вместе с фазой, числом кандидатов и исходным местом. После перезапуска приложения выбраны допустимый фрагмент и причина; UI принял одну команду. Через **20,233 с** — `waiting_input`, те же 189 полных записей и ID, 8 частей. Исправленное окно взято из проверенного кэша. Дополнительно выполнены **98 fake HTTP** вызовов остальных уточнений/проверок: 32 `ClarificationSet` и 66 `SourceReviewVerdict`. Они ещё не были завершены до ошибки. Повторного извлечения нет.

Начальные 11 вызовов — 8 fake HTTP и 3 локальных подстановки ошибочного `ClarificationSet`; всего после продолжения 109 вызовов адаптера (106 HTTP + 3 управляемых). Это не оценка семантической сложности A. Гипотетический полный повтор с тем же оставшимся планом потребовал бы минимум 106 **дополнительных** HTTP вместо 98: ещё 8 завершённых извлечений. Он не запускался; это условная нижняя оценка по измеренным стадиям, не замер стоимости или времени Gemini.

Из ошибки до оригинала — один переход. Новая загрузка, полный анализ и ручная работа с JSON/SQL не нужны; старый путь продолжения был закрыт. Остаётся много вызовов проверки уточнений; их оптимизация и качество вопросов не входят в P03.

| Состояние | 1440×900: светлая / тёмная | 390×844: светлая / тёмная |
| --- | --- | --- |
| Ошибка и ручная поправка | [светлая](controlled-A-before-1440-light.png), [тёмная](controlled-A-before-1440-dark.png) | [светлая](controlled-A-before-390-light.png), [тёмная](controlled-A-before-390-dark.png) |
| Реестр после restart и reload | [светлая](controlled-A-current-1440-light.png), [тёмная](controlled-A-current-1440-dark.png) | [светлая](controlled-A-current-390-light.png), [тёмная](controlled-A-current-390-dark.png) |
| Реальный повторный отказ | [светлая](real-A-current-1440-light.png), [тёмная](real-A-current-1440-dark.png) | [светлая](real-A-current-390-light.png), [тёмная](real-A-current-390-dark.png) |

[Исходная редакция и окружение проблемного фрагмента](controlled-A-original.png). Кадры сняты с работающего приложения без подмены API. Компонентные кадры и дубли диагностических состояний исключены из публичной галереи.

## Настоящая Gemini и дополнение P01

Профиль #78 сохранён: `gemini-3.1-flash-lite`, `json_text`, context 12288, output 6912, прежний приватный backoff. Публичный digest `d63de52564e800aaf0e3b2b135621b07e0a302d4dee0501a31ab596c7ab98f7a`. В новые задачи загружены **только** A и C из [cases](../../pilot/cases.md), без эталона, критериев, ответов и соседних задач. Ключ не записывается в протокол.

| Измерение | A, PDF I–II | C, DOCX с таблицей |
| --- | --- | --- |
| Фрагменты / части | 189 / 8 | 21 / 1 |
| Кандидаты / с дословными цитатами | 53 / 52 | 13 / 13 |
| Первый проверенный кандидат, API | 34,080 с | 5,471 с |
| Наблюдение того же кандидата в UI | ≤248,259 с | ≤94,427 с |
| Первое конечное состояние / время | `failed` / 247,309 с | `waiting_input` / 94,380 с |
| Реальные вызовы первого прохода | 25, включая один отказ 429 | 23, включая один отказ 429 |
| Продолжение после restart | +1 `ClarificationSet`, итого 26 | Не требовалось |
| Повторное извлечение | 0 частей / 0 вызовов | 0 |
| Вопросы / ответы; покрытие уточнений | 0 / 0; 82/189 | 5 / 0; 21/21 |

UI-время — **верхняя граница**: строка проверялась после конечного состояния, первый paint непрерывно не измерялся. Полные времена установки, первой задачи, схем и архива этим проходом не измерялись. Токены успешных ответов: A с повтором 44 421 входных / 15 640 выходных, C 23 644 / 4 283; для 429 провайдер токены не вернул. Это не биллинговый отчёт.

Повтор A сохранил все 53 записи по JSON и не запускал 8 извлечений. Он снова остановился: `questions.0.requirement_ids: unknown dependent requirement`. UI различает неверную ссылку на требование, не выдумывает источник и не предлагает перенос цитаты. Второй разрешённый повтор не расходовался ради случайного успешного ответа. Для полного повторного анализа только извлечение снова потребовало бы наблюдавшиеся 8 вызовов; полная стоимость неизвестна. Положительная проверка измерителя осталась красной на этом live-результате.

На C первая цитата «Сотрудник подаёт заявку на один ноутбук.» точно совпадает с абзацем 4. Присутствуют отдельные цитаты про 24 и 48 часов и кандидат противоречия. Это наблюдения для P04, не оценка всех условий или корректности пяти уточнений. [Экран C](real-C-before-1440-light.png).

Первые препятствия переданы в [P04](../../pilot/04-requirements.md): неверный dependent requirement на A, проверка полноты/нормализации/смысла вопросов A/C. До проекта, схем и экспорта прогоны не доведены. P01 и итоговая приёмка MVP остаются открытыми; реализация P04 не начиналась.

## Стенд и воспроизведение

Windows Server 2022 / WSL2, Python 3.13.9, PostgreSQL 17.12, Node 26.13.1, pnpm 12.21.0, Edge 159.0.4402.55. Управляемое восстановление — `11a3b8f67866af3c35326d37b3865909ae3542f2`; финальный restart/readback и `*-current-*` — `0d300383bb4a73232bb10707963946aca46a9f18`. Последующее `5f50543` выделяет функции для лимита сложности без изменения алгоритма; 9 unit и 6 PostgreSQL тестов повторены. Исходные A/C измерены на рабочем срезе P03 до feature-коммита; первая A предшествует добавлению диагностики неверной ссылки. Эти времена не выдаются за benchmark окончательного SHA.

БД, Git и FileStorage изолированы для real, controlled и base. Рабочий P02 стенд, volumes, образы, кеши и профиль не изменены. Один первоначальный native-start имел readiness 503 из-за отсутствующей папки FileStorage; её создание исправило подготовку стенда. Остаточный [первый SQL acknowledgement-сбой #78](../pilot-P02/local-2026-12-12/README.md) не воспроизведён, причина не установлена. Таймауты не увеличены.

Из корня изолированного checkout:

```powershell
uv sync --locked --project backend
pnpm.cmd --dir frontend install --frozen-lockfile
uv run --locked --project backend python -m tools.quality backend-integration --workers 0 -- backend/tests/integration/test_extraction_retry.py backend/tests/integration/test_extraction_retry_guards.py backend/tests/integration/test_clarification_cycle_recovery.py backend/tests/integration/test_extraction_retry_migration.py
uv run --locked --project backend pytest -c backend/pyproject.toml backend/tests/unit/test_evidence_recovery.py --disable-socket
pnpm.cmd --dir frontend exec vitest run src/features/requirements/extraction-retry.test.tsx src/features/requirements/run-status-readability.test.tsx
pnpm.cmd --dir frontend exec playwright test e2e/extraction-failed-review.spec.ts e2e/extraction-retry.spec.ts
```

Browser-тесты выше используют синтетические API. Для настоящего приложения опубликованы параметризованные копии измерителей [stand.py](stand.py) и [measure.cjs](measure.cjs). Инфраструктуру поднимает обычный изолированный quality runtime из первой команды. Его localhost PostgreSQL/fake порты и файл пароля задаются ниже; `$profilePath` указывает на приватный `.env`. Значения секретов не передаются аргументами и не выводятся. Выбирай новые имена БД/каталоги.

```powershell
uv run --locked --project backend python docs/technical/evidence/pilot-P03/stand.py real --profile $profilePath --password-file $passwordFile --state .build/p03/real --database p03_real_new --database-port $postgresPort --port 8000
pnpm.cmd --dir frontend dev
node docs/technical/evidence/pilot-P03/measure.cjs real A
node docs/technical/evidence/pilot-P03/measure.cjs real C
```

Это команды в отдельных терминалах. Для controlled задай режим `controlled`, отдельные state/БД и backend-порт; `--fake-url` указывает опубликованный порт fake runtime. Укажи backend в локальном Vite proxy, URL UI — через `P03_UI_ORIGIN`. Ошибочный первый `ClarificationSet` вставляется на границе адаптера; прочие вызовы идут к HTTP fake. Останови только этот процесс, запусти с теми же параметрами и выполни `controlled A resume`. Для успешного **модельного** повтора вместо ручной привязки перед командой создай пустой `allow-retry` в state; записанный основной проход исправляет привязку без этого файла. Повторный отказ проверяется без файла. Baseline запускается с backend/frontend `b4e1e3` в отдельном checkout и своей БД. `real A inspect` / `controlled A inspect` лишь перечитывают API и reload, не вызывая LLM.

Сырые состояния остаются в игнорируемой `.build/p03`; опубликованы только агрегаты и нужные кадры. Параметризованный stand проверен запуском обеих сохранённых БД и повторным чтением после restart. Он не является частью production runtime.

## Регрессии и независимое ревью

| № | Обязательный сценарий | Доказательство |
| --- | --- | --- |
| 1 | Соседняя ошибочная цитата | Baseline A; `fail_adjacent_quote`, unit recovery |
| 2 | Исправление привязки | `test_adjacent_source_correction_survives_restart_and_preserves_failed_attempt`, неизменяемый SQL-аудит |
| 3 | Повтор сбойной части | `test_evidence_retry_preserves_saved_candidates_and_only_repeats_failed_questions` |
| 4–5 | Повторный отказ, два разрешённых повтора | `test_repeated_invalid_evidence_exhausts_only_two_explicit_retries` |
| 6–7 | Исчезновение/изменение оригинала | guards; оба варианта `test_worker_rechecks_original_after_source_correction_without_restarting_process` |
| 8 | Чужая задача/источник | guards и unit file/version/SHA; чужой источник не принимается |
| 9 | Двойной клик | Независимые SQL-транзакции и одна квитанция в manual-correction тесте |
| 10 | Потеря HTTP-ответа | Vitest remount + Playwright reload сохраняют точное тело; durable replay на PostgreSQL |
| 11 | Перезапуск между отказом и исправлением | Controlled A и реконструкция DI/LangGraph в retry tests |
| 12 | Требования, ответы, ID, источники | Точные parts/records; `test_evidence_retry_after_answer_review_preserves_answer_question_and_sources` |
| 13 | Нет повторной генерации готовых частей | Счётчики извлечения в тестах; измеренные 8 → 8 на A |

[Retry tests](../../../../backend/tests/integration/test_extraction_retry.py) · [guards](../../../../backend/tests/integration/test_extraction_retry_guards.py) · [цикл ответов](../../../../backend/tests/integration/test_clarification_cycle_recovery.py) · [unit](../../../../backend/tests/unit/test_evidence_recovery.py) · [миграция](../../../../backend/tests/integration/test_extraction_retry_migration.py) · [UI](../../../../frontend/src/features/requirements/extraction-retry.test.tsx) · [Playwright](../../../../frontend/e2e/extraction-failed-review.spec.ts).

Локально: 37 целевых unit, 30 интеграционных до review-правки; после неё 13 retry/cycle, затем 9 unit и 6 retry после выделения функций. UI: 18 целевых тестов. Playwright: 3 сценария с Axe, Enter для отправки, End/Home и фокусом последней строки, четырьмя сочетаниями ширины/темы и точным replay после reload. Горизонтального выхода страницы нет, таблица прокручивается локально. Сохранение темы проверяют существующие E2E. Приёмка архитектором не проводилась; автоматизация и просмотр кадров разработчиком не заменяют её.

Ruff/format, strict Mypy, Pylint, 15 import contracts, complexity, frontend lint/typecheck/build и `api:check` выполнены. Полный локальный Linux backend-static выявил превышение числа локальных переменных; CI — два превышения сложности. Функции разделены без ослабления правил. Первый frontend CI выявил устаревшую общую fixture: добавлены поля API без изменения assertions. Windows общий UI-прогон: 498/500, два сбоя в неизменённых app/workspace тестах; адресно workspace прошёл, app упёрся в прежние 5 секунд. Таймаут не увеличивался. Официальный frontend CI после правки прошёл 500 тестов. Окончательные mandatory jobs и полный HEAD фиксируются в PR #79; старый зелёный SHA не считается проверкой последнего коммита.

Независимые design-check и code review выполнены в отдельных worktree. Найден один Important: preparation ручной привязки оставлял контекст в памяти worker. Удаление/изменение файла после принятия команды позволяло использовать старый контекст. Два PostgreSQL теста сначала упали (`waiting_input` вместо отказа). В `finally` теперь освобождается контекст; оба проходят с `document_file_missing` / `document_file_corrupt`, без новых вызовов модели. Записи требований сохраняются, источники получают `unverified` с точной причиной. Critical замечаний не найдено. [Краткий протокол ревью](review.json).

Остаток: вероятностные ошибки Gemini и семантическая полнота — P04; первый SQL-сбой и человеческая проверка установки — P02/P01. P03 не меняет парсеры, промпты, модель, лимиты или Docker-кеш. Для отката приложения сохрани БД/файлы; миграцию с историей отказов не откатывай без backup. Merge выполняет владелец после рассмотрения PR.

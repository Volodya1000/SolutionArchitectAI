# Шаг 08a: публикация и чтение репозитория

Область: D02 (репозиторий выбранной задачи) и D14 (публикация и история).
Основа реализации — `bdaacbc`. Сверен основной интерактивный макет
`6db3acd`, `prototypes/desktop/index.html` на `127.0.0.1:9184`, включая раздел
«Публикация» и диалог репозитория. Снимки экрана не являются доказательством проверки.

## Поведение

- `/repository` и `/tasks/:taskId/repository` показывают текущего кандидата,
  введённую человеком причину, ожидаемый HEAD и подтверждённый исход команды 4B.
- Рабочая ветка отделена от main. Видны сохранённый HEAD задачи, наблюдаемый HEAD
  Git, наблюдаемый main и закреплённая база задачи. Доступна именно закреплённая
  база main; изменившийся внешний SHA не становится разрешённым снимком автоматически.
- После потери ответа команда сохраняется в сессии. Проверка или повтор использует
  прежние `operation_id`, версию, причину и HEAD. Новая команда заблокирована до
  подтверждения исхода. Квитанция проверяется по задаче, операции и версии.
- История содержит первоначальную причину, автора, время, ожидаемый и наблюдённый
  HEAD операции, результат Git, стадию и состояние восстановления. Расхождение Git
  и SQL блокирует новую публикацию и объясняет сверку с журналом и восстановление базы.
- Прошлые черновики и опубликованные SHA доступны для чтения. Произвольный путь
  пользователя не передаётся Git: сервер читает только разрешённое дерево формата
  модели после проверки SHA, структуры, workspace и доступа задачи.
- Карточка предложения сохраняет команды и схемы; из неё можно открыть историю задачи.
  Публикация прошлой редакции, согласование и слияние относятся к следующим шагам.

## Воспроизводимые проверки

Использованы Node `26.13.1`, pnpm `12.21.0`, Python `3.13.9`, PostgreSQL 17 и Git.
Изолированный шаблон `sa_step08a_regression_test` (runtime — `sa_step08a_test`),
PostgreSQL `127.0.0.1:5433`, fake LLM
`http://127.0.0.1:9183/v1`. Интеграционные тесты создают отдельную БД из мигрированного
шаблона и используют отдельные временные Git/FileStorage.

```sh
export SAA_MODE=test
export SAA_DATABASE__HOST=127.0.0.1
export SAA_DATABASE__PORT=5433
export SAA_DATABASE__DATABASE=sa_step08a_regression_test
export SAA_DATABASE__CREDENTIALS__PASSWORD=local-development-only
export SAA_LLM__BASE_URL=http://127.0.0.1:9183/v1
uv run --locked --project backend python -m solution_architect_ai.di.migrate
uv run --locked --project backend pytest \
  backend/tests/integration/test_repository_history.py \
  backend/tests/integration/test_repository_accept_publish.py \
  backend/tests/integration/test_architecture_publication_api.py -q --tb=short
uv run --locked --project backend python -m tools.quality backend-static
pnpm --dir frontend typecheck
pnpm --dir frontend exec eslint \
  src/features/repository src/shared/api/resources/repository.ts src/shared/storage/stored-command.ts \
  src/features/chat/pending-command.ts src/features/proposals/review/proposal-publication.tsx \
  src/app/app.tsx src/pages/workspace/workspace.tsx src/pages/workspace/workspace-content.tsx \
  src/pages/workspace/workspace-navigation.tsx
pnpm --dir frontend exec vitest run \
  src/features/repository/repository.test.tsx \
  src/features/proposals/review/proposal-publication.test.tsx --no-coverage
pnpm --dir frontend build
pnpm --dir frontend api:check
SAA_APP_URL=http://127.0.0.1:9188 pnpm --dir frontend exec playwright test \
  repository-layout.spec.ts --reporter=list
```

`test_repository_accept_publish` проходит настоящий HTTP accept карточки предложения:
до отдельной публикации Git прежний, после неё повтор возвращает ту же квитанцию и SHA,
main прежний. `test_repository_history` публикует две разные редакции, читает файлы первой,
проверяет причины и порядок журнала, отказ для неизвестного SHA и изоляцию соседней задачи.
Изменение ref вне SQL сохраняет обе записи журнала и возвращает разные HEAD.
Компонентные проверки открывают исторический черновик и базу main, проверяют сохранение
исходной команды после сетевой ошибки и видимую блокировку при расхождении HEAD.

## Ручной проход

На собственном локальном runtime (`9187` backend, `9188` frontend) с реальными
PostgreSQL/Git введена причина и нажаты Tab → Enter для публикации редакции №2.

- Исходный main: `826edab34170d8898ff3f0cbec2085646d5f44e7`.
- Опубликованный №1: `291285532e42a3686046b065e4f9c07747a61588`.
- Опубликованный №2: `663672aac132ff8205a08586cccfb5a52e29d06b`.
- main прежний; история показывает введённую причину №2, первоначальную причину №1,
  ожидаемый HEAD №2 равен SHA №1, наблюдённый HEAD №2 равен SHA №2.
- `model.json` №1 содержит «Первоначальное решение архитектора», №2 —
  «Уточнённая рабочая редакция». Обе редакции открываются отдельными действиями.

`repository-layout.spec.ts` проверен на Chromium: 1440×900, 390×844 и 360×800,
светлая и тёмная темы. Длинный русский текст, SHA и файлы не расширяют страницу;
Tab достигает публикации, Enter открывает read-only снимок, меню возвращает фокус
после Escape. Axe не нашёл нарушений во всех шести сочетаниях. Снимки и trace отключены.
Локальная команда использовала эквивалентную конфигурацию с
`launchOptions.executablePath=/usr/bin/chromium` через `/tmp/sa08-playwright.config.mts`.

Итог локальных проверок: 4 целевых PostgreSQL/Git-теста, `backend-static`,
типизация и ESLint frontend, 26 компонентных тестов публикации/истории, production build,
форматирование и `api:check` прошли. Первая попытка интеграционной группы стартовала
до завершения миграции; затем runtime занял шаблон БД. Чистый отдельный шаблон
устранил обе причины; финальная группа прошла целиком.

Проверена чувствительность регрессии `replaces an uncertain network error`: временное
возвращение сетевого предупреждения после успешной квитанции уронило тест на видимом
`role=alert`. После восстановления обработчика тест вновь прошёл. Временная мутация
не входит в коммит.


## Общий путь с шагом 06

Шаг 06 интегрирован в эту ветку вместе с финальными правками требований, источников,
вопросов и обсуждений. Маршруты `/questions`, `/proposals` и `/repository` сохранены
в одной области задачи; постоянная карточка принятого предложения ведёт в репозиторий
этой же задачи. Команда публикации остаётся существующей командой 4B.

`repository-publication.spec.ts` проходит весь путь без демонстрационного импорта модели:
загрузка собственного BRD, извлечение, принятие анализа №1, пользовательский каталог №2,
предложение и его явное принятие в №3. До отдельной публикации Git остаётся прежним.
Ответ браузеру обрывается после успешного настоящего POST. После перезагрузки кнопка
«Проверить / повторить публикацию» читает исходную операцию; повтор полного первоначального
POST возвращает ту же квитанцию и SHA. В журнале ровно одна публикация. Digest принятого
черновика не изменяется; исторический №2 и опубликованный №3 открываются для чтения.

[Минимальные версии, ID и SHA](combined-verification.json). Полученный commit:
`6b6723494e06200c406ae53af5d5b6de9ad701ee`; main до и после:
`826edab34170d8898ff3f0cbec2085646d5f44e7`. Сценарий прошёл за 13,3 с на runtime
с профилем fake-chat: контекст 65536, ответ 16384, 1 символ на токен. При старом меньшем
контексте генерация корректно остановилась с `context_too_large` без принятия и публикации.

```sh
DESIGN_ENTRY_DISPOSABLE_RUNTIME=1 PLAYWRIGHT_EXECUTABLE_PATH=/usr/bin/chromium \
  pnpm --dir frontend exec playwright test repository-publication.spec.ts \
  --config /tmp/sa08-playwright.config.mts --reporter=list
```

Для совмещённой SQL/Git-регрессии дополнительно выполнен
`backend/tests/integration/test_design_entry_api.py`: все 9 тестов общей группы прошли.
Большой синтетический fixture этой группы использует 2 символа на токен, отдельно от
профиля реального UI-сценария. Перенос чтения списка редакций в `PublicationStore`
сохранил проверку задачи и общий mapper неизменяемых редакций, не расширяя публичный
контракт импорта каталога и не ослабляя Pylint.

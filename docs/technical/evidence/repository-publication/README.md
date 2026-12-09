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
Изолированная БД `sa_step08a_test`, PostgreSQL `127.0.0.1:5433`, fake LLM
`http://127.0.0.1:9183/v1`. Интеграционные тесты создают отдельную БД из мигрированного
шаблона и используют отдельные временные Git/FileStorage.

```sh
uv run --locked --project backend python -m solution_architect_ai.di.migrate
uv run --locked --project backend pytest \
  backend/tests/integration/test_repository_history.py \
  backend/tests/integration/test_repository_accept_publish.py \
  backend/tests/integration/test_architecture_publication_api.py -q --tb=short
uv run --locked --project backend python -m tools.quality backend-static
pnpm --dir frontend typecheck
pnpm --dir frontend exec eslint \
  src/features/repository src/shared/api/repository.ts src/shared/ui/stored-command.ts \
  src/features/chat/pending-command.ts src/features/chat/proposal-publication.tsx \
  src/app/app.tsx src/pages/workspace.tsx src/pages/workspace-content.tsx \
  src/pages/workspace-navigation.tsx
pnpm --dir frontend exec vitest run \
  src/features/repository/repository.test.tsx \
  src/features/chat/proposal-publication.test.tsx --no-coverage
pnpm --dir frontend build
pnpm --dir frontend api:check
```

`test_repository_accept_publish` проходит настоящий HTTP accept карточки предложения:
до отдельной публикации Git прежний, после неё повтор возвращает ту же квитанцию и SHA,
main прежний. `test_repository_history` публикует две разные редакции, читает файлы первой,
проверяет причины и порядок журнала, отказ для неизвестного SHA и изоляцию соседней задачи.
Изменение ref вне SQL сохраняет обе записи журнала и возвращает разные HEAD.
Компонентные проверки открывают исторический черновик и базу main, проверяют сохранение
исходной команды после сетевой ошибки и видимую блокировку при расхождении HEAD.

## Ручной проход

На собственном локальном runtime (`9187` backend, `9188` frontend) открыты две редакции
и публикация первой с реальными PostgreSQL/Git. Проверяются ввод причины, публикация
текущей версии, чтение старого и текущего снимков, клавиатура и отсутствие горизонтального
переполнения на desktop/mobile в обеих темах. Итоговые наблюдения записываются в PR.

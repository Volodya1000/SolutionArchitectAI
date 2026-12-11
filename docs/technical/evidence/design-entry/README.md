# Шаг 06: проверка входа в проектирование

Проверена объединённая реализация `e05d76e` с шагами 03, 04 и 05.
[Числа и отпечатки](verification.json) ·
[Воспроизводимый сценарий](../../../../frontend/e2e/design-entry.spec.ts).
Полные runtime-ответы остаются в локальном выводе теста, вне Git.
Снимки экрана не используются как доказательство сохранения или решений.

В пустой задаче через браузер загружен синтетический длинный BRD, явно заданный
в тесте. Реальное извлечение и ссылка из завершённого анализа закрепили
run/cycle/resume. Импорт создал Ч1 с исходными источниками; загруженный каталог
и выбранный по имени состав первого вида создали Ч2. Подготовительного
`tools.design_demo prepare` нет; входные UUID создаются тестом при загрузке.

Первый diff содержит назначение ответственности и добавление компонента в вид.
Отказ с причиной сохранил Ч2, digest и Git HEAD. Отдельное предложение исправлено
дочерним; постоянная ссылка на дочернюю карточку остаётся после `superseded`
родителя. Принятие создало ровно Ч3. Повтор accept вернул ту же квитанцию без Ч4.
Устаревший diff получил `stale`, без `accept` и без новой редакции. Это штатный
ответ протокола 6B с HTTP 200; новая команда к терминальной карточке даёт конфликт.

Проверены точная версия BRD, та же карточка в исходном обсуждении, фокус и
клавиатура. Закрытая тема не предлагается для генерации, возобновление сохраняет
историю. На 1440, 390 и 360 px в обеих темах горизонтального переполнения нет.
При обычном входе в заполненную задачу первое название находится в первом
viewport: y=245,94 на 1440×900 и y=309,73 на 390×844. Подготовка раскрывается
явно; вход с run/chat и пустой список сохраняют быстрый путь создания.

Гонка чтения каталога воспроизведена отложенным File.text() с теми же байтами:
поздний первый файл заменял второй. После sequence guard поздние успех и ошибка
не меняют последний выбор; узкий тест упал до правки и проходит после неё.

Свежие сессии API и PostgreSQL подтвердили три редакции, одну квитанцию каталога,
одну квитанцию принятия дочернего предложения и связь анализа с Ч1.
Ранее созданный комплект после перезапуска backend сохранил квитанции, digest и HEAD.

## Воспроизведение

Нужны запущенная сборка, отдельная PostgreSQL, FileStorage и Git, а также
подготовленный пустой репозиторий проекта. Модель — локальный HTTP fake LLM
из `tools.fake_llm`; это проверка протокола, не предметная оценка реальной LLM.
Тест сам создаёт задачу и выполняет предметные действия через UI/API.

```sh
DESIGN_ENTRY_DISPOSABLE_RUNTIME=1 \
SAA_APP_URL=http://127.0.0.1:9267 \
PLAYWRIGHT_EXECUTABLE_PATH=/usr/bin/chromium \
pnpm --dir frontend exec playwright test e2e/design-entry.spec.ts --reporter=line --workers=1
```

Результат: 1 тест, 52,5 с. Подробный JSON остаётся локально в `frontend/test-results/`.

```sh
uv run --locked --project backend pytest \
  backend/tests/unit/test_catalog_import.py \
  backend/tests/integration/test_design_entry_api.py \
  backend/tests/integration/test_proposals_api.py::test_index_links_exact_card_message_and_ignores_ordinary_text \
  backend/tests/integration/test_proposals_store.py::test_task_and_chat_isolation_hides_attempts_in_shared_workspace \
  backend/tests/integration/test_architecture_analysis_snapshot.py::test_partial_extraction_cannot_be_accepted_as_a_complete_snapshot -q

pnpm --dir frontend exec vitest run --maxWorkers=1 \
  src/features/proposals/proposals.test.tsx \
  src/features/proposals/review/proposal.test.tsx \
  src/features/proposals/review/proposal-fidelity.test.tsx \
  src/features/requirements/run-result-refresh.test.tsx \
  src/pages/workspace/workspace-navigation.test.tsx
```

Результаты: 20 backend и 54 frontend тест. Integration запущен на новом шаблоне
с head `0025_catalog_imports` после `0024_brd_addendums`; runtime использует другую
базу. TypeScript и production build прошли. Обратимая мутация guard неизвестного
объекта уронила тест; после восстановления все 12 unit tests прошли.
Окончательные общие проверки принадлежат CI PR.

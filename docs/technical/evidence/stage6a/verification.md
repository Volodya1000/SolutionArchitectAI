# Инженерная проверка 6A, 1 декабря 2026

База main: `859d118b5eb81a1956a5189378915809e72eeb57` (PR #32).
Предшествующее исследованное дерево: `53f5d4e6f15d628f582bdc0521c377c0df1034b3`.
Основной браузерный путь проверен после продуктовой правки `989b5ad`.
Последующая CI-проверка обнаружила отсутствие клавиатурного фокуса у scrollable
истории после добавления панели предложений. История получила именованный region
и tab stop; оба упавших браузерных теста повторно прошли локально (25.5 s).

## Наблюдавшийся результат

Playwright прошёл обычный чат, выбор R-01 и именованного вида, явное подтверждение
цитаты, получение ready, источники R-06 и ARCH-02, открытие исторической версии
документа с выделенным и сфокусированным фрагментом, полный diff, отклонение,
перезагрузку, новый вариант и дочернее исправление. Использовались настоящие
PostgreSQL, Git и файловое хранилище, а LLM — детерминированный HTTP fake.

До предложения, после отказа и после исправления:

- Черновик: V2.
- Digest: `fe7d29f605ab0a4bb315d07f4c9f9651cd2673347abfb614f9a3ffb59238764f`.
- HEAD: `ffd143fd41b6ce2d7dfa75a8ada172e9e055b55d`.

Вариант `eb9aadae-1e27-41b7-97a7-1b88dde2522f` сохраняет исходный запрос,
источники, точный diff и отказ с причиной, автором и временем.
Кандидат добавляет один Decision и один visual node существующего загрузчика;
нового объекта каталога и связей нет. Дочерний вариант имеет собственные ID,
review digest и diff. Родитель недоступен для принятия.

Артефакты: [база](baseline.json), [ready](ready.json), [отказ](rejected.json),
[исправление](revised.json), изображения [ready](ready.png), [отказа](rejected.png)
и [исправления](revised.png). Все сведения синтетические.

## Выполненные проверки

| Проверка | Наблюдавшийся результат |
| --- | --- |
| Backend unit и adapters | 870 passed, 1 Windows-only skip |
| Регрессии import-analysis, source pins и предложений | 47 passed |
| Предложения на новой БД с миграцией с нуля, после audit-правки | 26 passed |
| Backend-static: Ruff, Mypy, Pylint, Bandit, import-linter, WPS231 | Passed |
| Frontend: ESLint, Prettier, TypeScript | Passed |
| Frontend Vitest с coverage | 166 passed; statements 93.02%, branches 86.28% |
| Production frontend build | Passed; предупреждение размера bundle сохранено |
| Сгенерированные OpenAPI/TypeScript/Zod | `api:check` passed |
| Playwright с настоящим API, PostgreSQL, Git и fake | 1 passed, 29.5 s |
| Темы, Axe и scoped source discussion после исправления keyboard focus | 2 passed |
| Независимое ревью | Три важных замечания воспроизведены и исправлены |

Ревью выявило потерю неизвестных условий, неверную классификацию фактов анализа
и ошибку длинной цитаты правила. Регрессии проверяют сохранение неизвестных
условий, exact question/answer/risk identities, статус допущения, автора и время,
а также bounded exact quote и ноль вызовов для детерминированного вопроса.

Команды: `pytest backend/tests/unit backend/tests/adapters -q`, адресные
`test_proposals_store.py`, `test_proposals_api.py`,
`test_architecture_analysis_snapshot.py`, `test_architecture_source_pins.py`;
`uv run --locked --project backend python -m tools.quality backend-static`;
frontend `lint`, `format:check`, `typecheck`, `test`, `build`, `api:check`;
`STAGE6_DISPOSABLE_RUNTIME=1 pnpm --dir frontend exec playwright test e2e/proposals.spec.ts`.
Для Chromium в этом стенде задавался `PLAYWRIGHT_EXECUTABLE_PATH=/usr/bin/chromium`.

## Границы результата

Демонстрация дважды подготовлена через настоящие upload/extraction/import-analysis
и публикацию; повтор сохраняет прежние ID и не вызывает LLM.
[Подробности](../design-demo-preparation-2026-12-01.md).
Контейнерная сборка локально не запускалась: Docker в окружении отсутствует.
Миграции и API проверялись на отдельном локальном PostgreSQL и собственных roots.
CI на `043e635` успешно выполнил Docker builds, backend integration, coverage,
frontend, backend-static, unit, repository и security/contracts. Его два
accessibility-провала исправлены описанной keyboard-правкой; окончательный CI
для нового head отслеживается в PR #33.

[Проверка набора](dataset-validation.json) содержит девять кейсов и ноль модельных
попыток. Локальный real-LLM endpoint не предоставлен; 27 реальных наблюдений,
сквозной путь с реальной LLM и предметное заключение архитектора **не получены**.
Смысловая приёмка открыта. Fake и CI её не заменяют. Принятие и отдельная
публикация относятся к зависимому 6B; автоматического merge нет.

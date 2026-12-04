# Инженерная проверка 6B, 1 декабря 2026

Зависимая ветка от 6A (`40a00ec`). Проверка браузерного пути выполнена на
`33b82b3` с финальным тестом `e17b97e`; последующие изменения — отчёт и артефакты.
Использовались настоящий PostgreSQL 16.2, Git, FileStorage и PlantUML 1.2026.10;
модель — детерминированный HTTP fake. Все данные синтетические.

## Наблюдавшийся результат

Playwright: **1 passed, 16.4 s**. После успешного SQL commit первый HTTP-ответ
accept намеренно потерян. Перезагрузка и повтор с тем же operation ID восстановили
принятие: создан ровно V3, V4 отсутствует, HEAD остался прежним. Отдельная команда
публикации создала один дочерний Git commit; чтение сохранённой операции вернуло
тот же receipt.

| Состояние | Наблюдавшаяся идентичность |
| --- | --- |
| Исходный черновик | V2, `fe7d29f605ab0a4bb315d07f4c9f9651cd2673347abfb614f9a3ffb59238764f` |
| Исходный HEAD | `ffd143fd41b6ce2d7dfa75a8ada172e9e055b55d` |
| Принятый черновик | V3, `f6c37efd96b126a0d0d6e223e8e83d6f6b593eb5a283bf9ab4233d75d9264e2b` |
| Опубликованный HEAD | `1cfb8a15ce27040a3d1957ffedd2382dc46500f1`, родитель — исходный HEAD |
| Digest опубликованного снимка | `a84907a6af606fce0b895144299edb099cbeef0dbd4be539c97b91f77825de19` |

Принятая SQL-модель целиком равна сохранённому ready-кандидату, включая ID.
Существующий загрузчик `6043f538-2ac6-5058-a909-62cd94622165` получил один visual
node `f25f9316-4349-5ddf-8345-580703457d39`. Существующие элементы сохранены.

Публикация использует существующий контракт 4B: повторно проверяет источники
и структуру, затем фиксирует производный снимок с дополнительными `checks`
и `check_report`. Поэтому digest публикации отличается от digest принятого
черновика. Тест отдельно доказывает полное равенство остальных полей, сохранение
старых проверок и append-only изменение отчёта; статус approval не меняется.
UI перед отправкой и при восстановлении сверяет SHA-256 исторического V3
с acceptance receipt и отдельно проверяет идентичность publication receipt.

Три настоящих SVG закреплены за исходной Git-версией, принятым V3 и новой
Git-версией. Проверены SHA-256 SVG, метаданные, манифесты и полный граф.
У диаграмм V3 и новой публикации совпадает тело графа, различаются комментарии
версии и digest. Перезагрузка сохраняет четыре сообщения истории.

Артефакты: [ready](proposal-ready.json), [восстановленное принятие](acceptance-recovered.json),
[полные модели до/после](architecture-transition.json), [publication receipt](publication-receipt.json),
[диаграммы и проекции](diagram-comparison.json); снимки [принятия](accepted.png),
[публикации](published.png), [новой диаграммы](diagram.png).

## Выполненные проверки

- Backend unit и adapters: **881 passed, 1 Windows-only skip**, 24.21 s.
- Backend-static: Ruff, Mypy, Pylint, Bandit, шесть import contracts и WPS231 — passed.
- Frontend: ESLint, TypeScript, Prettier и **186 Vitest-тестов** — passed;
  coverage statements 93.23%, branches 86.56%. Build и `api:check` — passed;
  сохранено предупреждение размера bundle.
- 40 PostgreSQL-регрессий на новой БД с миграцией 0017: acceptance, rollback,
  гонки, replay, source freshness, immutable payload и совместимость 6A.
- 13 тестов настоящего Git ref guard: независимый writer блокируется до
  завершения SQL-транзакции; исключения и отмена освобождают guard.
- Независимое ревью acceptance/ref guard: Critical/Important замечаний нет.
- Дополнительные проверки snapshot генерации сохраняют отрендеренные начальные
  сообщения, response schema и версии контракта без ключей и reasoning.

CI обнаружил ложное spelling-срабатывание на `n_<32 hex>` внутри JSON-снимка
PlantUML. Для JSON добавлено исключение только этого полного формата generated
identifier. Отрицательная проба подтверждает, что обычное слово с той же
опечаткой по-прежнему отклоняется; наблюдавшиеся ID и артефакты не изменены.

Команды: `pytest backend/tests/unit backend/tests/adapters -q`,
`python -m tools.quality backend-static`, адресные PostgreSQL-тесты
`test_proposal_acceptance_transactions.py`, frontend `lint`, `typecheck`,
`format:check`, `test`, `build`, `api:check`;
`STAGE6B_DISPOSABLE_RUNTIME=1 pnpm --dir frontend exec playwright test e2e/proposal-acceptance.spec.ts`.
В этом стенде Chromium задавался через `PLAYWRIGHT_EXECUTABLE_PATH`.

## Границы результата

Docker локально отсутствует; контейнерные сборки и полный обязательный gate
выполняет GitHub Actions. Ветки не объединяются.

Real-LLM endpoint и модель не предоставлены. 27 реальных наблюдений по девяти
зафиксированным кейсам и предметное заключение архитектора не получены.
Инженерный fake-путь не закрывает смысловую приёмку.

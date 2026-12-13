# Независимое code review P04 — 0399972

**Request changes.** База `cd23897c36a24f6ee45d1558b620c4bb2d84641a`; проверен `03999721777903c83e09e05866bd9ff0d3e588b3`. Найдены 3 Important замечания, Critical нет. Implementer подтвердил их; новый HEAD ещё не проверен.

| ID | Приоритет | Место | Дефект и минимальное воспроизведение |
| --- | --- | --- | --- |
| P04-CR-01 | Important / P2 | `frontend/src/shared/ui/navigation/source-return.tsx:17` | Return URL без явного `run`. Открыть реестр по умолчанию → источник old-run → история стала [new,old] / reload → возврат открывает new-run и теряет строку old-run. |
| P04-CR-02 | Important / P2 | `frontend/src/features/requirements/requirement-table.tsx:36` | Старый `requirement=A` приоритетнее сохранённого clicked B. Открыть источник B при выбранной A → вернуть → B не выбрана/не сфокусирована, её сохранённая позиция игнорируется. |
| P04-CR-03 | Important / P2 | `source-return.tsx:32`; тесты `workspace-requirements.test.tsx:151,425` | Два обязательных теста ожидают старый exact href без returnTo и падают. Сохранить строгие независимые ожидания, обновив контракт URL. |

Два независимых поведенческих воспроизведения находятся в `frontend/.build/return-repro.test.tsx`; запуск из frontend: `node node_modules/vitest/vitest.mjs run --config .build/review-vitest.config.ts --reporter=verbose`. Оба подтверждают дефекты, лог: [return-repro.log](return-repro.log). Исходники не исправлялись reviewer’ом.

Проверки:

- **163 backend tests passed:** 87 целевых по новым регрессиям, retry, DOCX, контексту/identity; ещё 76 по кэшу, истории, source closure, fingerprint и бюджетам. Выполнены без LLM и с `--disable-socket --allow-unix-socket`. Ограниченный sandbox зависал на asyncio thread wake-up; вне него проверки прошли за 1,87 и 2,40 с.
- Existing frontend targeted: **21 passed / 2 failed**, лог [targeted-frontend.log](targeted-frontend.log).
- Все 4 legacy prompt strings побайтно совпадают с `cd23897c`; [SHA-256](legacy-text-digests.json). Current и exact legacy retry разрешены; `None` и изменения каждого из восьми version fields отвергнуты: [матрица](retry-compatibility.json).
- `git diff --check cd23897c..HEAD` проходит. Исторический PostgreSQL upgrade осмотрен по коду, самостоятельно не запускался.

В просмотренных backend-путях новых дефектов pin/cache/budget/authorization не найдено. Persisted версия проходит до extraction/clarification/source/conflict prompt selectors, кэш остаётся привязан к run и identity, source review измеряет фактический payload с резервом коррекций. Ответы/допущения помечены в текущей производной формулировке, исходный текст/цитаты не заменяются. Эти проверки не подтверждают полноту реальной модели.

Просмотрены пары baseline A (1440 dark / 390 light), B (1440 light / 390 dark), C (1440 light / 390 dark), пара baseline/fixed B source и снимок реестра #40 с README/UX-реестром. Fixed source добавляет понятный возврат и проверяемое требование; версия и фрагмент сохраняются. На мобильных baseline источник/обсуждение доступны в карточке. Полной финальной матрицы fixed, закрытого ответа и ненулевой nested scroll позиции на этом HEAD ещё нет.

Финальная семантическая оценка 16 пунктов, новые изменения после `0399972`, реальный task-isolation сценарий и итоговый verify сюда не включены. [Machine-readable review](code-review-0399972.json) содержит scope, команды, точные места, воспроизведения и ограничения. Платных LLM-вызовов и изменений tracked-файлов нет.

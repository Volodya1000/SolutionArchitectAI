# Проверки P04

Авторитетный запуск последнего изменения кода:
[`80bcd268632039b1b1391aff2171eec4b1d69cf6`](https://github.com/Volodya1000/SolutionArchitectAI/commit/80bcd268632039b1b1391aff2171eec4b1d69cf6),
[Actions 49051807997](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/49051807997),
[machine JSON всех 10 jobs](results/code-ci.json). Все 10 завершились success.
После добавления evidence/docs финальный HEAD проверяется новым запуском;
его SHA и ссылки находятся в описании PR #82, без самореферентного коммита результатов CI.

| Проверка CI | Фактический результат на последнем коде |
| --- | --- |
| backend-static | Ruff, Mypy strict, Pylint, cognitive complexity, 15 import contracts — passed |
| backend-unit | 2207 passed, 1 штатный платформенный skip |
| backend-integration | 676 passed, включая настоящий PostgreSQL, исторический upgrade и P03 recovery |
| frontend | lint/typecheck/build; 523 tests в 75 files; statements 91,10%, branches 83,97% |
| acceptance | 67 E2E passed, 7 прежних skip; runtime smoke: disconnect/cancel/shutdown/restart/outage/history |
| coverage | Backend combined 94,24%, пороги сохранены |
| document-evaluation | passed |
| contracts-security | passed |
| repository | actionlint/typos/YAML/Markdown/links — passed |
| verify | passed |

Обычный CI использует fake. Семантическая оценка — реальные результаты в results,
отдельные независимые матрицы и отрицательный вердикт; CI её не подменяет.

## Адресные регрессии

| Дефект | Минимальный уровень и наблюдаемая гарантия |
| --- | --- |
| Unknown dependent requirement A | Unit `test_clarification_agent.py`: фоновое окно не вызывает модель и не может получить invented integration_strategy. Обратная мутация guard воспроизводит именно unknown dependent requirement; после восстановления тест проходит. Валидация неизвестных IDs остаётся. |
| Повторные source review | Unit `test_clarification_review_windows.py`: три прежних окна → одна фактическая проверка без потери источников/истории/резерва. |
| Неполный inventory | Unit `test_requirement_inventory.py`: пропуск required field, неизвестный ID, отбрасывание table data и ложный parser heading отвергаются; rejected payload сохранён для schema recovery. |
| Неясное ownership | Unit `test_extraction_boundary_context.py`: явный список primary aliases точно совпадает с владельцами; context-only не присваивается повторно. |
| Составная цитата source review | Unit `test_review_source_selection.py`: выбранный ID связывается с настоящим текстом/редакцией; неизвестный ID отвергается; хвост длинного фрагмента доступен, не обрезается. |
| История/текущий ответ теряется в окне | Unit `test_answer_review_context.py`: каждое из нескольких multi-document окон получает именно текущий вопрос/решение; нет подмены открытым соседним вопросом. Реальный C подтверждает один корректный answer-review вызов. |
| Потеря conflict grounds и решения | Unit `test_conflict_assessment_merge.py`, `test_conflict_requirement_targets.py`, `test_clarification_requirement_updates.py`: сохранены две стороны, решающие основания, разные provenance labels и связанные source clauses. |
| Несогласованный compact build/render | Unit `test_clarification_evidence_closure.py`: literal unverified claims и различающийся original text сохранены; references относятся к полному verified source. CPU measurement запрещает вызов модели. |
| Повторное центрирование строки | Component `source-return-navigation.test.tsx`: nonzero top/left/contentTop, выбор и фокус. Обратная мутация родительского scrollIntoView делает тест красным. Независимый настоящий Chromium подтверждает 250 → 250. |
| Поздний parsed крадёт фокус | Component `version-viewer.test.tsx`: отложен только ответ API; пользователь выбирает возврат до parsed. Red → green. Реальные PDF/MD/DOCX navigation и reload проверены Chromium. |
| P03 compatibility | Integration `test_evidence_recovery_upgrade.py` исполняет настоящий `04d33f1392cd406a60faad0ee1410c3c7ed11487` в отдельном процессе; raw checkpoints, SQL, parts, IDs, ответы и receipts сравниваются точно. Старые prompts/schema закреплены. |

Локально выполнены 17 PostgreSQL upgrade/recovery тестов (36,19 с) на предыдущем
исправлении; окончательный общий CI выше заново проверил изменённый контекст и
исторический контракт. После последнего backend изменения 28 узких unit прошли
за 1,72 с, затем 19 повторных за 0,48 с; UI source regression — 6 passed,
совместно с navigation — 9 passed. Два существенных E2E прошли за 57,6 с.
Не выполнялся полный локальный CI только ради коммита.

При адаптации Reporting fake добавлены 34 явно перечисленные содержательные
записи к прежним 11, а не исключены бизнес-фрагменты из проверки. Сохраняются
независимые exact record/cardinality/association assertions для 45 записей;
manual requirement остаётся 46-й при импорте. Полный integration CI это проверил.

Red/green логи и отрицательные мутации: [testing](testing/README.md).
Никакие CI thresholds, import contracts, static rules или source validation
не ослаблялись. Известные предметные P1/P2 перечислены отдельно и не закрываются
тестами с заранее подготовленным правильным ответом.

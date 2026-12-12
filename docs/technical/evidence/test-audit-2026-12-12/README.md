# Аудит тестов от 12 декабря 2026

База [b4e1e34](https://github.com/Volodya1000/SolutionArchitectAI/commit/b4e1e347ce7d28d53b066c823241d9c069805ba7).
[Методика](https://github.com/Volodya1000/unit-testing-principles-notes) — защита от регрессий, устойчивость к рефакторингу, скорость и стоимость поддержки.
[Исходные отчёты](reports.zip) содержат результаты Mutmut, HTML и JSON Stryker, примеры мутаций и замеры pytest.
Итоговые замеры GitHub Actions приведены в описании PR.

## Где уходит время

В [запуске main](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/49008617846) от первых строк jobs до конца verify прошло около 663 с.
[Backend integration](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/49008617846/job/150742092533) занял 630 с, в том числе около 41 с до миграции, 7 с на миграцию и 554,5 с pytest с двумя workers. Затем CI ждал объединения coverage.
[Acceptance](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/49008617846/job/150742092826) шёл параллельно 603 с, включая около 87 с Docker builds, 41 с до запуска Playwright после сборки, 362 с браузерных проверок и 37 с runtime smoke.
Ускорение одного job ограничено вторым. Изменять число workers на основании этих данных нет причин, см. [предыдущие замеры](../../quality-and-testing.md).

- Локально среди 82 тестов шести интеграционных файлов самые дорогие вызовы — две ошибки SQLSTATE в worker (ниже) и `test_missing_retention_after_known_publish_cannot_repeat_cas` (3,48 с). В `test_architecture_analysis_snapshot.py` максимум setup 0,34 с и teardown 0,61 с. Это время всех fixtures на тест, включая изоляцию PostgreSQL. Чистая стоимость клонирования БД отдельно не измерялась.
- В CI самые долгие файлы Vitest — `features/proposals/review/proposal.test.tsx` (4,89 с) и `features/chat/chat.test.tsx` (4,45 с). В Playwright заметны переименование во время ответа (`chat-organization.spec.ts`, 26,5 с) и восстановление с volumes (`clarifications.spec.ts`, 17,4 с). KEEP — реальный браузер, перезагрузка, порядок сохранённых чатов и перезапуск.

## Решения

Пути даны относительно `backend/tests` и `frontend/src`.

| Файл и тест | Решение и проверяемый риск |
| --- | --- |
| `integration/test_worker_job_isolation.py` · `test_analysis_claim_conflict_keeps_analysis_and_chat_workers_alive` | REWRITE. Маркер `[slow]` удлинял ответ fake LLM в 40 раз и не гарантировал пересечения. После первого фрагмента поток ждёт ошибки PostgreSQL. Сохранены оба SQLSTATE, восстановление очереди, второй анализ, число запросов и readiness. Время call для 40P01 и 40001 с 24,63 и 24,05 с снизилось до 1,29 и 1,16 с. В `test_one_claim_transaction_conflict_rolls_back_and_queue_keeps_working` проверяем, что конфликт действительно инъецирован. |
| `integration/test_browser_queries.py` → `adapters/test_extraction_input_validation.py` · `test_history_api_rejects_unbounded_pagination`, `test_matching_api_requires_explicit_scope` | DOWNGRADE. Четыре HTTP 422 теперь проверяют `create_app()` без БД и сети. Проверяем поле, тип и границу ошибки. Замена минимального limit с 1 на 2 поймана. Положительная пагинация и SQL JSONB остаются на PostgreSQL. |
| `integration/test_browser_queries.py` · `test_matching_normalizes_default_history_identity_without_clarification_row`, `test_new_selected_and_default_histories_remain_isolated`, `test_start_accepts_explicit_default_history_before_any_clarification_row`, `test_new_history_rejects_an_explicit_default_history_id` | REMOVE. Убрана сборка HTTP-клиента, контейнера и хранилища из девяти SQL-сценариев, которым нужен только ID задачи. Задача по-прежнему создаётся в реальной сессии. |
| `unit/test_architecture_source_checks.py` · `test_current_passed_source_check_requires_the_digest_of_its_exact_pin`, `test_current_source_check_remains_valid_after_display_changes` | CONSOLIDATE. Одинаковый положительный контроль четырёх параметров вынесен в один сценарий. Отрицательный проверяет владельца и поле ошибки. Мутация `source_check #38` теряла ID проверки. |
| Там же · `test_catalogue_pin_cannot_change_evidence_while_retaining_its_id`, `test_changed_source_metadata_invalidates_a_saved_check`, `test_matching_digest_cannot_certify_incomplete_evidence` | ADD. Подмена документа, версии, SHA, метаданных файла и разбора, отсутствие частей свидетельства. Обнаружены замена всего входа digest на None и ослабление условий полноты. |
| `unit/test_clarification_requirement_updates.py` · `test_multiple_answers_preserve_decision_order_and_separate_each_answer` | ADD. Один ответ скрывал порчу разделителя. Два разных вопроса в обратном порядке и точный результат обнаруживают `requirements_with_decisions #27`. |
| `unit/test_proposal_transition_policy.py` · `test_running_proposal_cannot_already_contain_a_question`, `test_ready_candidate_cannot_also_ask_for_clarification`, `test_needs_input_requires_a_complete_clarification` | ADD. Матрица переходов использовала корректные карточки. Проверены несовместимое содержимое и отсутствие каждого обязательного поля. Обнаружена потеря вопроса в `validate_generation_content #1`. |
| `shared/api/resources/extraction-retry.test.ts` · `classifies whether…`, `does not discard…` и `features/requirements/extraction-retry.test.tsx` · `discards a stale request count…` | ADD. 11 мутаций ветки HTTP 409 не исполнялись. Разделили подтверждённый отказ и неопределённый исход, в UI проверили очистку команды, отсутствие повтора и возможность обновления. Обнаружена подмена AND на OR в №118. |
| `features/requirements/result-location.test.ts` · `resolves the selected tab and focus…` | ADD. У ссылок с конкурирующими параметрами проверены приоритет вкладки, ID вопроса и цель фокуса, включая `#decision-` (№43). Реальный фокус остаётся в `run-links.test.tsx`. |

KEEP — проверки авторизации, ограничений SQL, CAS, recovery и сохранения данных. Точные байты `unit/test_backend_refactor_compatibility.py` служат историческим контрактом. Они не оценивают качество промпта. В `unit/test_worker_retry.py` двойник ChatStore требует поддержки, но позволяет воспроизвести сбои потока. Тесты DTO выше защищают межполевые инварианты. Оснований удалять целые сценарии в выборке нет.

## Мутации и ограничения

| Выборка | До | После |
| --- | ---: | ---: |
| Mutmut, обнаружено | 289/449 (64,37%) | 320/449 (71,27%) |
| Выжило / без тестов | 160 / 0 | 129 / 0 |
| StrykerJS, обнаружено | 88/121 (72,73%) | 119/121 (98,35%) |
| Выжило / без покрытия | 22 / 11 | 2 / 0 |

Состав мутаций совпал, все ранее обнаруженные по-прежнему обнаруживаются. В основных прогонах нет тайм-аутов. Это четыре Python-модуля и два TS-модуля с выбранными тестами. Остальные модули, E2E и реальный LLM не подвергались систематическим мутациям.

- Исключение `[current-True]` у `test_answer_updates_only_the_current_questions_target_without_mutating_inputs` сохранило 26/27 на функции обновления. В `omit.json` total включает 422 незапущенных мутанта. Оставлены оба порядка входных данных.
- Без варианта `&tab=risks#risk-…` из `run-links.test.tsx` те же 59/73 с обычным bail. С `disableBail` один тайм-аут (№11), а мутацию №1 обнаруживают обе ссылки по якорю. Явный выбор вкладки с якорем оставлен как самостоятельный пользовательский путь.
- №92 меняет скрытый текст исключения и потенциально эквивалентна для UI. Статическая №94 формально выжила, хотя прямая замена hook на `() => undefined` ломает Vitest (`stryker/replay-94.log`). Балл не корректировался. Среди 129 выживших Python есть варианты диагностического текста и сериализации. Их эквивалентность в общем случае не доказана.
- Ruff PT включён, отдельный прогон чист. ESLint уже проверяет корректность expect, focused tests, пропущенный await и явные таймауты Playwright. Новых правил и зависимостей нет.

## Как повторить

Использовать по чистой временной копии репозитория для базы и PR. Для сбора Python применять `pytest --collect-only -q --import-mode=importlib backend/tests`, иначе совпадают имена модулей разных уровней. Для времени — `PYTEST_ADDOPTS=--durations=0` со штатным `tools.quality backend-integration --workers 2 -- <файлы>`. В frontend доступны `pnpm exec vitest run` и `pnpm exec playwright test --list`.

1. В копии `backend` выполнить `uv sync --locked`, затем `uv pip install mutmut==3.10.0` (Python 3.13.9, pytest 9.2.0). Дописать секцию ниже в локальный pyproject.toml. Запустить `PYTHONPATH="$PWD/.." .venv/bin/mutmut run --max-children 2`, затем `.venv/bin/mutmut export-cicd-stats` и `.venv/bin/mutmut results --all true`.
2. В копии `frontend` с Node 26.13.1, pnpm 12.21.0 и Vitest 5.1.1 выполнить `pnpm install --frozen-lockfile`, затем `pnpm add -DE @stryker-mutator/core@10.1.1 @stryker-mutator/vitest-runner@10.1.1`. Сохранить JSON ниже как временный stryker.config.json. Для базы убрать два последних файла в testFiles. Запустить `pnpm exec stryker run`. Удалить копии после сохранения отчётов.

```toml
[tool.mutmut]
source_paths = ["src"]
only_mutate = ["src/solution_architect_ai/domain/architecture/runtime_validation/sources.py","src/solution_architect_ai/domain/architecture/source_identity.py","src/solution_architect_ai/domain/proposals.py","src/solution_architect_ai/application/internal/context/clarifications/clarification_requirement_updates.py"]
pytest_add_cli_args = ["--disable-socket","--allow-unix-socket"]
pytest_add_cli_args_test_selection = ["tests/unit/test_architecture_source_checks.py","tests/unit/test_architecture_pin_identity.py","tests/unit/test_architecture.py","tests/unit/test_architecture_analysis_integrity.py","tests/unit/test_architecture_historical_references.py","tests/unit/test_source_pin_verification.py","tests/unit/test_clarification_requirement_updates.py","tests/unit/test_proposal_transition_policy.py","tests/unit/test_proposal_lifecycle.py","tests/unit/test_proposal_mapping.py","tests/unit/test_proposal_contracts.py","tests/unit/test_proposal_acceptance.py"]
```

```json
{
  "testRunner": "vitest",
  "plugins": [
    "@stryker-mutator/vitest-runner"
  ],
  "vitest": {
    "configFile": "vite.config.ts"
  },
  "mutate": [
    "src/shared/api/resources/extraction-retry.ts",
    "src/features/requirements/result-location.ts"
  ],
  "testFiles": [
    "src/features/requirements/extraction-retry.test.tsx",
    "src/features/requirements/run-links.test.tsx",
    "src/features/requirements/result-location.test.ts",
    "src/shared/api/resources/extraction-retry.test.ts"
  ],
  "reporters": [
    "clear-text",
    "progress",
    "json",
    "html"
  ],
  "coverageAnalysis": "perTest",
  "concurrency": 2,
  "timeoutMS": 10000
}
```

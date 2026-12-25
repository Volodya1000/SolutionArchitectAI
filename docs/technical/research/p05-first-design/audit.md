# Аудит текущего пути к архитектуре

[Выводы и выбор подхода](README.md) · [Целевой контракт](architecture.md) ·
[Фактические проверки](verification.md)

Пути и поведение ниже относятся к `main@037b367`; сверка с базой PR `c32778e`
после #81 не выявила изменений этих архитектурных контрактов. Отдельные сведения #82
помечены явно. Существующий тест подтверждает названную гарантию в своей области,
но не переносится автоматически на отсутствующий режим первого проекта.

## Полный текущий маршрут

1. `DocumentService.upload/get_parsed_document` сохраняют оригинал, редакцию и
   parse; `RequirementsExtractionService.start` запускает обработку выбранных
   `version_ids`. См. [document_service.py](../../../../backend/src/solution_architect_ai/application/services/document_service.py),
   [requirements_extraction_service.py](../../../../backend/src/solution_architect_ai/application/services/requirements_extraction_service.py),
   [DocumentParser.parse](../../../../backend/src/solution_architect_ai/infrastructure/parsers/document_parser.py).
   У PDF локатор содержит физическую страницу/строку, у Markdown — строки,
   у DOCX v2 — абзацы и ячейки. Офлайн-проверка A/B/C: 189/21/21 фрагмент,
   [точные locators](current-contract-probe.json). Это качество parsing, не анализа.
2. Extraction/HITL сохраняют кандидаты, вопросы и ответы. `ClarificationService.answer`,
   `resolve`, `resume` явно меняют состояние; отвеченный mandatory conflict ещё
   должен получить подтверждённое разрешение. [Сервис](../../../../backend/src/solution_architect_ai/application/services/clarification_service.py),
   [readiness policy](../../../../backend/src/solution_architect_ai/application/internal/architecture/analysis/analysis_readiness.py).
   [P03 recovery](../../evidence/pilot-P03/README.md) сохраняет результаты при ошибке;
   failed run не становится завершённым из-за наличия списка требований.
3. `DesignEntry` передаёт run/cycle/resume из реестра в `/tasks/:taskId/proposals`.
   [requirements/design-entry.tsx](../../../../frontend/src/features/requirements/design-entry.tsx),
   [AnalysisBasis/completeAnalysis/exactLink](../../../../frontend/src/features/proposals/analysis-basis.tsx)
   показывают выбор анализа, явное подтверждение и «Принять анализ в черновик».
4. `ArchitectureAnalysisService.import_analysis` получает `analysis_input`, проверяет
   source pins, повторно читает под блокировкой и регистрирует revisions требований.
   `snapshot_model` добавляет requirements/sources/analysis/checks к текущей модели,
   **не создаёт objects/relationships/views**.
   [Сервис](../../../../backend/src/solution_architect_ai/application/services/architecture_analysis_service.py),
   [read_analysis_input](../../../../backend/src/solution_architect_ai/persistence/architecture/analysis_queries.py),
   [snapshot_model/_freeze_analysis](../../../../backend/src/solution_architect_ai/application/internal/architecture/analysis/analysis_mapping.py).
   Повтор operation ID возвращает исходную редакцию. Снимок анализа и черновик
   имеют разные идентичности; архитектурные проверки помечены not_run.
5. `PreparedArchitecture` при пустых objects/views показывает только `CatalogImport`.
   Пользователь скачивает шаблон, готовит JSON, загружает его, выбирает объекты
   и имя вида. [architecture-entry.tsx](../../../../frontend/src/features/proposals/architecture-entry.tsx),
   [catalog-import.tsx](../../../../frontend/src/features/proposals/catalog-import.tsx),
   [catalog-template.ts](../../../../frontend/src/features/proposals/catalog-template.ts).
   Шаблон создаёт UUID, но не избавляет от ручной предметной подготовки.
6. `ArchitectureService.import_catalog` проверяет base version/digest и принятый
   анализ; `catalog_candidate` создаёт objects, folder, view/nodes и task scope.
   **Связей и edges в этой команде нет.** Записи имеют manual provenance, качество
   needs_review и approval not_requested. Повтор сохраняется вместе с редакцией.
   [Сервис](../../../../backend/src/solution_architect_ai/application/services/architecture_service.py),
   [catalog_candidate](../../../../backend/src/solution_architect_ai/application/internal/architecture/workspace/catalog_import.py),
   [ImportCatalog/ArchitectureCatalog](../../../../backend/src/solution_architect_ai/application/models/inbound/catalog_models.py).
7. Пользователь выбирает/создаёт обсуждение. `ProposalForm` требует одно requirement
   revision и существующий named view, запрос, подтверждение evidence и базы Git.
   [Форма](../../../../frontend/src/features/proposals/creation/proposal-form.tsx),
   [StartProposal](../../../../backend/src/solution_architect_ai/application/models/inbound/proposal_models.py).
   `ProposalPreflight.load` сверяет task/workspace/repository, current draft,
   imported cycle, выбранные requirement/view и оригиналы источников.
8. `ProposalGenerationWorkflow.start` сохраняет попытку и точный вход; генерация
   идёт вне SQL-транзакции/Git lock. `ArchitectureDesignAgent.design` выбирает
   component/data/interaction scope. `preview` строит только candidate copy,
   diff и review digest. [Workflow](../../../../backend/src/solution_architect_ai/application/internal/workflows/proposals/generation.py),
   [агент](../../../../backend/src/solution_architect_ai/application/internal/agents/architecture_design_agent.py),
   [preview](../../../../backend/src/solution_architect_ai/application/internal/architecture/review/preview.py).
9. В постоянной карточке и чате доступны основания, альтернатива, unknowns,
   diff, отказ и дочернее исправление. `ProposalService.decide` сохраняет решение
   и receipt, не draft. `ProposalAcceptance.accept` повторно воспроизводит точный
   кандидат с ранее выделенными ID, затем сохраняет V+1 и receipt одной транзакцией.
   [Сервис](../../../../backend/src/solution_architect_ai/application/services/proposal_service.py),
   [acceptance](../../../../backend/src/solution_architect_ai/application/internal/architecture/proposals/proposal_acceptance.py),
   [validated_candidate/locked_base](../../../../backend/src/solution_architect_ai/application/internal/architecture/proposals/proposal_acceptance_validation.py).
10. [Модель](../../../../frontend/src/features/model/selected-model-view.tsx) и существующие
    таблицы/проектор читают закреплённую редакцию. Публикация выбранного черновика
    выполняется отдельным `ArchitecturePublicationService`, с journal/CAS/retention refs;
    accept не вызывает её. [Git workflow](../../git-workflow.md),
    [architecture_publication_service.py](../../../../backend/src/solution_architect_ai/application/services/architecture_publication_service.py).

Итак, путь из завершённого анализа технически существует, но наполнение начинается
с внешнего каталога; затем несколько предложений меняют его по частям. Сквозного
BRD → первоначальные компоненты **и связи** без каталога сейчас нет.

## Готовые, частичные и отсутствующие возможности

| Возможность                                       | Состояние и точное основание                                                                                                                                    | Тест/свидетельство                                                                                                                                                                                                                                                                                             |
| ------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Версии исходников, citations, таблицы DOCX        | Есть: DocumentService, SourcePinService; проверяются bytes/parse/locator/quote, не только клиентский URL                                                        | `backend/tests/integration/test_architecture_source_pins.py`; parser A/B/C в [probe](current-contract-probe.json)                                                                                                                                                                                              |
| Приём завершённого анализа                        | Есть: `validate_analysis_selection`, `validate_completion_records`, `import_analysis`                                                                           | [test_architecture_analysis_snapshot.py](../../../../backend/tests/integration/test_architecture_analysis_snapshot.py)::`test_partial_extraction_cannot_be_accepted_as_a_complete_snapshot`; [test_architecture_analysis_integrity.py](../../../../backend/tests/unit/test_architecture_analysis_integrity.py) |
| Связь ответа с конкретным вопросом и историей     | Есть технически: `AnalysisAnswer`, `AnalysisQuestion`, `question_history`; P04 меняет эффективную проекцию и качество                                           | [test_context.py](../../../../backend/tests/unit/design/test_context.py)::`test_analysis_aliases_preserve_exact_question_revision_author_time_and_risk_binding`; отрицательные [P04 findings](README.md#зависимость-от-итогового-p04)                                                                         |
| Первое действие из реестра                        | Частично: run/cycle/resume и analysis import есть; после него UI требует JSON                                                                                   | `frontend/e2e/design-entry.spec.ts` действительно вызывает `importCatalog`; [сохранённый протокол](../../evidence/design-entry/README.md)                                                                                                                                                                      |
| Каталог как необязательный вход                   | Существующий импорт готов, но пока обязателен в пустой модели; импортирует только объекты и вид                                                                 | [test_catalog_import.py](../../../../backend/tests/unit/test_catalog_import.py)::`test_catalog_preserves_accepted_basis_and_selects_first_view_by_object_id`; [test_design_entry_api.py](../../../../backend/tests/integration/test_design_entry_api.py)                                                       |
| Выбор существующего исполнителя                   | Есть: `ReuseComponent`, `validate_candidates/_validate_reuse`; имя не доказывает обязанность                                                                    | [test_evidence.py](../../../../backend/tests/unit/design/test_evidence.py)::`test_component_name_is_not_a_documented_responsibility`; `test_reuse_must_cite_the_selected_components_explicit_responsibility_fact`                                                                                               |
| Новый внутренний компонент                        | Частично: `CreateInternalComponent` создаёт ровно один под **существующей system**; не root system, каталог или полный проект                                   | [test_creation.py](../../../../backend/tests/unit/design/test_creation.py)::`test_create_allocates_stable_ids_and_preserves_existing_records`; `test_create_with_data_owner_returns_domain_diagnostic_without_modifying_base`                                                                                   |
| Первые данные и потоки                            | Частично: `DataSetOperation`/`DataFlowOperation`, до четырёх операций, owner/storage/endpoints из базы; локальные ключи только для новых data                   | [test_data_flows.py](../../../../backend/tests/unit/test_data_flows.py)::`test_new_data_and_flow_use_local_bindings_and_do_not_replace_existing_records`; `test_catalog_matrix_graph_and_view_edges_share_identity_direction_and_data`                                                                         |
| Интерфейсы и вызовы                               | Частично: `InterfaceOperation`/`InteractionOperation`, до четырёх операций; инициатор/получатель уже в каталоге                                                 | [test_interactions.py](../../../../backend/tests/unit/test_interactions.py)::`test_call_and_reverse_response_share_identity_without_reversing_data_or_mutating_base`; `test_unrelated_data_flow_cannot_be_attached_to_a_call`                                                                                  |
| Первоначальный состав на весь анализ              | Нет: `StartProposal` требует один requirement/view, scopes только component_responsibility/data_flows/interactions; [снимок схемы](current-contract-probe.json) | [test_design_agent.py](../../../../backend/tests/unit/test_design_agent.py)::`test_component_schema_excludes_new_data_operations_and_retains_original_size`; теста P05 без каталога нет                                                                                                                        |
| Существование актива отдельно от авторства записи | Частично: Provenance различает source_fact/manual/ai; явного типа «предлагаемый/существующий/неизвестный актив» нет                                             | [test_architecture_model_v11.py](../../../../backend/tests/unit/test_architecture_model_v11.py); `runtime_validation/sources.py::source_fact`; импорт намеренно не подтверждает факты                                                                                                                          |
| Основания и альтернатива                          | Есть для узких предложений: DesignClaim/DesignCitation/DesignAlternative, `validate_citations`, `cited_provenance`                                              | [test_evidence.py](../../../../backend/tests/unit/design/test_evidence.py)::`test_claim_quotes_cannot_be_borrowed_from_a_different_alias`; [test_data_flows.py](../../../../backend/tests/unit/test_data_flows.py)::`test_other_cited_requirement_remains_a_typed_dependency_when_its_source_pin_is_shared`     |
| Допущения с явным согласием                       | Частично: анализ хранит assumption/risk; design `unknown_conditions` — только строки, без решения по каждой                                                     | [test_architecture_analysis_integrity.py](../../../../backend/tests/unit/test_architecture_analysis_integrity.py)::`test_snapshot_risk_must_be_associated_with_its_answer`; proposal state не имеет typed design-assumption choices                                                                            |
| Правка до принятия                                | Частично: дочерняя генерация с feedback есть, структурированного выбора первого состава без LLM нет                                                             | [test_proposal_acceptance.py](../../../../backend/tests/unit/test_proposal_acceptance.py)::`test_revised_candidate_reproduces_the_frozen_previous_proposal_context`; `frontend/src/features/proposals/review/proposal-actions.tsx::ProposalRevision`                                                           |
| Повтор, отказ, атомарное принятие                 | Есть для нынешних режимов; обязательно расширить проверки на новый вариант                                                                                      | [test_proposal_acceptance_transactions.py](../../../../backend/tests/integration/test_proposal_acceptance_transactions.py)::`test_receipt_failure_rolls_back_append_and_allows_same_operation_retry`, `test_two_independent_accepts_append_once`, `test_accept_races_competing_decision_with_one_winner`       |
| Свежесть imported snapshot                        | Есть сверка с неизменяемой импортированной редакцией; **нет общей проверки появления новой BRD-редакции**                                                       | [test_proposal_preflight.py](../../../../backend/tests/unit/test_proposal_preflight.py)::`test_analysis_json_requires_real_immutable_binding_and_exact_snapshot`; `test_requirement_selection_preserves_frozen_content_evidence_and_membership`                                                                |
| Продолжение после рестарта                        | Есть сохранённые drafts/proposals/receipts; незавершённая генерация получает interrupted, сама не повторяется                                                   | `SqlAlchemyProposalStore.recover`; [test_proposal_execution.py](../../../../backend/tests/integration/test_proposal_execution.py); сохранённые [P01 readback](../../evidence/pilot-P01/rehearsal-2026-12-12/README.md)                                                                                         |
| Принятие отдельно от Git                          | Есть: SQL draft + receipt; `hold_ref` удерживает HEAD, но accept не двигает refs                                                                                | [test_proposal_acceptance_transactions.py](../../../../backend/tests/integration/test_proposal_acceptance_transactions.py)::`test_independent_git_writer_is_blocked_through_sql_commit`; `frontend/e2e/design-entry.spec.ts` сверяет прежний HEAD                                                              |

Тестовые имена в таблице без полного пути находятся в
[unit](../../../../backend/tests/unit/design/test_preview.py) либо
[integration](../../../../backend/tests/integration/test_proposal_acceptance_transactions.py)
под `backend/tests/` согласно имени файла. Полный набор запуска приведён
в [verification](verification.md); не все упомянутые integration-тесты запускались заново.

## Что именно умеют агенты

[DesignRecord и схемы](../../../../backend/src/solution_architect_ai/application/internal/models/design_agent_models.py)
строгие и запрещают неизвестные поля. `DesignProposal` выбирает существующий
компонент или один новый внутренний; `DesignDataProposal` и
`DesignInteractionProposal` расширяют тот же агент, но не создают активные
концы графа. [design_prompt.py](../../../../backend/src/solution_architect_ai/application/internal/prompts/design_prompt.py)
явно запрещает полный произвольный model record и операции чужого scope.
Поэтому сменить текст кнопки и попросить «спроектировать всё» недостаточно.

[build_context](../../../../backend/src/solution_architect_ai/application/internal/architecture/design/design_context.py)
использует полный каталог, requirement/rule aliases и **выбранное** требование;
[analysis_aliases](../../../../backend/src/solution_architect_ai/application/internal/architecture/design/design_analysis_context.py)
для component scope ограничивает вопросы/ответы связанными с ним.
Data/interactions уже имеют более компактные представления с контекстом других
ответов. Для P05 нельзя выбрать «первое» требование как фиктивный якорь всего проекта:
потеряются другие ответы, ограничения и проверка готовности всего анализа.

[StructuredOutputGenerator.generate/check_context/can_retry](../../../../backend/src/solution_architect_ai/application/internal/workflows/structured_output_generator.py)
уже проверяет полный rendered запрос, резервирует `ExecutionBudget`, ограничивает
коррекцию/сеть и принимает только проверенный результат.
[PydanticResponseDecoder.decode](../../../../backend/src/solution_architect_ai/infrastructure/llm/response_decoder.py)
и [TechnicalExecution](../../../../backend/src/solution_architect_ai/infrastructure/concurrency/execution.py)
отделены от прикладных решений. Их следует переиспользовать.
`SketchGenerationAgent` выдаёт не принятую модель, а эскиз; использовать его как
авторитетный первый проект означало бы обойти evidence/acceptance.
Review-agent не участвует в существующем `ArchitectureDesignAgent.design`.

## Модель, ID, связи и Git

[ArchitectureModel](../../../../backend/src/solution_architect_ai/domain/architecture/model.py)
уже хранит общие objects/relationships, отдельные view nodes/edges, requirements,
sources, decisions, checks, scope и analysis. `owner_id`, `platform_id`, `storage_id`
позволяют выразить логическое владение и использование платформы.
`RelationshipSemantics` разделяет data IDs, interface ID и interaction ID.
Поток ответа может идти обратно направлению вызова.

[JsonArchitectureCodec](../../../../backend/src/solution_architect_ai/persistence/architecture/codec.py)
хранит `saa-runtime` 1.1, читает 1.0, отклоняет повторные JSON keys/NaN/неизвестную
версию. Каноническая сериализация сортирует коллекции по ID, сохраняя значимый
порядок. Это иной формат, чем документарный эталон `docs/examples`.

[validate_model/StructureValidator](../../../../backend/src/solution_architect_ai/domain/architecture/validation.py)
проверяет уникальность ID, ссылки, interface owner, visual endpoints и дерево;
[runtime_validation](../../../../backend/src/solution_architect_ai/domain/architecture/validation_v11.py)
добавляет revisions, scope, evidence и analysis links.
Дополнительные operation validators запрещают неверные типы, дубли local keys
и несвязанные call/flow pairs. Общая Domain-валидность сама по себе не доказывает
непустоту, достаточность состава, соблюдение B read-only или смысл цитаты —
для P05 нужны прикладные проверки результата и человеческий review.

`data_design.allocated_id`, `component_preview.chosen_component` используют uuid5
от proposal ID и local key; при accept воспроизводится тот же кандидат.
[data_design.py](../../../../backend/src/solution_architect_ai/application/internal/architecture/data/data_design.py),
[component_preview.py](../../../../backend/src/solution_architect_ai/application/internal/architecture/review/component_preview.py).
Эту стратегию можно расширить, но для правок первого состава важно сохранить
namespace родителя: вычисление от нового child ID изменило бы все новые ID.

[ProposalRow/ProposalCommandRow](../../../../backend/src/solution_architect_ai/persistence/proposals/models.py)
хранят base/pins/context/profile/response/candidate/view и неизменяемые квитанции.
[mapping.proposal_record](../../../../backend/src/solution_architect_ai/persistence/proposals/mapping.py)
сверяет SQL-проекции и command/view, в том числе одиночные requirement/view.
[ProposalState](../../../../backend/src/solution_architect_ai/application/internal/models/proposal_state.py)
композирует basis/generation/decision и запрещает изменение reviewed result.
Новый режим требует изменить эти **существующие** mappings, а не лишь добавить LLM-schema.

`ProposalAcceptance._commit/_append/_save` удерживает repository lock и Git
`hold_ref`, затем блокировки команд/workspace/draft и SQL commit.
`validated_candidate` воспроизводит manifest, response, preview, diff и digest.
`validate_draft_for_save` регистрирует revisions в той же транзакции.
Важно не вызывать его до accept для «предварительной регистрации» создаваемых объектов:
generation preview использует чтение `validate_registered_revisions`.

Исторические JSON и lifecycle защищены миграциями
[0016](../../../../backend/src/solution_architect_ai/persistence/migrations/versions/0016_architecture_proposals.py),
[0017](../../../../backend/src/solution_architect_ai/persistence/migrations/versions/0017_proposal_acceptance.py)
и последующими расширениями applicability. Пустой каталог не требует новой таблицы.
Актуальную migration head следует брать после P04, не закреплять номер следующей здесь.

## Frontend и реальные доказательства

[Архитектура frontend](../../frontend.md): React/Router, TanStack Query, typed API
и Zod из OpenAPI, `app → pages → features → shared`, lazy sections.
`Proposals` и `ProposalCard` уже имеют постоянные task URLs и связь с обсуждением.
`ProposalReview` показывает rationale/alternative/evidence/unknowns/diff,
`ProposalActions` — reject/revise/accept с сохранением исходной команды.
[review](../../../../frontend/src/features/proposals/review/proposal-review.tsx),
[actions](../../../../frontend/src/features/proposals/review/proposal-actions.tsx),
[use-command-mutation](../../../../frontend/src/shared/hooks/use-command-mutation.ts).
Сейчас состав в основном раскрывается как JSON-like before/after, а не отдельный
понятный список компонентов/связей. Это надо дополнить, не заменять карточку.

Сохранённый реальный прогон [2 декабря](../../evidence/stage6-json-fix-2026-12-02.md)
доказал узкое ready → accept/replay → отдельную publication на заранее подготовленной
fake-анализом модели. В независимой серии 27 наблюдений было 16 ready, 4 needs_input,
7 ошибок; DR-02 создания компонента — 3 schema_invalid. Человеческой смысловой
приёмки нет. Это аргумент за строгий узкий контракт, а не доказательство P05.

[P01 после #83](../../evidence/pilot-P01/rehearsal-2026-12-12/README.md)
из собственного файла достиг частичного анализа A1/B/C/A2; архитектура не создавалась.
[Шаг 11](../../evidence/data-flows-stage11/README.md) проверил первые fake data/flow
после импорта двух компонентов. [Шаг 12](../../evidence/interactions-stage12/README.md)
проверил отображение ручной модели. Эти три разных вида evidence не подтверждают
автоматическое проектирование по непредподготовленному BRD.

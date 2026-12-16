# Инвентаризация до изменения поведения

[Текущий выпуск 27/26 и приёмка пяти контролей](acceptance.md#итог-продолжения-после-0217f572).
Ниже сохранена исходная инвентаризация; её номера и замеры относятся к baseline.

Точка отсчёта — `d1b1a42f`, включая PR #100. Пути ниже относительно
`backend/src/solution_architect_ai/application/internal`, если не указано иное.
[Замеры](baseline.json) содержат SHA-256 UTF-8 и число токенов текста, схемы и
соединённой system в JSON text (без условных добавок и framing).
Токенизатор tiktoken 0.14.0, o200k_base, SHA-256 словаря
`446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d`.
Это единая шкала для сравнения текстов. Расход Gemini определяет API usage.
Для sketch приведены создание без каталога и пересмотр с каталогом. На выбор
схемы влияет наличие объектов. У design дополнения измерены отдельно.
Повторяющиеся хеши показывают совместное использование текста.

## Production

В таблице S означает system, U — user, H — отобранные полные пары user/assistant.
По умолчанию структурированные вызовы получают S+U(JSON), Pydantic, локальный
валидатор и ограниченную коррекцию JSON/schema/evidence с новой U. В JSON text
S включает схему, native получает её отдельно. Для кириллической прозы renderer
условно добавляет ещё 65 токенов. Исключения указаны явно. Ссылки на тесты
даны по имени `backend/tests/unit/test_*.py`.

| Текст и язык | Вызывающий код, вход → выход | Контроль, повтор, состояние | Тест / оценка |
| --- | --- | --- | --- |
| extract-18 EN | RequirementsExtractionAgent, ContextPayload + primary IDs/line_groups → ClassifiedInventory | bind_inventory, покрытие, серверные срезы, ContextPack, части и snapshot | p04_extractive_regressions, extraction_boundary_context / P01–04 |
| clarify-15 EN | ClarificationAgent, окна ClarificationPayload → ClarificationSelection | selected_questions, ссылки на требования и основания, кэш review, metadata | clarification_agent, p04_full_review / P04 |
| clarify-review-18 EN | ClarificationEvidenceAgent, SourceReviewPayload + decisions/components → DecisionChecks | bind_checks, доступность доказательств и решений, тот же кэш | decision_review_binding, review_source_selection / P04 |
| conflict-assessment-4 EN | ConflictAssessmentAgent, ConflictAssessmentPayload → ConflictAssessmentSelection | validate_conflict_selection, проверка обеих сторон и связывание, тот же кэш | p04_saved_review_consistency / P04 |
| structured-4 EN | StructuredOutputGenerator, профиль и BaseModel → сообщения или retry | merge соседних S, check_context перед reserve, decoder, deadline, cancellation, network retry, входит в pipeline | structured_budget, adapters/test_structured_adapter |
| chat без номера RU | LangChainLLM, S+H+U → stream | окно, незавершённые ответы и Run, без JSON retry | context_budget, adapters/test_llm_adapter |
| discussion-7 EN | discussion_messages, дополнительно S+U(DiscussionInput или DiscussionModelContext) перед H | фильтр ref, snapshot, версия профиля, stream | discussion_budget / P07 |
| memory без номера EN | prepare_memory, ещё S+U(MemoryContext) перед H | fit_memory, применимость, версия, digest и локальные ref, stream | decision_memory / P07 |
| title без номера EN | ChatTitleWorkflow, TitleConversation → ChatTitle | 1 вызов, лимит заголовка, finish_title | chat_titles / llm-chat-titles |
| answer без номера RU | AnswerAgent, ReviewInput(answer) → AnswerCandidate | 1 вызов, validate_answer, последний пользователь, отдельное Apply | answer_candidate / chat-answers |
| assumption без номера RU | AssumptionAgent, ReviewInput(purpose) → AssumptionCandidate | 1 вызов, validate_assumption, цель, ответственный, evidence, события | assumption_review_logic / chat-assumptions |
| review-shared RU | review_evidence_prompt.py:3, добавка к обоим ReviewInput | intent, references, support, без отдельного вызова | answer_review_context / chat-assumptions |
| initial-design/6 RU | ArchitectureDesignAgent, ordered manifest → FirstDesignResponse | validate_response, граф и preview, retry с ответом, generation_snapshot | first_design / P05 |
| architecture-dialogue/5 RU | тот же агент, subject, intent, request, previous → DialogueResponse | validate_reply, change или explain, retry с ответом, snapshot | architecture_dialogue / P06–07 |
| architecture-design-5 EN | тот же агент, DesignContext → ComponentDesignResponse | validate_component_response, resolver, preview, snapshot | design_agent / DR-01…09 |
| architecture-design-5 EN | data_flows → DataDesignResponse | validate_data_response, типизированные операции, snapshot | design_core / data-flows-stage11 |
| architecture-design-5 EN | interaction_prompt → InteractionDesignResponse | validate_interaction_response, ссылки, граф, snapshot | interaction_context / interactions-stage12 |
| architecture-design-revision-1 EN | previous_proposal, architect_comment → дополнение component/data | current_alias, исторические ссылки, snapshot | design_reference_resolver |
| interaction-revision и design-sketch EN | дополнения к design, по истории и эскизу | актуальные основания, предложение без применения | proposal_generation_snapshot |
| discussion-sketch-5 EN | SketchGenerationAgent, kind, инструкция, sources, previous_graph → SketchResponse или ColdStartSketchResponse | validated_sketch, точная цитата, направление, сохранение версии графа, retry с ответом | sketch_generation, sketch_identity / chat-sketches |

У architecture_design_agent.py:65,80,105 и sketch_generation_agent.py:67 есть
отдельные EN guidance. Дополнительные инструкции в JSON Schema приходят из
models/extraction_output.py:27–106, extractive_inventory.py:17,
design_agent_models.py:171 и application/models/outbound/clarification_review_models.py:41–79.
Ограничения обсуждения описывает discussion_prompt. Условия отказа и подсказки
строят validation/structured_response_validator.py:25–60, source_language.py:13,
infrastructure/llm/response_decoder.py:69,84. Вывод об ошибке контекста и
сообщения UI не отправляются модели как инструкции.

## История и хранение

Все 24 константы legacy_revisions и p04_revisions перечислены с хешами в JSON.
Поддерживаются ровно 12 кортежей. Порядок колонок ниже — extract, requirements,
clarify, clarification, review, conflict. Для всех structured-4 и adaptive-context-1.

```text
 5 1  5 1  2 1
12 4 11 1 10 2
13 5 12 2 11 2
13 5 12 2 12 2
14 5 12 2 12 2
14 5 12 2 13 2
14 5 13 2 14 2
15 6 13 2 15 2
16 7 13 2 16 2
16 7 13 2 17 3
17 8 14 2 18 4
18 8 15 2 18 4
```

Каждый текст из регистров входит хотя бы в один кортеж. Свободная рекомбинация
запрещена. Сведения о частоте живых запусков недоступны. Для остальных агентов
нет механизма восстановления по номеру текста. Исторические сообщения предложений
хранятся в snapshot. Перегенерация создаёт новое предложение.

## Границы исследования и дефекты исходной версии

- prompts/extraction_pipeline.py:44–130 выводит 17/14 из current. Ветвления
  context/extraction/extraction_context_builder.py:111–114,147–180,217,352,434–441,
  context/clarifications/clarification_context_builder.py:80–102,239–329,
  agents/clarification_evidence_agent.py:76–198, conflict_assessment_agent.py:91–172,
  workflows/clarifications/clarification_review.py:136–286 и validation/decision_review.py:209–218
  привязывают схему, формат и порядок к редакции текста.
- При отсутствии версий выбираются 11/10/2, а clarification_workflow.py:182–199
  записывает текущие номера. persistence/extractions/extraction_summary_queries.py:33–74
  объединяет snapshot_json и metadata_json, в старых записях возможны неполные поля.
  Сравнение для reuse на строках 164–169 строгое. extraction_context_assembler.py:55–73
  сверяет только extraction, профиль и digest. clarification_review_cache.py:142–159
  учитывает сообщения и источники, но не версию коррекции.
- context/context_identity.py:59–81 хеширует renderer на образце и идентификаторы
  частей. В proposal_generation_snapshot.py:51–108 схему выбирают повторно.
- infrastructure/prompts.py:8–18 добавляет RU всегда, включая EN discussion.
  llm/structured_model.py:62–72 повторяет mapping. decision_memory_context.py:137–153
  добавляет S после U. Условие source_message_language.py:43–54 меняет правила
  цитирования по алфавиту. structured_prompt.py:29 резервирует повтор одного токена,
  structured_output_generator.py:170–183 добавляет переменные данные.
- first_design_prompt.py:18–110 и dialogue_prompt.py:13–88 повторяют финальные
  списки. Для explain передаётся весь change. design_prompt.py:105–121 проверяет
  строку JSON и почти всегда добавляет sketch. sketch_prompt.py:32–77 смешивает
  типы диаграмм и версии. clarification_prompt.py:11–20 и clarification_review_prompt.py:12–15
  задают частный случай передачи. assumption_review_prompt.py:16–25 и
  review_evidence_prompt.py:10–16 закрепляют примеры и внутреннюю границу PR.
- validation/evidence.py:42–46 выбирает первое совпадение без проверки неоднозначности.
  sketch_prompt.py:112–124 сравнивает только ID или subject при одинаковом тексте.
  validation/answer_review_validation.py:20–56 не исключает objection при accept.

## Вне production

- Diagnostic — tools/llm_smoke.py:89–164 (OK, streaming, count), structured_smoke.py,
  extraction_smoke, clarification_smoke, sketch_acceptance, runtime_smoke.
- Experimental — tools/design_evaluation/reliability_variants.py, reliability_probe.py:114–238,
  reliability_transport.py:104–129, experiments/document_context/{plan,run,practical,score},
  docs/technical/evidence/pilot-P03 и P04 stand, P06 verify, P08 replay. Эти версии и
  зафиксированные серии из evidence не участвуют в resume.
- Test — tools/fake_llm, checkpoint_upgrade, backend/test_helpers, backend/tests,
  frontend/e2e, design_evaluation/fixtures. Аннотации, специальные маркеры, тестовые
  сообщения и BRD остаются вне production. evaluate_extraction считает метрики по
  ручной разметке. Выполнены offline replay 42 планов на двух документах и
  design_evaluation validation_only для 9 случаев, 0 генераций.
- [Новые контрольные данные](holdout.json) заморожены до правок.
  План реального сравнения — последовательные пары на Gemini JSON text,
  температура 0.2, начальный лимит 40 запросов и 150 тыс. входных токенов,
  остановка при ограничении квоты. Отдельно проверяются язык, длина, сценарий,
  специализация предмета, коррекция и источник. Одна пара не доказывает
  статистическую неуступаемость.

Ещё один диагностический путь расположен в application/services/model_connection_service.py:81–105.
CheckModel проверяет конфигурацию, затем посылает две фиксированные U на английском
(5 и 9 токенов). Для первой работает базовая S и verify_chat_probe, для второй
structured renderer и DiagnosticAnswer(count=7). Общая capacity, timeout 60 секунд,
без истории, журналирования, кэша, retry или версии текста. Проверки model_connection.

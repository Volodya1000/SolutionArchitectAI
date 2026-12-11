# Красные воспроизведения инвариантов

База исследования: `3f746ffc58e2154d3083b5e0da0ddb7f61972964`.
Исходный отчёт описывает `45ec4a8`; каждое замечание повторно проверено на main.
Тесты добавлялись до соответствующих исправлений. Для поздних локальных guards также использованы обратимые целевые удаления проверки с обязательным восстановлением.
Неуспешный import/ошибка тестового setup не считается воспроизведением дефекта.

| Проверки | До исправления | Связанные тесты |
| --- | --- | --- |
| A1, A2, A3, A4, A5 и первые B1/B3/B5/B6 | 21 ожидаемая assertion failure | `test_backend_value_invariants.py`, `test_backend_state_invariants.py` |
| completed/pending и SQL/JSON proposal | 7 failures: объекты/строки принимались | `test_backend_journal_invariants.py` |
| answer/assumption, resolution и copy | 7 failures: выходные значения теряли входные гарантии | `test_backend_answer_invariants.py` |
| Extraction id/status/operation | 3 failures, положительный continuation control passed | `test_backend_extraction_invariants.py` |
| Discussion subject | 4 failures на четырёх kind без identity | `test_backend_additional_invariants.py` |
| Analysis question/counters | 4 failures: снимок считался валидным | `test_imported_question_does_not_lose_revision_or_status_constraints`, `test_imported_analysis_counters_cannot_be_negative` |
| Context manifest/digest | 1 failure: replace с чужим digest проходил | `test_context_copy_cannot_detach_digest_from_manifest` |
| model_construct / deprecated copy | 2 failures: обход проверки content | `test_trusted_construct_api_cannot_skip_business_validation`, `test_legacy_copy_api_cannot_skip_business_validation` |
| Succeeded initialization / unready result | 1 failure: journal принимал INITIALIZING result | `test_succeeded_initialization_cannot_replay_an_unready_binding` |
| Receipt/base и reason/audit | 2 failures с удалёнными guards: DID NOT RAISE | `test_acceptance_receipt_must_extend_its_reviewed_base`, `test_decision_reason_cannot_be_lost_without_its_audit` |
| validation flag / issues | 2 failures: flag противоречил списку ошибок | `test_validation_view_cannot_disagree_with_its_issues` |
| Journal SQL timestamp | 1 failure, остальные 16 projection corruptions уже отклонены | `test_journal_hydration_rejects_conflicting_sql_projections` |
| Proposal predecessor / copied history | 9 failures, положительный UI-actions control passed при изолированном отключении guard | `test_proposal_writer_*`, `test_unready_proposal_writer_cannot_complete_with_a_human_decision` |

Примеры наблюдённого старого поведения:

```python
# Кандидат после encode -> decode ошибочно имел valid=True.
ArchitectureObject(..., revision=0)
RequirementCoverage(complete=True, total_fragments=-1, processed_fragments=999)

# Формально frozen-результат терял обязательное evidence.
claim.evidence.clear()

# Терминальная запись не имела воспроизводимого результата.
replace(prepared_operation, stage=OperationStage.COMPLETED)

# Эти копии не проверяли новые поля.
ready.model_copy(update={"status": ProposalStatus.ACCEPTED})
decision.copy(update={"kind": "assumption"})

# Флаг результата противоречил его собственным ошибкам.
ValidationView(valid=True, issues=(issue,))
```

После исправлений raw ArchitectureModel с ошибочной revision по-прежнему создаётся, сохраняется и восстанавливается как кандидат,
но получает `invalid_revision`; ValidatedArchitectureModel и READY result его не принимают.
Таким образом, тесты не заменяют намеренно разрешённый бизнес-сценарий ошибочного черновика запретом импорта.

Локальные логи всех красных проб сохранены в `.build/backend-invariants/red-*.log`.
[Архив имён тестов и SHA-256 логов](red-results.json) позволяет связать пробы с окончательными тестами.
Дополнительная проба `red-internal-immutability.log`: два `DID NOT RAISE` для
mutable actions внутреннего ProposalState и aliases завершённого DesignContext.
После исправления оба конструктора проверяют вложенные значения.
Проба со старым valid-маркером в `red-validation-marker.log` не считается дефектом:
историческая диагностика закреплена за ревизией по существующему бизнес-контракту.
Итоговый `test_historical_validation_does_not_certify_a_current_checked_snapshot`
проверяет различие сохранённого результата и свежего checked graph; исходный integration-тест не изменён.

Итоговые тесты находятся в шести `backend/tests/unit/test_backend_*invariants.py` и `test_backend_invariant_contracts.py`;
полные команды окончательных проверок приведены в [verification.md](verification.md).

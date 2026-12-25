import json
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from backend.test_helpers.proposals import proposal_record, ready_record
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.context_models import ContextPolicy
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignDelta,
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
    ValidationView,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    DecisionResult,
    RiskView,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAcceptanceReceipt,
    ProposalAction,
    ProposalDecisionAudit,
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationFailure,
    OperationOutcome,
    OperationStage,
    PublicationResult,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import (
    ReadyGitBinding,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.models.outbound.git_models import (
    FrozenCommit,
    PublicationEvidence,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAssumption,
    AnswerContent,
    AssumptionContent,
    LegacyResolution,
    ResolutionAudit,
    ResolvedAssumption,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.evidence import (
    DocumentVersionIdentity,
    ParseIdentity,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Provenance,
)
from solution_architect_ai.domain.architecture.validated_model import ValidatedArchitectureModel
from solution_architect_ai.domain.values import FragmentCoverage, PositiveRevision, SourceRange
from solution_architect_ai.token_budget import TokenBudget


@pytest.mark.parametrize("value", [-1, 0, True])
def test_positive_revision_rejects_nonpositive_values_and_boolean(value: int) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        PositiveRevision(value)


@pytest.mark.parametrize("value", [1, 2**63])
def test_positive_revision_preserves_unbounded_positive_integers(value: int) -> None:
    revision: PositiveRevision = PositiveRevision(value)
    assert revision.value == value
    with pytest.raises(ValueError, match="positive integer"):
        replace(revision, value=0)


@pytest.mark.parametrize(
    ("total", "processed", "complete"),
    [(0, 0, False), (0, 0, True), (2, 1, False), (2, 2, True), (2, 2, False)],
)
def test_coverage_preserves_empty_partial_and_semantically_unreviewed_results(
    total: int, processed: int, complete: bool
) -> None:
    assert FragmentCoverage(total, processed, complete).complete is complete


@pytest.mark.parametrize(("total", "processed"), [(2, -1), (2, 3), (True, 1), (2, True)])
def test_incomplete_coverage_still_requires_valid_fragment_counts(
    total: int, processed: int
) -> None:
    with pytest.raises(ValueError, match="processed_fragments"):
        FragmentCoverage(total, processed, False)


@pytest.mark.parametrize(("start", "end"), [(0, 1), (2, 1), (-1, 0), (True, 2), (1, True)])
def test_source_range_rejects_impossible_boundaries(start: int, end: int) -> None:
    with pytest.raises(ValueError, match="1 <= start <= end"):
        SourceRange(start, end)


def test_source_range_and_coverage_revalidate_replacement() -> None:
    assert SourceRange(1, 1).end == 1
    with pytest.raises(ValueError, match="1 <= start <= end"):
        replace(SourceRange(1, 3), end=0)
    with pytest.raises(ValueError, match="every fragment"):
        replace(FragmentCoverage(2, 1, False), complete=True)


@pytest.mark.parametrize(
    ("window", "output", "service", "shared", "expected_input"),
    [
        (512, 255, 256, True, None),
        (512, 256, 256, False, None),
        (512, 257, 256, True, None),
        (513, 257, 256, True, None),
        (514, 257, 256, True, 1),
        (512, 1024, 256, False, 256),
        (512, 1, 0, True, 511),
    ],
)
def test_config_and_context_share_budget_boundaries(
    window: int, output: int, service: int, shared: bool, expected_input: int | None
) -> None:
    if expected_input is not None:
        settings: LLMSettings = LLMSettings(
            context_window=window,
            output_limit=output,
            service_tokens=service,
            shared_context=shared,
        )
        policy: ContextPolicy = ContextPolicy(window, output, service, shared_context=shared)
        assert policy.input_budget == expected_input
        assert settings.output_limit == policy.output_limit
    else:
        with pytest.raises(ValueError, match="budget"):
            TokenBudget(window, output, service, shared_context=shared)
        with pytest.raises(ValidationError, match="budget"):
            LLMSettings(
                context_window=window,
                output_limit=output,
                service_tokens=service,
                shared_context=shared,
            )
        with pytest.raises(ValueError, match="context policy"):
            ContextPolicy(window, output, service, shared_context=shared)


def test_validated_snapshot_rejects_invalid_graph_and_mutable_builder_values() -> None:
    candidate: ArchitectureModel = ArchitectureModel(UUID(int=1), "")
    with pytest.raises(ValueError, match="model invariants"):
        ValidatedArchitectureModel(candidate)
    snapshot: ValidatedArchitectureModel = ValidatedArchitectureModel(
        replace(candidate, name="Workspace")
    )
    with pytest.raises(ValueError, match="model invariants"):
        replace(snapshot, model=candidate)
    builder_tags: list[str] = ["tag"]
    item: ArchitectureObject = ArchitectureObject(
        UUID(int=2),
        "System",
        ObjectKind.SYSTEM,
        Provenance("manual", "Architect"),
        attributes=(Attribute("tags", cast(tuple[str, ...], builder_tags)),),
    )
    with pytest.raises(ValueError, match="mutable values"):
        ValidatedArchitectureModel(ArchitectureModel(UUID(int=1), "Workspace", objects=(item,)))


def test_internal_proposal_state_rejects_mutable_actions() -> None:
    record: ProposalRecord = ready_record(proposal_record(UUID(int=1)))
    with pytest.raises(ValueError, match="mutable values"):
        replace(record.state, actions=cast(tuple[ProposalAction, ...], []))


def test_invalid_preview_and_already_accounted_preview_keep_diagnostic_contract() -> None:
    candidate: ArchitectureModel = ArchitectureModel(UUID(int=1), "")
    preview: DesignPreview = DesignPreview(
        DesignPreviewStatus.INVALID,
        candidate=candidate,
        candidate_digest="a" * 64,
        diff=(DesignDelta("model.json", "old", "invalid"),),
    )
    assert (
        TypeAdapter(DesignPreview).validate_json(TypeAdapter(DesignPreview).dump_json(preview))
        == preview
    )
    accounted: DesignPreview = DesignPreview(
        DesignPreviewStatus.ALREADY_ACCOUNTED,
        candidate=replace(candidate, name="Workspace"),
        candidate_digest="b" * 64,
    )
    assert accounted.review_digest is None
    with pytest.raises(ValueError, match="READY requires"):
        replace(accounted, status=DesignPreviewStatus.READY)


def pending_assumption() -> DecisionResult:
    return DecisionResult(
        operation_id=UUID(int=1),
        run_id=UUID(int=2),
        question_id=UUID(int=3),
        question_revision=1,
        decision_id=UUID(int=4),
        kind="assumption",
        text="Assumption",
        basis="Unverified",
        author_id=UUID(int=5),
        author="Architect",
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        requirement_ids=(UUID(int=6),),
        assumption=AssumptionDetails(
            responsible="Owner",
            verification_condition="Review",
            consequences="Risk",
            mitigation="Audit",
        ),
        risk_id=UUID(int=7),
    )


@pytest.mark.parametrize("confirmed", [True, False])
def test_resolution_is_atomic_immutable_and_cannot_repeat(confirmed: bool) -> None:
    pending: DecisionResult = pending_assumption()
    audit: ResolutionAudit = ResolutionAudit(
        "Reviewed", UUID(int=8), "Reviewer", datetime(2026, 12, 2, tzinfo=UTC)
    )
    resolved: DecisionResult = pending.resolve("confirmed" if confirmed else "rejected", audit)
    assert pending.resolution == "pending"
    assert resolved.revision == pending.revision + 1
    assert isinstance(resolved.to_analysis_answer().resolution_state, ResolvedAssumption)
    assert DecisionResult.model_validate_json(resolved.model_dump_json()) == resolved
    assert resolved.model_dump(mode="json")["requirement_ids"] == [str(UUID(int=6))]
    with pytest.raises(ValueError, match="pending assumption"):
        resolved.resolve("confirmed", audit)
    with pytest.raises(ValueError, match="Pending answers"):
        resolved.model_copy(update={"resolution": "pending"})
    field_name: str = "responsible"
    assert resolved.assumption is not None
    with pytest.raises(ValidationError):
        setattr(resolved.assumption, field_name, "Changed")


def test_historical_resolution_is_explicit_and_partial_audit_is_corrupt() -> None:
    legacy: DecisionResult = pending_assumption().model_copy(update={"resolution": "confirmed"})
    assert isinstance(legacy.to_analysis_answer().resolution_state, LegacyResolution)
    assert legacy.resolved_by is None
    with pytest.raises(ValueError, match="complete audit"):
        legacy.model_copy(update={"resolved_by": UUID(int=8)})


def test_proposal_record_preserves_flat_wire_format_through_composition() -> None:
    record: ProposalRecord = proposal_record(UUID(int=1), task_id=UUID(int=2))
    adapter: TypeAdapter[ProposalRecord] = TypeAdapter(ProposalRecord)
    raw: bytes = adapter.dump_json(record)
    payload: dict[str, object] = json.loads(raw)
    assert set(payload) == {
        "view",
        "command",
        "base_json",
        "pins_json",
        "context_json",
        "profile_json",
        "deadline",
        "candidate_json",
        "response_json",
        "applicability_json",
    }
    restored: ProposalRecord = adapter.validate_json(raw)
    assert restored.view == record.view
    assert restored.state == record.state
    assert adapter.dump_json(restored) == raw
    with pytest.raises(ValueError, match=r"audit|receipt"):
        replace(record.state, status=ProposalStatus.ACCEPTED)


def test_proposal_nested_values_are_frozen() -> None:
    record: ProposalRecord = proposal_record(UUID(int=1), task_id=UUID(int=2))
    field_name: str = "revision"
    with pytest.raises(ValidationError):
        setattr(record.state.basis.requirement, field_name, 0)
    field_name = "status"
    with pytest.raises(FrozenInstanceError):
        setattr(record.state, field_name, ProposalStatus.READY)


def branch_operation() -> ArchitectureOperation:
    binding: TaskBinding = TaskBinding(
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
        UUID(int=4),
        f"refs/heads/task/{UUID(int=1)}",
        None,
        None,
        TaskGitState.INITIALIZING,
    )
    intent: PublicationIntent = PublicationIntent(
        UUID(int=5),
        CommandKind.CREATE_TASK_BRANCH,
        binding,
        ActorContext.local(binding.task_id),
        "a" * 64,
        "b" * 64,
        datetime(2026, 12, 1, tzinfo=UTC),
        None,
        "c" * 40,
        None,
        "{}",
    )
    return ArchitectureOperation(
        intent, OperationStage.PREPARED, OperationOutcome.PENDING, RecoveryStatus.READY, False
    )


def test_task_initialization_can_succeed_without_recipe_and_require_reconciliation() -> None:
    operation: ArchitectureOperation = branch_operation()
    ready: TaskBinding = replace(
        operation.intent.binding,
        git_state=TaskGitState.READY,
        base_main_sha="c" * 40,
        head_sha="c" * 40,
    )
    complete: ArchitectureOperation = operation.succeed(
        ready,
        recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED,
        diagnostic="External HEAD advanced",
    )
    assert complete.frozen is None
    assert complete.outcome == OperationOutcome.SUCCEEDED
    assert (
        TypeAdapter(ArchitectureOperation).validate_json(
            TypeAdapter(ArchitectureOperation).dump_json(complete)
        )
        == complete
    )
    with pytest.raises(ValueError, match="cannot change outcome"):
        complete.succeed(ready)
    with pytest.raises(ValueError, match="backwards"):
        complete.validate_successor(operation)


def test_early_publication_conflict_can_precede_draft_selection() -> None:
    operation: ArchitectureOperation = branch_operation()
    operation = replace(
        operation, intent=replace(operation.intent, command_kind=CommandKind.PUBLISH_DRAFT)
    )
    error: OperationFailure = OperationFailure(
        operation_id=operation.intent.operation_id,
        status_code=409,
        code="git_head_conflict",
        message="Changed",
    )
    rejected: ArchitectureOperation = operation.reject(error, conflict=True)
    assert rejected.intent.draft_version is None
    assert rejected.frozen is None
    assert rejected.outcome == OperationOutcome.CONFLICT
    assert rejected.result is None
    with pytest.raises(ValueError, match="immutable"):
        operation.validate_successor(
            replace(operation, intent=replace(operation.intent, request_digest="c" * 64))
        )


def test_succeeded_initialization_cannot_replay_an_unready_binding() -> None:
    operation: ArchitectureOperation = branch_operation()
    with pytest.raises(ValueError, match="READY"):
        operation.succeed(operation.intent.binding)


def test_acceptance_receipt_must_extend_its_reviewed_base() -> None:
    record: ProposalRecord = ready_record(proposal_record(UUID(int=1)))
    audit: ProposalDecisionAudit = ProposalDecisionAudit(
        reason=None,
        decision_actor_id=UUID(int=2),
        decision_actor_name="Reviewer",
        decided_at=datetime(2026, 12, 2, tzinfo=UTC),
    )
    with pytest.raises(ValueError, match="base"):
        record.state.accept(
            ProposalAcceptanceReceipt(
                version=record.view.base_version + 2, digest=record.view.candidate_digest or ""
            ),
            audit,
        )


def test_decision_reason_cannot_be_lost_without_its_audit() -> None:
    record: ProposalRecord = proposal_record(UUID(int=1))
    with pytest.raises(ValueError, match="audit"):
        record.view.model_copy(update={"reason": "Undocumented decision"})


def operation_failure(operation: ArchitectureOperation) -> OperationFailure:
    return OperationFailure(
        operation_id=operation.intent.operation_id,
        status_code=409,
        code="git_head_conflict",
        message="Observed HEAD changed",
    )


def ready_initialization_binding(operation: ArchitectureOperation) -> TaskBinding:
    return replace(
        operation.intent.binding,
        git_state=TaskGitState.READY,
        base_main_sha=operation.intent.expected_head,
        head_sha=operation.intent.expected_head,
    )


@pytest.mark.parametrize("outcome", [OperationOutcome.SUCCEEDED, OperationOutcome.REJECTED])
def test_terminal_operation_cannot_omit_its_command_result_or_error(
    outcome: OperationOutcome,
) -> None:
    with pytest.raises(ValueError, match=r"require|Succeeded"):
        replace(branch_operation(), stage=OperationStage.COMPLETED, outcome=outcome)


def test_pending_operation_cannot_announce_an_error_or_a_result() -> None:
    operation: ArchitectureOperation = branch_operation()
    with pytest.raises(ValueError, match="Pending"):
        replace(operation, error=operation_failure(operation))
    with pytest.raises(ValueError, match="Pending"):
        replace(operation, result=ready_initialization_binding(operation))


def test_failed_operation_cannot_also_claim_a_successful_result() -> None:
    operation: ArchitectureOperation = branch_operation()
    failed: ArchitectureOperation = operation.reject(operation_failure(operation))
    with pytest.raises(ValueError, match="without a result"):
        replace(failed, result=ready_initialization_binding(operation))
    with pytest.raises(ValueError, match="cannot change outcome"):
        failed.reject(operation_failure(operation))
    with pytest.raises(ValueError, match="immutable"):
        failed.validate_successor(
            replace(
                failed, error=operation_failure(operation).model_copy(update={"message": "Other"})
            )
        )


def test_operation_rejects_an_error_belonging_to_another_command() -> None:
    operation: ArchitectureOperation = branch_operation()
    with pytest.raises(ValueError, match="identity"):
        operation.reject(
            operation_failure(operation).model_copy(update={"operation_id": UUID(int=99)})
        )


@pytest.mark.parametrize("field", ["project_id", "head_sha"])
def test_initialization_receipt_cannot_change_task_identity_or_original_head(field: str) -> None:
    operation: ArchitectureOperation = branch_operation()
    binding: TaskBinding = ready_initialization_binding(operation)
    changes: dict[str, object] = {field: UUID(int=99) if field == "project_id" else "0" * 40}
    changed: TaskBinding = TypeAdapter(TaskBinding).validate_python(
        {**TypeAdapter(TaskBinding).dump_python(binding), **changes}
    )
    with pytest.raises(ValueError, match=r"differs|READY"):
        operation.succeed(changed)


def test_branch_command_cannot_complete_with_a_publication_result() -> None:
    operation: ArchitectureOperation = branch_operation()
    with pytest.raises(ValueError, match="initialization result"):
        operation.succeed(
            PublicationResult(
                operation_id=operation.intent.operation_id,
                task_id=operation.intent.binding.task_id,
                draft_version=1,
                commit_sha="a" * 40,
                tree_sha="b" * 40,
                model_digest="c" * 64,
            )
        )


def test_base_acceptance_cannot_complete_with_a_git_binding() -> None:
    operation: ArchitectureOperation = branch_operation()
    operation = replace(
        operation,
        intent=replace(operation.intent, command_kind=CommandKind.ACCEPT_DRAFT_BASE),
    )
    with pytest.raises(ValueError, match="draft result"):
        operation.succeed(ready_initialization_binding(operation))


def test_actor_identity_and_operation_intent_cannot_disagree() -> None:
    operation: ArchitectureOperation = branch_operation()
    with pytest.raises(ValueError, match="same task"):
        replace(operation.intent, actor=ActorContext.local(UUID(int=99)))


def test_operation_progress_cannot_reset_inputs_or_prepare_without_them() -> None:
    operation: ArchitectureOperation = branch_operation()
    with pytest.raises(ValueError, match="frozen inputs"):
        operation.mark_git_prepared()
    ready: ArchitectureOperation = replace(operation, inputs_ready=True)
    with pytest.raises(ValueError, match="backwards"):
        ready.validate_successor(operation)
    assert ready.mark_git_prepared().stage == OperationStage.GIT_PREPARED


@pytest.mark.parametrize(
    "changes",
    [
        {"candidate_digest": "a" * 64},
        {"review_digest": "b" * 64},
        {"rationale": "Candidate explanation"},
        {"alternative": "Alternative explanation"},
    ],
)
def test_running_proposal_cannot_publish_a_partial_generation_result(
    changes: dict[str, object],
) -> None:
    view: ProposalView = proposal_record(UUID(int=1)).view
    with pytest.raises(ValueError, match="running proposal"):
        view.model_copy(update=changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"question": "Clarify", "rationale": "Candidate"},
        {"status": ProposalStatus.NEEDS_INPUT},
        {"decision_actor_id": UUID(int=2)},
        {"accepted_version": 2},
        {"accepted_digest": "a" * 64},
    ],
)
def test_proposal_copy_rejects_conflicting_content_and_partial_audit(
    changes: dict[str, object],
) -> None:
    view: ProposalView = proposal_record(UUID(int=1)).view
    with pytest.raises(ValueError, match=r"clarification|NEEDS_INPUT|audit|both version"):
        view.model_copy(update=changes)


def test_terminal_proposal_cannot_change_its_lifecycle_through_copy() -> None:
    record: ProposalRecord = ready_record(proposal_record(UUID(int=1)))
    audit: ProposalDecisionAudit = ProposalDecisionAudit(
        reason="Reviewed rejection",
        decision_actor_id=UUID(int=2),
        decision_actor_name="Reviewer",
        decided_at=datetime(2026, 12, 2, tzinfo=UTC),
    )
    rejected: ProposalView = record.view.with_decision(ProposalStatus.REJECTED, audit)
    with pytest.raises(ValueError, match="cannot change state"):
        rejected.model_copy(update={"status": ProposalStatus.STALE})
    with pytest.raises(ValueError, match="decision transition"):
        rejected.with_decision(ProposalStatus.REJECTED, audit)
    with pytest.raises(ValueError, match="Only READY"):
        rejected.mark_stale(None, ())
    with pytest.raises(ValueError, match="Only READY"):
        rejected.accept(ProposalAcceptanceReceipt(version=2, digest="a" * 64), audit)
    with pytest.raises(ValueError, match="Only READY"):
        replace(record.state, status=ProposalStatus.SUPERSEDED).accept(
            ProposalAcceptanceReceipt(version=2, digest="a" * 64), audit
        )


def test_generation_can_finish_once_and_preserves_identity_and_basis() -> None:
    running: ProposalRecord = proposal_record(UUID(int=1))
    ready: ProposalRecord = ready_record(running)
    assert running.state.finish_generation(ready.view) == ready.state
    with pytest.raises(ValueError, match="running generation"):
        ready.state.finish_generation(ready.view)
    with pytest.raises(ValueError, match="identity or basis"):
        running.state.finish_generation(ready.view.model_copy(update={"proposal_id": UUID(int=99)}))


def test_partial_copy_cannot_drop_fields_from_a_completed_value() -> None:
    decision: DecisionResult = pending_assumption()
    with pytest.raises(ValueError, match="Partial copies"):
        decision.copy(include={"text"})
    assert decision.model_copy(deep=True) == decision
    assert decision.model_copy(deep=True).assumption is not decision.assumption


def frozen_publication() -> ArchitectureOperation:
    operation: ArchitectureOperation = branch_operation()
    operation = replace(
        operation,
        intent=replace(
            operation.intent,
            command_kind=CommandKind.PUBLISH_DRAFT,
            draft_version=1,
            binding=ready_initialization_binding(operation),
        ),
    )
    # These tests cover lifecycle metadata; Git adapter tests own exact object proof.
    recipe: FrozenCommit = FrozenCommit(
        operation.intent.operation_id,
        operation.intent.expected_head,
        (),
        "d" * 40,
        "commit bytes",
        "e" * 40,
        operation.intent.payload_digest,
        "f" * 64,
        (),
        "{}",
    )
    return operation.freeze(recipe)


def publication_receipt(operation: ArchitectureOperation) -> PublicationResult:
    assert operation.frozen is not None
    return PublicationResult(
        operation_id=operation.intent.operation_id,
        task_id=operation.intent.binding.task_id,
        draft_version=1,
        commit_sha=operation.frozen.planned_sha,
        tree_sha=operation.frozen.tree_sha,
        model_digest=operation.frozen.model_digest,
    )


def test_frozen_publication_cannot_remove_or_replace_its_recipe() -> None:
    operation: ArchitectureOperation = frozen_publication()
    assert operation.frozen is not None
    with pytest.raises(ValueError, match="frozen recipe"):
        replace(operation, frozen=None)
    with pytest.raises(ValueError, match="unprepared recipe"):
        operation.freeze(operation.frozen)
    successor: ArchitectureOperation = replace(
        operation, frozen=replace(operation.frozen, planned_sha="0" * 40)
    )
    with pytest.raises(ValueError, match="recipe are immutable"):
        operation.validate_successor(successor)


@pytest.mark.parametrize(
    "changes",
    [
        {"operation_id": UUID(int=99)},
        {"expected_head": "0" * 40},
        {"payload_digest": "0" * 64},
    ],
)
def test_publication_recipe_cannot_belong_to_a_different_intent(
    changes: dict[str, object],
) -> None:
    operation: ArchitectureOperation = frozen_publication()
    assert operation.frozen is not None
    recipe: FrozenCommit = TypeAdapter(FrozenCommit).validate_python(
        {**TypeAdapter(FrozenCommit).dump_python(operation.frozen), **changes}
    )
    with pytest.raises(ValueError, match="differs from operation intent"):
        replace(operation, frozen=recipe)


def test_publication_result_must_identify_its_frozen_commit() -> None:
    operation: ArchitectureOperation = frozen_publication()
    with pytest.raises(ValueError, match="original result"):
        operation.succeed(ready_initialization_binding(operation))
    with pytest.raises(ValueError, match="differs from frozen recipe"):
        operation.succeed(
            publication_receipt(operation).model_copy(update={"commit_sha": "0" * 40})
        )
    evidence: PublicationEvidence = PublicationEvidence(
        True, "e" * 40, "e" * 40, "e" * 40, True, False
    )
    with pytest.raises(ValueError, match="proof and frozen inputs"):
        operation.mark_published(replace(evidence, published=False))
    published: ArchitectureOperation = operation.mark_git_prepared().mark_published(evidence)
    complete: ArchitectureOperation = published.succeed(publication_receipt(operation))
    assert complete.result == publication_receipt(operation)
    with pytest.raises(ValueError, match="proof and frozen inputs"):
        complete.mark_published(evidence)


@pytest.mark.parametrize(("text", "basis"), [(" ", "Basis"), ("Answer", " ")])
def test_answer_value_requires_nonblank_text_and_basis(text: str, basis: str) -> None:
    with pytest.raises(ValueError, match="text and basis"):
        AnswerContent(text, basis)


def test_assumption_value_requires_complete_verification_details() -> None:
    with pytest.raises(ValueError, match="verification and risk details"):
        AssumptionContent(
            AnswerContent("Assume", "Evidence"),
            AnalysisAssumption(" ", "Verify", "Consequence", "Mitigation"),
            UUID(int=1),
        )


def test_resolution_values_reject_pending_and_incomplete_audit() -> None:
    at: datetime = datetime(2026, 12, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="reason and author"):
        ResolutionAudit(" ", UUID(int=1), "Reviewer", at)
    audit: ResolutionAudit = ResolutionAudit("Reviewed", UUID(int=1), "Reviewer", at)
    with pytest.raises(ValueError, match="Unknown assumption resolution"):
        ResolvedAssumption("pending", audit)
    with pytest.raises(ValueError, match="Unknown historical"):
        LegacyResolution("pending")


@pytest.mark.parametrize("digest", ["short", "g" * 64])
def test_document_identity_rejects_incomplete_or_nonhex_digest(digest: str) -> None:
    with pytest.raises(ValueError, match="SHA-256"):
        DocumentVersionIdentity(UUID(int=1), UUID(int=2), digest)


def test_parse_identity_requires_a_named_parser() -> None:
    with pytest.raises(ValueError, match="Parser version"):
        ParseIdentity(" ", "a" * 64)


@pytest.mark.parametrize("version", [0, -1])
def test_acceptance_receipt_requires_a_positive_revision(version: int) -> None:
    with pytest.raises(ValidationError, match="positive version"):
        ProposalAcceptanceReceipt(version=version, digest="a" * 64)


@pytest.mark.parametrize(("version", "digest"), [(0, "a" * 64), (1, "short"), (1, "z" * 64)])
def test_publication_receipt_requires_valid_revision_and_digest(version: int, digest: str) -> None:
    operation: ArchitectureOperation = frozen_publication()
    with pytest.raises(ValidationError, match="positive draft version"):
        publication_receipt(operation).model_copy(
            update={"draft_version": version, "model_digest": digest}
        )


@pytest.mark.parametrize("receipt", [None, "different", "unexpected"])
def test_acceptance_cannot_omit_or_substitute_the_reviewed_receipt(receipt: str | None) -> None:
    view: ProposalView = ready_record(proposal_record(UUID(int=1))).view
    update: dict[str, object] = {
        "status": ProposalStatus.ACCEPTED,
        "decision_actor_id": UUID(int=2),
        "decision_actor_name": "Reviewer",
        "decided_at": datetime(2026, 12, 2, tzinfo=UTC),
    }
    if receipt is not None:
        update.update(accepted_version=view.base_version + 1, accepted_digest="0" * 64)
    if receipt == "unexpected":
        update["status"] = ProposalStatus.READY
    with pytest.raises(ValidationError, match=r"receipt|reviewed candidate"):
        view.model_copy(update=update)


@pytest.mark.parametrize(
    "changes",
    [
        {"data_subject_id": UUID(int=9)},
        {"interaction_subject_id": UUID(int=9)},
        {"expected_base_head": "a" * 40},
    ],
)
def test_proposal_command_copy_preserves_scope_and_confirmed_head_pair(
    changes: dict[str, object],
) -> None:
    record: ProposalRecord = proposal_record(UUID(int=1))
    with pytest.raises(ValidationError, match=r"scope|both HEADs"):
        record.command.model_copy(update=changes)


def test_base_acceptance_preserves_an_invalid_editable_draft_and_checks_its_revision() -> None:
    operation: ArchitectureOperation = branch_operation()
    operation = replace(
        operation,
        intent=replace(
            operation.intent, command_kind=CommandKind.ACCEPT_DRAFT_BASE, draft_version=1
        ),
    )
    result: DraftView = DraftView(
        task_id=operation.intent.binding.task_id,
        version=2,
        last_valid_version=None,
        raw_json="{",
        canonical_json=None,
        model=None,
        validation=ValidationView(
            valid=False,
            issues=(ValidationIssue("invalid_json", None, "", "Invalid JSON candidate"),),
        ),
        author_id=UUID(int=2),
        author_name="Architect",
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        base_head=operation.intent.expected_head,
    )
    assert operation.succeed(result).result == result
    with pytest.raises(ValueError, match="differs from intent"):
        operation.succeed(result.model_copy(update={"version": 3}))


@pytest.mark.parametrize("sha", ["short", "A" * 40])
def test_task_binding_rejects_malformed_git_object_identity(sha: str) -> None:
    operation: ArchitectureOperation = branch_operation()
    with pytest.raises(ValueError, match="40 character hex"):
        replace(operation.intent.binding, head_sha=sha)


def test_ready_git_value_rejects_a_non_task_branch() -> None:
    with pytest.raises(ValueError, match="Invalid ready Git binding"):
        ReadyGitBinding("refs/heads/main", "a" * 40, "b" * 40)


@pytest.mark.parametrize("has_candidate", [True, False])
def test_preview_keeps_candidate_and_digest_together(has_candidate: bool) -> None:
    with pytest.raises(ValueError, match="present together"):
        DesignPreview(
            DesignPreviewStatus.INVALID,
            candidate=ArchitectureModel(UUID(int=1), "Candidate") if has_candidate else None,
            candidate_digest=None if has_candidate else "a" * 64,
        )


@pytest.mark.parametrize("status", [DesignPreviewStatus.CONFLICT, DesignPreviewStatus.NEEDS_INPUT])
def test_unresolved_preview_cannot_present_a_candidate(status: DesignPreviewStatus) -> None:
    with pytest.raises(ValueError, match="unresolved preview"):
        DesignPreview(
            status,
            candidate=ArchitectureModel(UUID(int=1), "Candidate"),
            candidate_digest="a" * 64,
        )


def test_risk_resolution_requires_a_resolved_assumption_and_matching_identity() -> None:
    pending: DecisionResult = pending_assumption()
    risk: RiskView = RiskView(
        id=UUID(int=7), decision_id=pending.decision_id, consequences="Risk", mitigation="Review"
    )
    with pytest.raises(ValueError, match="resolved assumption"):
        pending.resolved_risk(risk)
    audit: ResolutionAudit = ResolutionAudit(
        "Reviewed", UUID(int=8), "Reviewer", datetime(2026, 12, 2, tzinfo=UTC)
    )
    resolved: DecisionResult = pending.resolve("confirmed", audit)
    with pytest.raises(ValueError, match="identities differ"):
        resolved.resolved_risk(risk.model_copy(update={"decision_id": UUID(int=99)}))
    closed: RiskView = resolved.resolved_risk(risk)
    assert closed.status == "closed"
    assert closed.resolution_reason == audit.reason
    assert risk.status == "open"

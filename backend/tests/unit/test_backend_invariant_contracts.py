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
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAcceptanceReceipt,
    ProposalAction,
    ProposalDecisionAudit,
    ProposalStatus,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationFailure,
    OperationOutcome,
    OperationStage,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding, TaskGitState
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.domain.architecture.analysis import (
    LegacyResolution,
    ResolutionAudit,
    ResolvedAssumption,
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


@pytest.mark.parametrize(("start", "end"), [(0, 1), (2, 1), (-1, 0)])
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
    ("window", "output", "service", "shared", "valid"),
    [
        (512, 255, 256, True, False),
        (512, 256, 256, False, False),
        (512, 257, 256, True, False),
        (513, 257, 256, True, False),
        (514, 257, 256, True, True),
        (512, 1024, 256, False, True),
        (512, 1, 0, True, True),
    ],
)
def test_config_and_context_share_budget_boundaries(
    window: int, output: int, service: int, shared: bool, valid: bool
) -> None:
    if valid:
        settings: LLMSettings = LLMSettings(
            context_window=window,
            output_limit=output,
            service_tokens=service,
            shared_context=shared,
        )
        policy: ContextPolicy = ContextPolicy(window, output, service, shared_context=shared)
        assert policy.input_budget > 0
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
        requirement_ids=[UUID(int=6)],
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

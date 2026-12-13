from dataclasses import dataclass
from typing import Final, Literal, Protocol
from uuid import UUID

from pydantic import TypeAdapter

from solution_architect_ai.application.internal.architecture.interactions.interaction_consistency import (
    interaction_link_issues,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    canonical_payload,
    digest_text,
    model_payload,
    model_records,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignBinding,
    DesignDelta,
    DesignPrecondition,
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
)
from solution_architect_ai.domain.architecture.operations import (
    object_usages,
)
from solution_architect_ai.domain.architecture.validation import validate_model


@dataclass(frozen=True)
class DesignReviewPayload:
    version: Literal["design-review-core-1"]
    proposal_id: UUID
    workspace_id: UUID
    input_digest: str
    candidate_digest: str
    diff: tuple[DesignDelta, ...]


REVIEW_ADAPTER: Final[TypeAdapter[DesignReviewPayload]] = TypeAdapter(DesignReviewPayload)


class CandidateContext(Protocol):
    @property
    def model(self) -> ArchitectureModel: ...

    @property
    def input_digest(self) -> str: ...


def full_diff(base: ArchitectureModel, candidate: ArchitectureModel) -> tuple[DesignDelta, ...]:
    before: dict[str, str] = model_records(model_payload(base))
    after: dict[str, str] = model_records(model_payload(candidate))
    return tuple(
        DesignDelta(path, before.get(path), after.get(path))
        for path in sorted(before.keys() | after.keys())
        if before.get(path) != after.get(path)
    )


def describe_candidate(
    context: CandidateContext,
    candidate: ArchitectureModel,
    proposal_id: UUID,
    codec: ArchitectureCodec,
    bindings: tuple[DesignBinding, ...],
) -> DesignPreview:
    validation: ValidationResult = validate_model(candidate)
    validation = ValidationResult(
        (*validation.issues, *interaction_link_issues(context.model, candidate))
    )
    diff: tuple[DesignDelta, ...] = full_diff(context.model, candidate)
    candidate_digest: str = digest_text(codec.encode(candidate))
    expected_old: tuple[DesignPrecondition, ...] = _preconditions(context, diff)
    review_payload: DesignReviewPayload = DesignReviewPayload(
        "design-review-core-1",
        proposal_id,
        context.model.workspace_id,
        context.input_digest,
        candidate_digest,
        diff,
    )
    changed: tuple[UUID, ...] = _changed_ids(diff)
    subjects: set[UUID] = {
        ref.id
        for decision in candidate.decisions
        if decision.id in changed
        for ref in decision.subject_refs
    }
    usages: set[UUID] = {
        usage
        for identifier in {*changed, *subjects}
        for model in (context.model, candidate)
        for usage in object_usages(model, identifier)
    }
    view_ids: set[UUID] = {
        view.id
        for model in (context.model, candidate)
        for view in model.views
        if view.id in {*changed, *usages}
    }
    status: DesignPreviewStatus = (
        DesignPreviewStatus.READY if validation.valid else DesignPreviewStatus.INVALID
    )
    return DesignPreview(
        status,
        candidate,
        candidate_digest,
        digest_text(canonical_payload(review_payload, REVIEW_ADAPTER)),
        diff,
        expected_old,
        bindings,
        validation.issues,
        tuple(sorted(set(changed) | subjects | usages, key=str)),
        tuple(sorted(view_ids, key=str)),
    )


def _changed_ids(diff: tuple[DesignDelta, ...]) -> tuple[UUID, ...]:
    return tuple(
        UUID(item.path.split("/")[1].removesuffix(".json")) for item in diff if "/" in item.path
    )


def _preconditions(
    context: CandidateContext, diff: tuple[DesignDelta, ...]
) -> tuple[DesignPrecondition, ...]:
    records: dict[str, str] = model_records(model_payload(context.model))
    paths: set[str] = records.keys() | {item.path for item in diff}
    return tuple(
        DesignPrecondition(
            path, records.get(path), digest_text(records[path]) if path in records else None
        )
        for path in sorted(paths)
    )

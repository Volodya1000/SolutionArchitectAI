"""Project only selected material into the user message. The digest binds the full audit."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from solution_architect_ai.application.internal.architecture.serialization import (
    canonical_json,
    digest_text,
)
from solution_architect_ai.application.models.inbound.clarification_models import DecisionResult
from solution_architect_ai.application.models.inbound.discussion_basis import (
    DiscussionBasis,
    DiscussionSelection,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementAnchor,
    RefinementContent,
    RequirementRefinement,
)


@dataclass(frozen=True)
class ApprovedRequirement:
    selection: DiscussionSelection
    task_id: UUID
    chat_id: UUID
    snapshot_sha256: str
    approved_revision: RefinementContent
    original_sources: tuple[SourceRef, ...]
    related_revisions: tuple[RefinementAnchor, ...]
    selected_decisions: tuple[DecisionResult, ...]
    addendum_text: str | None
    trust: Literal["architect_approved_data"] = "architect_approved_data"


def approved_requirement(basis: DiscussionBasis) -> ApprovedRequirement:
    refinement: RequirementRefinement = basis.refinement
    return ApprovedRequirement(
        basis.selection,
        refinement.task_id,
        refinement.chat_id,
        digest_text(canonical_json(basis.model_dump(mode="json"))),
        refinement.content,
        tuple(refinement.basis.sources),
        tuple(refinement.basis.related_refinements),
        basis.decisions,
        basis.addendum.text if basis.addendum else None,
    )

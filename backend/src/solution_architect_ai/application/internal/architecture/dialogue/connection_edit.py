"""Deterministic architect edits use the same pinned review and acceptance as AI changes."""

from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import (
    DialogueContext,
    call_refs,
)
from solution_architect_ai.application.internal.architecture.interactions.connection_settings import (
    configure_call,
    merged_provenance,
)
from solution_architect_ai.application.internal.models.dialogue import Change, DialogueReview
from solution_architect_ai.application.models.inbound.first_design import (
    ConnectionDetails,
    DesignCall,
)
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Relationship,
)
from solution_architect_ai.domain.architecture.operations import replace_record


def manual_connection_review(context: DialogueContext, author: UUID) -> DialogueReview:
    link: Relationship = next(
        r for r in context.model.relationships if r.id == context.command.subject_id
    )
    refs: tuple[str, ...] = call_refs(context, link)
    if not refs:
        raise ProposalFailure(
            ProposalErrorCode.INVALID_SELECTION,
            "Связанные требования отсутствуют. Обновите проект по документу.",
        )
    key: str = context.keys[link.id]
    call: DesignCall = DesignCall(
        key=key,
        caller=context.keys[link.source_id],
        target=context.keys[link.target_id],
        name=link.name,
        purpose=attribute_text(link.attributes, "purpose") or link.name,
        refs=refs,
    )
    change: Change = Change(
        tag="change",
        rationale=context.command.request_text,
        alternative="Можно оставить текущие параметры.",
        consequences="После принятия изменятся только параметры выбранного вызова.",
        calls=(call,),
        flows=(),
        participants=(),
        datasets=(),
        assumptions=(),
        unknowns=(),
    )
    return DialogueReview(result=change, authors={key: author}, decision_author=author)


def apply_connection_edit(
    context: DialogueContext,
    model: ArchitectureModel,
    review: DialogueReview,
    provenance: Provenance,
) -> tuple[ArchitectureModel, ArchitectureObject | None]:
    edit: ConnectionDetails | None = context.command.connection_edit
    if (
        edit is None
        or not review.decision_author
        or review != manual_connection_review(context, review.decision_author)
    ):
        raise ValueError("Parameters must come from the reviewed command")
    # The generic dialogue prepares the next revision. Preserve its original attributes
    # and pins so that a manual setting never overwrites the purpose or its evidence.
    previous: Relationship = next(
        r for r in context.model.relationships if r.id == context.command.subject_id
    )
    link: Relationship = replace(
        previous,
        provenance=merged_provenance(previous.provenance, provenance),
        revision=previous.revision + 1,
    )
    base: ArchitectureModel = replace(
        model, relationships=replace_record(model.relationships, link)
    )
    candidate: ArchitectureModel
    contract: ArchitectureObject | None
    candidate, contract = configure_call(base, link.id, edit)
    if candidate == base:
        raise ProposalFailure(
            ProposalErrorCode.INVALID_SELECTION,
            "Такие параметры уже указаны. Измените хотя бы одно значение.",
        )
    return invalidate_changes(context.model, candidate), contract

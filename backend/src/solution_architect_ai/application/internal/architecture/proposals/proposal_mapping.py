from dataclasses import dataclass
from typing import Final, Literal, TypedDict
from uuid import UUID

from pydantic import JsonValue, TypeAdapter

from solution_architect_ai.application.internal.architecture.design.design_explanations import (
    owner_constraint_explanation,
)
from solution_architect_ai.application.internal.architecture.design.design_serialization import (
    JSON_ADAPTER,
    canonical_payload,
    digest_text,
)
from solution_architect_ai.application.internal.architecture.publication.applicability_review import (
    ambiguous_obligations,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignDataProposal,
    DesignInteractionProposal,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignAnalysisRef,
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignDelta,
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAnalysisRef,
    ProposalDelta,
    ProposalEvidence,
    ProposalRequirement,
    ProposalSource,
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisAnswer, AnalysisSnapshot
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator

_LOCATOR_LABELS: Final[dict[LocatorKind, str]] = {
    LocatorKind.LINES: "Строки",
    LocatorKind.PAGE: "Страницы",
    LocatorKind.PARAGRAPH: "Абзацы",
    LocatorKind.TABLE_CELL: "Ячейка таблицы",
}


@dataclass(frozen=True)
class ProposalReviewPayload:
    version: Literal["proposal-review/v1"]
    task_id: UUID
    chat_id: UUID
    proposal_id: UUID
    input_digest: str | None
    pins: JsonValue
    core_review_digest: str | None
    candidate_digest: str | None
    diff: tuple[DesignDelta, ...]


REVIEW_ADAPTER: Final[TypeAdapter[ProposalReviewPayload]] = TypeAdapter(ProposalReviewPayload)


@dataclass(frozen=True)
class ApplicabilityRevisionPayload:
    version: Literal["proposal-applicability-revision/v1"]
    proposal_id: UUID
    review_digest: str | None
    saved_operation_id: UUID | None


APPLICABILITY_REVISION: Final[TypeAdapter[ApplicabilityRevisionPayload]] = TypeAdapter(
    ApplicabilityRevisionPayload
)


def applicability_revision_digest(view: ProposalView, saved_operation_id: UUID | None) -> str:
    """The journal permits each operation ID to persist only once, including no-op decisions.

    Its persisted operation ID is a change identity, not a hash of the choices.
    A repeated command replays its receipt; A→B→A uses three distinct identities.
    Keep this token separate from the exact candidate token used by acceptance.
    """
    return digest_text(
        canonical_payload(
            ApplicabilityRevisionPayload(
                "proposal-applicability-revision/v1",
                view.proposal_id,
                view.review_digest,
                saved_operation_id,
            ),
            APPLICABILITY_REVISION,
        )
    )


class ProposalTextFields(TypedDict):
    rationale: str | None
    alternative: str | None
    question: str | None
    unknown_conditions: tuple[str, ...]
    gap: str | None
    dependent_decision: str | None


class ProposalPreviewFields(ProposalTextFields):
    status: ProposalStatus
    candidate_digest: str | None
    review_digest: str
    diff: tuple[ProposalDelta, ...]
    diagnostics: tuple[str, ...]
    affected_ids: tuple[UUID, ...]
    affected_views: tuple[UUID, ...]
    evidence: tuple[ProposalEvidence, ...]


def requirement_view(
    requirement: Requirement, *, blockers: tuple[str, ...] = ()
) -> ProposalRequirement:
    return ProposalRequirement(
        id=requirement.id,
        revision=requirement.revision,
        code=requirement.code,
        title=requirement.normalized_text[:160],
        text=requirement.original_text,
        sources=tuple(source_view(pin) for pin in requirement.evidence),
        blockers=blockers,
    )


def _review_digest(view: ProposalView, preview: DesignPreview, pins_json: str) -> str:
    payload: ProposalReviewPayload = ProposalReviewPayload(
        "proposal-review/v1",
        view.task_id,
        view.chat_id,
        view.proposal_id,
        view.input_digest,
        JSON_ADAPTER.validate_json(pins_json),
        preview.review_digest,
        preview.candidate_digest,
        preview.diff,
    )
    return digest_text(canonical_payload(payload, REVIEW_ADAPTER))


def preview_view(
    view: ProposalView,
    response: DesignResponse,
    preview: DesignPreview,
    pins_json: str,
    context: DesignContext,
) -> ProposalView:
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignNeedsInput = (
        response.result
    )
    changes: ProposalPreviewFields = {
        "status": ProposalStatus.STALE
        if preview.status == DesignPreviewStatus.CONFLICT
        else ProposalStatus(preview.status.value),
        "candidate_digest": preview.candidate_digest,
        "review_digest": _review_digest(view, preview, pins_json),
        **proposal_text_fields(result, preview, context),
        "diff": tuple(
            ProposalDelta(path=delta.path, before=delta.before, after=delta.after)
            for delta in preview.diff
        ),
        "diagnostics": tuple(
            f"{issue.code}: {issue.entity_id or ''} {issue.field}: {issue.message}"
            for issue in preview.diagnostics
        ),
        "affected_ids": preview.affected_ids,
        "affected_views": preview.affected_view_ids,
        "evidence": _proposal_evidence(response, context),
    }
    return ProposalView.model_validate(
        view.model_dump()
        | changes
        | {
            "applicability_review_available": isinstance(
                result, DesignProposal | DesignDataProposal | DesignInteractionProposal
            )
            and bool(ambiguous_obligations(context))
        }
    )


def _clarification_question(
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignNeedsInput,
    preview: DesignPreview,
    context: DesignContext,
) -> str | None:
    if isinstance(result, DesignNeedsInput):
        return result.question
    if preview.status != DesignPreviewStatus.NEEDS_INPUT or not preview.diagnostics:
        return None
    return "\n".join(
        filter(
            None,
            (
                *(issue.message for issue in preview.diagnostics),
                owner_constraint_explanation(context, result.choice)
                if isinstance(result, DesignProposal)
                else None,
            ),
        )
    )


def _proposal_evidence(
    response: DesignResponse, context: DesignContext
) -> tuple[ProposalEvidence, ...]:
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignNeedsInput = (
        response.result
    )
    claims: list[tuple[str, tuple[DesignCitation, ...]]] = []
    if isinstance(result, DesignProposal | DesignDataProposal | DesignInteractionProposal):
        claims = [
            (result.rationale.statement, result.rationale.evidence),
            (result.alternative.description, result.alternative.evidence),
        ]
        if isinstance(result, DesignProposal):
            claims.extend(
                (candidate.reason.statement, candidate.reason.evidence)
                for candidate in result.considered_candidates
            )
        else:
            claims.extend((operation.name, operation.evidence) for operation in result.operations)
    else:
        claims = [(result.question, result.available_evidence)]
    aliases: dict[str, DesignAlias] = {alias.alias: alias for alias in context.aliases}
    references: list[ProposalEvidence] = []
    claim: str
    citations: tuple[DesignCitation, ...]
    citation: DesignCitation
    for claim, citations in claims:
        for citation in citations:
            alias: DesignAlias = aliases[citation.ref]
            references.append(_evidence_view(claim, citation, alias, context))
    return tuple(references)


def _evidence_view(
    claim: str, citation: DesignCitation, alias: DesignAlias, context: DesignContext
) -> ProposalEvidence:
    analysis_ref: ProposalAnalysisRef | None = _analysis_reference(alias, context)
    return ProposalEvidence(
        claim=claim,
        ref=alias.alias,
        kind=analysis_ref.kind if analysis_ref is not None else alias.ref.kind.value,
        entity_id=analysis_ref.id if analysis_ref is not None else alias.ref.id,
        revision=analysis_ref.revision if analysis_ref is not None else alias.ref.revision,
        quote=citation.quote,
        sources=tuple(source_view(pin) for pin in alias.pins),
        analysis_ref=analysis_ref,
        context_text=alias.text,
    )


def source_view(pin: SourcePin) -> ProposalSource:
    return ProposalSource(
        id=pin.id,
        quote=pin.quote or "",
        locator=_source_locator(pin),
        view_url=f"/documents?version={pin.version_id}&fragment={pin.fragment_id}"
        if pin.fragment_id is not None
        else None,
    )


def _source_locator(pin: SourcePin) -> str:
    locator: SourceLocator | None = pin.locator
    if locator is None:
        return pin.section or "Источник"
    position: str = (
        str(locator.start) if locator.start == locator.end else f"{locator.start}-{locator.end}"
    )
    section: str = f" · {locator.section}" if locator.section else ""
    return f"{_LOCATOR_LABELS[locator.kind]} {position}{section}"


def _analysis_reference(alias: DesignAlias, context: DesignContext) -> ProposalAnalysisRef | None:
    reference: DesignAnalysisRef | None = alias.analysis_ref
    if reference is None:
        return None
    snapshot: AnalysisSnapshot | None = context.model.analysis
    answer: AnalysisAnswer | None = (
        next(
            (
                item
                for item in snapshot.answers
                if item.operation_id == reference.id and item.revision == reference.revision
            ),
            None,
        )
        if snapshot is not None and reference.kind == "answer"
        else None
    )
    if answer is None:
        return ProposalAnalysisRef.model_validate(reference)
    return ProposalAnalysisRef(
        kind=reference.kind,
        id=reference.id,
        revision=reference.revision,
        run_id=reference.run_id,
        cycle=reference.cycle,
        question_id=reference.question_id,
        question_revision=reference.question_revision,
        decision_id=reference.decision_id,
        source_versions=reference.source_versions,
        answer_kind=answer.kind,
        status=answer.resolution,
        author=answer.author,
        created_at=answer.created_at,
        unverified_assumption=answer.assumption is not None and answer.resolution != "confirmed",
    )


def requirement_choice(model: ArchitectureModel, requirement: Requirement) -> ProposalRequirement:
    blockers: tuple[str, ...] = (
        ()
        if model.analysis is None
        else tuple(
            f"{question.text} — {question.dependent_decision}"
            for question in model.analysis.questions
            if question.status == "open" and requirement.id in question.requirement_ids
        )
    )
    return requirement_view(requirement, blockers=blockers)


def proposal_text_fields(
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignNeedsInput,
    preview: DesignPreview,
    context: DesignContext,
) -> ProposalTextFields:
    if isinstance(result, DesignNeedsInput):
        return {
            "rationale": None,
            "alternative": None,
            "question": result.question,
            "gap": result.gap,
            "dependent_decision": result.dependent_decision,
            "unknown_conditions": (),
        }
    if preview.status == DesignPreviewStatus.NEEDS_INPUT:
        return {
            "rationale": None,
            "alternative": None,
            "question": _clarification_question(result, preview, context),
            "gap": "\n".join(issue.message for issue in preview.diagnostics) or None,
            "dependent_decision": "Подтвердить основания и допустимую границу перед подготовкой изменения.",
            "unknown_conditions": tuple(result.unknown_conditions),
        }
    return {
        "rationale": "\n".join(
            filter(
                None,
                (
                    result.rationale.statement,
                    owner_constraint_explanation(context, result.choice)
                    if isinstance(result, DesignProposal)
                    else None,
                ),
            )
        ),
        "alternative": "\n".join(
            (
                result.alternative.description,
                result.alternative.consequences,
                result.alternative.boundaries,
            )
        ),
        "question": None,
        "gap": None,
        "dependent_decision": None,
        "unknown_conditions": tuple(result.unknown_conditions),
    }

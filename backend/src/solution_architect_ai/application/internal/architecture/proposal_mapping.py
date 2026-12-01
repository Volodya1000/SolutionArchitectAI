import json
from hashlib import sha256
from typing import Final

from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAnalysisRef,
    ProposalDelta,
    ProposalEvidence,
    ProposalRequirement,
    ProposalSource,
    ProposalView,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisAnswer, AnalysisSnapshot
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator

_LOCATOR_LABELS: Final[dict[LocatorKind, str]] = {
    LocatorKind.LINES: "Строки",
    LocatorKind.PAGE: "Страницы",
    LocatorKind.PARAGRAPH: "Абзацы",
    LocatorKind.TABLE_CELL: "Ячейка таблицы",
}


def requirement_view(requirement: Requirement) -> ProposalRequirement:
    return ProposalRequirement(
        id=requirement.id,
        revision=requirement.revision,
        code=requirement.code,
        title=requirement.normalized_text[:160],
        text=requirement.original_text,
        sources=tuple(source_view(pin) for pin in requirement.evidence),
    )


def review_digest(view: ProposalView, preview: DesignPreview, pins_json: str) -> str:
    values: dict[str, object] = {
        "version": "proposal-review/v1",
        "task_id": str(view.task_id),
        "chat_id": str(view.chat_id),
        "proposal_id": str(view.proposal_id),
        "input_digest": view.input_digest,
        "pins": json.loads(pins_json),
        "core_review_digest": preview.review_digest,
        "candidate_digest": preview.candidate_digest,
        "diff": [
            ProposalDelta(path=delta.path, before=delta.before, after=delta.after).model_dump()
            for delta in preview.diff
        ],
    }
    return sha256(
        json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()


def preview_view(
    view: ProposalView,
    response: DesignResponse,
    preview: DesignPreview,
    pins_json: str,
    context: DesignContext,
) -> ProposalView:
    result: DesignProposal | DesignNeedsInput = response.result
    return view.model_copy(
        update={
            "status": "stale" if preview.status == "conflict" else preview.status,
            "candidate_digest": preview.candidate_digest,
            "review_digest": review_digest(view, preview, pins_json),
            "rationale": result.rationale.statement if isinstance(result, DesignProposal) else None,
            "alternative": "\n".join(
                (
                    result.alternative.description,
                    result.alternative.consequences,
                    result.alternative.boundaries,
                )
            )
            if isinstance(result, DesignProposal)
            else None,
            "question": result.question if isinstance(result, DesignNeedsInput) else None,
            "unknown_conditions": tuple(result.unknown_conditions)
            if isinstance(result, DesignProposal)
            else (),
            "gap": result.gap if isinstance(result, DesignNeedsInput) else None,
            "dependent_decision": result.dependent_decision
            if isinstance(result, DesignNeedsInput)
            else None,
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
            "evidence": proposal_evidence(response, context),
        }
    )


def proposal_evidence(
    response: DesignResponse, context: DesignContext
) -> tuple[ProposalEvidence, ...]:
    result: DesignProposal | DesignNeedsInput = response.result
    claims: list[tuple[str, list[DesignCitation]]] = []
    if isinstance(result, DesignProposal):
        claims = [
            (result.rationale.statement, result.rationale.evidence),
            (result.alternative.description, result.alternative.evidence),
        ]
        claims.extend(
            (candidate.reason.statement, candidate.reason.evidence)
            for candidate in result.considered_candidates
        )
    else:
        claims = [(result.question, result.available_evidence)]
    aliases: dict[str, DesignAlias] = {alias.alias: alias for alias in context.aliases}
    references: list[ProposalEvidence] = []
    for claim, citations in claims:
        for citation in citations:
            alias: DesignAlias = aliases[citation.ref]
            references.append(evidence_view(claim, citation, alias, context))
    return tuple(references)


def evidence_view(
    claim: str, citation: DesignCitation, alias: DesignAlias, context: DesignContext
) -> ProposalEvidence:
    analysis_ref: ProposalAnalysisRef | None = analysis_reference(alias, context)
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
        locator=source_locator(pin),
        view_url=f"/documents?version={pin.version_id}&fragment={pin.fragment_id}"
        if pin.fragment_id is not None
        else None,
    )


def source_locator(pin: SourcePin) -> str:
    locator: SourceLocator | None = pin.locator
    if locator is None:
        return pin.section or "Источник"
    position: str = (
        str(locator.start) if locator.start == locator.end else f"{locator.start}-{locator.end}"
    )
    section: str = f" · {locator.section}" if locator.section else ""
    return f"{_LOCATOR_LABELS[locator.kind]} {position}{section}"


def analysis_reference(alias: DesignAlias, context: DesignContext) -> ProposalAnalysisRef | None:
    if alias.analysis_ref is None:
        return None
    reference: ProposalAnalysisRef = ProposalAnalysisRef.model_validate(alias.analysis_ref)
    snapshot: AnalysisSnapshot | None = context.model.analysis
    if snapshot is None or reference.kind != "answer":
        return reference
    answer: AnalysisAnswer | None = next(
        (
            item
            for item in snapshot.answers
            if item.operation_id == reference.id and item.revision == reference.revision
        ),
        None,
    )
    if answer is None:
        return reference
    return reference.model_copy(
        update={
            "answer_kind": answer.kind,
            "status": answer.resolution,
            "author": answer.author,
            "created_at": answer.created_at,
            "unverified_assumption": answer.assumption is not None
            and answer.resolution != "confirmed",
        }
    )

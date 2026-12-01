import json
from hashlib import sha256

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
    ProposalDelta,
    ProposalEvidence,
    ProposalRequirement,
    ProposalSource,
    ProposalView,
)
from solution_architect_ai.domain.architecture.requirements import Requirement


def requirement_view(requirement: Requirement) -> ProposalRequirement:
    return ProposalRequirement(
        id=requirement.id,
        revision=requirement.revision,
        code=requirement.code,
        title=requirement.normalized_text[:160],
        text=requirement.original_text,
        sources=tuple(
            ProposalSource(id=pin.id, quote=pin.quote or "", locator=str(pin.locator))
            for pin in requirement.evidence
        ),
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
            references.append(
                ProposalEvidence(
                    claim=claim,
                    ref=alias.alias,
                    kind=alias.ref.kind.value,
                    entity_id=alias.ref.id,
                    revision=alias.ref.revision,
                    quote=citation.quote,
                    sources=tuple(
                        ProposalSource(id=pin.id, quote=pin.quote or "", locator=str(pin.locator))
                        for pin in alias.pins
                    ),
                )
            )
    return tuple(references)

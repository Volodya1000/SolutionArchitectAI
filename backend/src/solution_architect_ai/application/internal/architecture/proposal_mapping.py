import json
from hashlib import sha256

from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalDelta,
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
    view: ProposalView, response: DesignResponse, preview: DesignPreview, pins_json: str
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
        }
    )

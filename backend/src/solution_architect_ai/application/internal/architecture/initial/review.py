from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.initial.candidate import allocate
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_generation_snapshot import (
    generation_snapshot,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    review_digest,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_runtime import (
    ProposalRuntime,
)
from solution_architect_ai.application.internal.architecture.serialization import digest_text
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignQuestion,
)
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesignBasis,
    FirstReview,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalBasis,
    ProposalDelta,
    ProposalIdentity,
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot


def first_record(
    actor: ActorContext,
    chat_id: UUID,
    command: StartFirstDesign,
    base: VerifiedProposalBase,
    runtime: ProposalRuntime,
    *,
    codec: ArchitectureCodec,
) -> tuple[ProposalRecord, FirstDesignContext]:
    context: FirstDesignContext = first_context(base.model)
    snapshot: AnalysisSnapshot | None = base.model.analysis
    if not snapshot:
        raise ProposalBaseChanged()
    proposal_id: UUID = uuid4()
    basis: FirstDesignBasis = FirstDesignBasis(
        run_id=snapshot.run_id,
        cycle=snapshot.cycle,
        resume_version=snapshot.resume_version,
        digest=snapshot.digest,
        namespace=proposal_id,
        title=f"Принятый анализ · {len(snapshot.requirement_refs)} требований",
    )
    identity: ProposalIdentity = ProposalIdentity(
        design_scope=command.design_scope,
        proposal_id=proposal_id,
        message_id=proposal_id,
        task_id=actor.task_id,
        chat_id=chat_id,
        parent_proposal_id=None,
        request_text=command.request_text,
        author_name=actor.name,
        created_at=datetime.now(UTC),
    )
    view: ProposalView = ProposalView.started(
        identity,
        ProposalBasis(
            base_version=base.pins.version,
            base_digest=base.pins.digest,
            base_head=base.pins.effective_base_head,
            observed_head=base.pins.observed_head,
            input_digest=context.input_digest,
            requirement=basis,
            view_id=allocate(proposal_id, "view"),
        ),
        context.coverage,
        runtime.profile_json,
    )
    return ProposalRecord(
        ProposalState.from_view(view),
        command,
        codec.encode(base.model),
        TypeAdapter(ProposalBasePins).dump_json(base.pins).decode(),
        context.manifest_json,
        generation_snapshot(context, runtime.profile, runtime.profile_json),
        datetime.now(UTC) + timedelta(seconds=runtime.deadline_seconds),
    ), context


def child_record(
    parent: ProposalRecord, actor: ActorContext, command: StartFirstDesign, deadline: float
) -> ProposalRecord:
    proposal_id: UUID = uuid4()
    identity: ProposalIdentity = parent.state.identity.model_copy(
        update={
            "proposal_id": proposal_id,
            "message_id": proposal_id,
            "parent_proposal_id": parent.view.proposal_id,
            "request_text": command.request_text,
            "author_name": actor.name,
            "created_at": datetime.now(UTC),
        }
    )
    view: ProposalView = ProposalView.started(
        identity, parent.state.basis, parent.view.coverage, parent.view.model_profile
    )
    return replace(
        parent,
        state=ProposalState.from_view(view),
        command=command,
        response_json=None,
        candidate_json=None,
        deadline=datetime.now(UTC) + timedelta(seconds=deadline),
    )


def first_view(
    record: ProposalRecord,
    context: FirstDesignContext,
    result: FirstReview | FirstDesignQuestion,
    preview: DesignPreview,
) -> ProposalView:
    view: ProposalView = record.state.generation_input()
    fields: dict[str, object] = {
        "status": ProposalStatus(preview.status.value),
        "candidate_digest": preview.candidate_digest,
        "review_digest": digest_text(
            review_digest(view, preview, record.pins_json) + result.model_dump_json()
        ),
        "diff": tuple(
            ProposalDelta(path=d.path, before=d.before, after=d.after) for d in preview.diff
        ),
        "diagnostics": tuple(issue.message for issue in preview.diagnostics),
        "affected_ids": preview.affected_ids,
        "affected_views": preview.affected_view_ids,
        "evidence": tuple(g.evidence for g in context.grounds.values()),
    }
    if isinstance(result, FirstDesignQuestion):
        fields.update(
            question=result.question, gap=result.gap, dependent_decision=result.dependent_decision
        )
    else:
        fields.update(
            first_design=result,
            rationale=result.design.rationale,
            alternative=f"{result.design.alternative} {result.design.consequences}",
            unknown_conditions=result.design.unknowns,
        )
    return ProposalView.model_validate(view.model_dump() | fields)

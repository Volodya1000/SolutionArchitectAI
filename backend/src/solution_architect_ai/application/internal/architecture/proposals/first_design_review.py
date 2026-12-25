from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.dialogue.candidate import (
    explanation_text,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import (
    dialogue_context,
)
from solution_architect_ai.application.internal.architecture.dialogue.impact import reviewed_deltas
from solution_architect_ai.application.internal.architecture.initial.candidate import allocate
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    previous_design,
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
from solution_architect_ai.application.internal.models.dialogue import (
    Change,
    DialogueResponse,
    Explanation,
)
from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignQuestion,
)
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesignBasis,
    FirstReview,
    PriorDesign,
    StartDialogue,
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


@dataclass(frozen=True)
class DesignDiscussion:
    actor: ActorContext
    chat_id: UUID
    feedback: str | None = None
    previous: PriorDesign | None = None


def first_record(
    discussion: DesignDiscussion,
    command: StartFirstDesign | StartDialogue,
    base: VerifiedProposalBase,
    runtime: ProposalRuntime,
    *,
    codec: ArchitectureCodec,
) -> tuple[ProposalRecord, FirstDesignContext]:
    context: FirstDesignContext = (
        dialogue_context(base.model, command, discussion.feedback)
        if isinstance(command, StartDialogue)
        else first_context(base.model, base.mitigations, discussion.previous)
    )
    snapshot: AnalysisSnapshot | None = base.model.analysis
    if not snapshot:
        raise ProposalBaseChanged()
    proposal_id: UUID = uuid4()
    title: str = f"Принятый анализ · {len(snapshot.requirement_refs)} требований"
    if isinstance(command, StartDialogue):
        names: dict[UUID, str] = {o.id: o.name for o in base.model.objects}
        names.update({r.id: r.name for r in base.model.relationships})
        name: str = names[command.subject_id]
        projection: str = "Данные и потоки" if command.projection == "data" else "Системы и вызовы"
        title = f"{projection} · {name}"
    basis: FirstDesignBasis = FirstDesignBasis(
        run_id=snapshot.run_id,
        cycle=snapshot.cycle,
        resume_version=snapshot.resume_version,
        digest=snapshot.digest,
        namespace=proposal_id,
        title=title,
        # In a chain of corrections the parent may already have discarded manual
        # properties. The user still needs the baseline that acceptance replaces.
        replaced_draft=previous_design(base.model, "Сохранённая архитектура", "draft")
        if discussion.previous
        and discussion.previous.replaces_draft
        and discussion.previous.source == "proposal"
        else None,
        previous=discussion.previous,
    )
    identity: ProposalIdentity = ProposalIdentity(
        design_scope=command.design_scope,
        proposal_id=proposal_id,
        message_id=proposal_id,
        task_id=discussion.actor.task_id,
        chat_id=discussion.chat_id,
        parent_proposal_id=command.parent_proposal_id,
        feedback=discussion.feedback,
        data_subject_id=command.subject_id
        if isinstance(command, StartDialogue) and command.projection == "data"
        else None,
        interaction_subject_id=command.subject_id
        if isinstance(command, StartDialogue) and command.projection == "interactions"
        else None,
        request_text=command.request_text,
        author_name=discussion.actor.name,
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
            view_id=command.view_id
            if isinstance(command, StartDialogue)
            else allocate(proposal_id, "view"),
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
    result: FirstReview | FirstDesignQuestion | DialogueResponse,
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
    if isinstance(result, DialogueResponse):
        fields["diff"] = reviewed_deltas(
            context.model,
            preview,
            transport=isinstance(record.command, StartDialogue)
            and record.command.connection_edit is not None,
        )
        reply: Change | Explanation | FirstDesignQuestion = result.result
        if isinstance(reply, FirstDesignQuestion):
            fields.update(
                question=reply.question,
                gap=reply.gap,
                dependent_decision=reply.dependent_decision,
                evidence=(),
            )
        elif isinstance(reply, Explanation):
            fields.update(
                rationale=explanation_text(context, reply),
                evidence=tuple(context.grounds[k].evidence for k in reply.refs),
            )
        else:
            fields.update(
                rationale=reply.rationale,
                alternative=f"{reply.alternative} {reply.consequences}",
                unknown_conditions=(
                    *reply.unknowns,
                    *(f"Допущение — {a}" for a in reply.assumptions),
                ),
                evidence=tuple(context.grounds[k].evidence for k in reply.references()),
            )
    elif isinstance(result, FirstDesignQuestion):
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

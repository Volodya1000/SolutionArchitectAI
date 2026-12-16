"""An explicit architect decision over the server-selected frozen catalogue."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.applicability.readiness import (
    support_issue,
)
from solution_architect_ai.application.internal.architecture.applicability.review import (
    ambiguous_obligations,
    applicability_snapshot,
    checked_review,
    current_review,
)
from solution_architect_ai.application.internal.architecture.proposals.discussion_review import (
    compare_discussion,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    locked_base,
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    command_digest,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    applicability_revision_digest,
    preview_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_review_context import (
    proposal_context,
    saved_applicability,
)
from solution_architect_ai.application.internal.architecture.review.component_preview import (
    chosen_component,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.architecture.review.validation import (
    checked_proposal,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.sources.proposal_source import (
    source_view,
)
from solution_architect_ai.application.internal.context.actor_context import ensure_can_write
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    REVIEW,
    ApplicabilityAudit,
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignDataProposal,
    DesignInteractionProposal,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.applicability_models import (
    Applicability,
    ApplicabilityChoice,
    ApplicabilityRow,
    ApplicabilityView,
    ConfirmApplicability,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
)
from solution_architect_ai.application.models.inbound.task_models import TaskArchitectureStatus
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureProposalReader,
)
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement
from solution_architect_ai.domain.proposals import ProposalTransition, transition_targets


def _require_pending(record: ProposalRecord) -> None:
    if record.view.design_scope in {
        "initial_architecture",
        "architecture_dialogue",
    } or not transition_targets(record.view.status, ProposalTransition.APPLICABILITY):
        raise ArchitectureFailure(
            "proposal_state_conflict", "Проверка применимости доступна до принятия предложения"
        )


def review_available(record: ProposalRecord, model: ArchitectureModel) -> bool:
    if record.view.design_scope in {
        "initial_architecture",
        "architecture_dialogue",
    } or not transition_targets(record.view.status, ProposalTransition.APPLICABILITY):
        return False
    try:
        context: DesignContext = proposal_context(record, model)
        _review_response(record, context)
    except (ValueError, ArchitectureFailure):
        return False
    return True


def current_readiness_view(
    record: ProposalRecord, base: VerifiedProposalBase, codec: ArchitectureCodec
) -> ProposalView:
    if record.view.design_scope in {"initial_architecture", "architecture_dialogue"}:
        validated_candidate(record, base, codec)
        return record.view
    context: DesignContext = proposal_context(record, base.model)
    response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
    candidate: DesignPreview = preview(
        context, response, record.view.proposal_id, codec, applicability=saved_applicability(record)
    )
    if candidate.status != "ready":
        return preview_view(record.view, response, candidate, record.pins_json, context)
    validated_candidate(record, base, codec)
    return record.view


def _review_response(record: ProposalRecord, context: DesignContext) -> DesignResponse:
    response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
    if not isinstance(
        checked_proposal(context, response),
        DesignProposal | DesignDataProposal | DesignInteractionProposal,
    ) or not ambiguous_obligations(context):
        raise ArchitectureFailure(
            "proposal_state_conflict", "Предложение не требует подтверждения неоднозначной области"
        )
    return response


def _review_row(
    context: DesignContext,
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal,
    kind: SubjectKind,
    item: Requirement | ArchitectureRule,
    review: ApplicabilityReview | None,
) -> ApplicabilityRow:
    choice: ApplicabilityChoice = (
        next(
            (row for row in review.choices if row.id == item.id and row.kind == kind),
            ApplicabilityChoice(
                kind=SubjectKind.REQUIREMENT if isinstance(item, Requirement) else SubjectKind.RULE,
                id=item.id,
                revision=item.revision,
                applicability=Applicability.UNRESOLVED,
            ),
        )
        if review
        else ApplicabilityChoice(
            kind=SubjectKind.REQUIREMENT if isinstance(item, Requirement) else SubjectKind.RULE,
            id=item.id,
            revision=item.revision,
            applicability=Applicability.UNRESOLVED,
        )
    )
    problem: ValidationIssue | None = support_issue(context, result, item)
    return ApplicabilityRow(
        kind=choice.kind,
        id=item.id,
        revision=item.revision,
        title=item.code or str(item.id),
        text=item.original_text if isinstance(item, Requirement) else item.text,
        sources=tuple(source_view(pin) for pin in item.evidence),
        support_problem=problem.message if problem else None,
        choice=choice,
    )


class ProposalApplicability:
    def __init__(
        self,
        context: StoreContext[ProposalStore],
        preflight: ProposalPreflight,
        task: ArchitectureTaskContext[ArchitectureProposalReader],
        codec: ArchitectureCodec,
        publication: PublicationRuntime,
    ) -> None:
        self.context: StoreContext[ProposalStore] = context
        self.preflight: ProposalPreflight = preflight
        self.task: ArchitectureTaskContext[ArchitectureProposalReader] = task
        self.codec: ArchitectureCodec = codec
        self.publication: PublicationRuntime = publication

    async def _record(self, proposal_id: UUID) -> ProposalRecord:
        store: ProposalStore
        async with self.context.open() as store:
            record: ProposalRecord = await store.get(proposal_id)
        decoded: DecodedModel = self.codec.decode(record.base_json)
        if decoded.model is None:
            raise ArchitectureFailure("proposal_snapshot_corrupt", "Сохранённая база недоступна")
        # Do not expose a partial catalogue when a source is inaccessible.
        await self.preflight.verify(decoded.model)
        return record

    async def _base(self, record: ProposalRecord) -> VerifiedProposalBase:
        if record.view.discussion is not None:
            return await self.preflight.current_base(record)
        return await self.preflight.load(
            record.view.base_version,
            record.view.base_digest,
            EntityRevision(
                record.scoped_command.requirement_id, record.scoped_command.requirement_revision
            ),
            record.scoped_command.view_id,
        )

    async def get(self, proposal_id: UUID) -> ApplicabilityView:
        record: ProposalRecord = await self._record(proposal_id)
        _require_pending(record)
        base: VerifiedProposalBase = await self._base(record)
        context: DesignContext = proposal_context(record, base.model)
        response: DesignResponse = _review_response(record, context)
        if not isinstance(
            response.result, DesignProposal | DesignDataProposal | DesignInteractionProposal
        ):
            raise ArchitectureFailure(
                "proposal_state_conflict", "Нет предложения для проверки области"
            )
        review: ApplicabilityReview | None = saved_applicability(record)
        if review is not None and not current_review(context, response, proposal_id, review):
            raise ArchitectureFailure("proposal_review_conflict", "Проверка применимости устарела")
        return ApplicabilityView(
            proposal_id=proposal_id,
            snapshot_digest=applicability_snapshot(context, response, proposal_id),
            review_digest=applicability_revision_digest(
                record.view, review.audit.operation_id if review else None
            ),
            base_version=base.pins.version,
            requirement=record.view.requirement.title,
            target=(
                chosen_component(context, response.result, proposal_id).name
                if isinstance(response.result, DesignProposal)
                else ", ".join(operation.name for operation in response.result.operations)
            ),
            rationale=response.result.rationale.statement,
            rows=tuple(
                _review_row(context, response.result, kind, item, review)
                for kind, item in ambiguous_obligations(context)
            ),
            can_review=self.task.actor.can_write,
            actor_name=review.audit.actor_name if review else None,
            decided_at=review.audit.decided_at if review else None,
        )

    async def confirm(self, proposal_id: UUID, command: ConfirmApplicability) -> ProposalView:
        ensure_can_write(self.task.actor)
        record: ProposalRecord = await self._record(proposal_id)
        digest: str = command_digest(
            self.task.actor.id,
            self.task.actor.task_id,
            record.view.chat_id,
            f"applicability/{proposal_id}",
            command,
        )
        store: ProposalStore
        async with self.context.open() as store:
            replay: ProposalView | None = await store.replay_applicability(
                command.operation_id, digest
            )
        if replay is not None:
            return replay
        verified: VerifiedProposalBase = await self._base(record)
        async with (
            self.publication.lock.acquire(self.task.scope.repository_id),
            self.publication.repository.hold_ref(
                self.task.scope, self.task.binding.branch_ref or "", verified.pins.observed_head
            ),
            self.context.open() as store,
        ):
            await store.lock_commands()
            replay = await store.replay_applicability(command.operation_id, digest)
            if replay is not None:
                return replay
            if record.view.discussion is not None:
                await store.chat(record.view.chat_id, lock=True)
            await store.architecture.publication.lock_task(self.task.scope.workspace_id)
            current: ProposalRecord = await store.get(proposal_id, lock=True)
            base: VerifiedProposalBase = await self._locked_base(store, current, command, verified)
            await compare_discussion(store, current, lock=True)
            updated: ProposalRecord = self._confirmed(current, base, command)
            await self._registered_model(store, base.model)
            if updated.candidate_json is not None:
                decoded: DecodedModel = self.codec.decode(updated.candidate_json)
                if decoded.model is None:
                    raise ArchitectureFailure(
                        "proposal_candidate_invalid", "Кандидат не прошёл проверку"
                    )
                await self._registered_model(store, decoded.model)
            await store.save_applicability(updated, command.operation_id, digest)
            return updated.view

    async def _locked_base(
        self,
        store: ProposalStore,
        record: ProposalRecord,
        command: ConfirmApplicability,
        verified: VerifiedProposalBase,
    ) -> VerifiedProposalBase:
        _require_pending(record)
        review: ApplicabilityReview | None = saved_applicability(record)
        if (
            record.view.base_version != command.expected_version
            or applicability_revision_digest(
                record.view, review.audit.operation_id if review else None
            )
            != command.expected_review_digest
        ):
            raise ArchitectureFailure("proposal_review_conflict", "Версия предложения изменилась")
        revision: DraftRevision | None = await store.architecture.current(
            self.task.actor.task_id, lock=True
        )
        status: TaskArchitectureStatus = await store.architecture.publication.architecture_status(
            self.task.scope.workspace_id
        )
        return locked_base(
            record,
            revision,
            replace(status, observed_head=verified.pins.observed_head),
            self.task.binding,
            verified,
            self.codec,
        )

    def _confirmed(
        self, record: ProposalRecord, base: VerifiedProposalBase, command: ConfirmApplicability
    ) -> ProposalRecord:
        context: DesignContext = proposal_context(record, base.model)
        response: DesignResponse = _review_response(record, context)
        try:
            review: ApplicabilityReview = checked_review(
                context,
                response,
                record.view.proposal_id,
                command.choices,
                audit=ApplicabilityAudit(
                    self.task.actor.id,
                    self.task.actor.name,
                    datetime.now(UTC),
                    command.operation_id,
                ),
                expected_snapshot=command.snapshot_digest,
            )
        except ValueError as error:
            raise ArchitectureFailure("proposal_review_conflict", str(error)) from None
        candidate: DesignPreview = preview(
            context, response, record.view.proposal_id, self.codec, applicability=review
        )
        return replace(
            record,
            state=ProposalState.from_view(
                preview_view(record.view, response, candidate, record.pins_json, context)
            ),
            candidate_json=self.codec.encode(candidate.candidate) if candidate.candidate else None,
            applicability_json=REVIEW.dump_json(review).decode(),
        )

    async def _registered_model(self, store: ProposalStore, model: ArchitectureModel) -> None:
        issues: tuple[
            ValidationIssue, ...
        ] = await store.architecture.validate_registered_revisions(
            self.task.scope.workspace_id, model
        )
        if issues:
            raise ArchitectureFailure("proposal_revision_conflict", "Редакции основания изменились")

"""Atomically append the exact reviewed candidate and its durable decision receipt."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    locked_base,
    require_review,
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    command_digest,
    require_transition,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_staleness import (
    read_stale_base,
    verify_stale_view,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.workspace.draft_validation import (
    validate_draft_for_save,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.first_design import (
    StartDialogue,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAcceptanceReceipt,
    ProposalAction,
    ProposalCommand,
    ProposalDecisionAudit,
    ProposalStaleBase,
    ProposalView,
)
from solution_architect_ai.application.models.inbound.task_models import TaskArchitectureStatus
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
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
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class ProposalAcceptance:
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
        self.publication: PublicationRuntime = publication
        self.task: ArchitectureTaskContext[ArchitectureProposalReader] = task
        self.actor: ActorContext = task.actor
        self.codec: ArchitectureCodec = codec

    async def accept(self, proposal_id: UUID, command: ProposalCommand) -> ProposalView:
        ensure_can_write(self.actor)
        result: ProposalView = await self._accept(proposal_id, command)
        return await verify_stale_view(result, self.preflight, self.task, self.codec)

    async def _accept(self, proposal_id: UUID, command: ProposalCommand) -> ProposalView:
        store: ProposalStore
        async with self.context.open() as store:
            record: ProposalRecord = await store.get(proposal_id)
        decoded: DecodedModel = self.codec.decode(record.base_json)
        if decoded.model is None:
            raise ArchitectureFailure("proposal_snapshot_corrupt", "Сохранённая база недоступна")
        # Verify protected source access before returning even a completed receipt.
        await self.preflight.verify(decoded.model)
        digest: str = command_digest(
            self.actor.id, self.actor.task_id, record.view.chat_id, f"accept/{proposal_id}", command
        )
        replay: ProposalView | None = await self._replay(command, digest)
        if replay is not None:
            return replay
        require_review(record, command)
        require_transition(record.view.status, ProposalAction.ACCEPT)
        try:
            verified: VerifiedProposalBase = await self.preflight.current_base(record)
            validated_candidate(record, verified, self.codec)
            return await self._commit(record, command, digest, verified)
        except ArchitectureFailure as error:
            if error.code == "git_ref_busy":
                # No changed base was observed. Keep both proposal and operation retryable.
                raise
            return await self._stale(record, command, digest, error)

    async def _replay(self, command: ProposalCommand, digest: str) -> ProposalView | None:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.replay_acceptance(command.operation_id, digest)

    async def _commit(
        self,
        record: ProposalRecord,
        command: ProposalCommand,
        digest: str,
        verified: VerifiedProposalBase,
    ) -> ProposalView:
        scope: RepositoryScope = self.task.scope
        branch: str = self.task.binding.ready_git.branch_ref
        async with self.publication.lock.acquire(scope.repository_id):
            replay: ProposalView | None = await self._replay(command, digest)
            if replay is not None:
                return replay
            # The SQL context exits (and commits) before either writer guard releases.
            async with self.publication.repository.hold_ref(
                scope, branch, verified.pins.observed_head
            ):
                store: ProposalStore
                async with self.context.open() as store:
                    return await self._append(store, record, command, digest, verified)

    async def _append(
        self,
        store: ProposalStore,
        record: ProposalRecord,
        command: ProposalCommand,
        digest: str,
        verified: VerifiedProposalBase,
    ) -> ProposalView:
        await store.lock_commands()
        replay: ProposalView | None = await store.replay_acceptance(command.operation_id, digest)
        if replay is not None:
            return replay
        workspace_id: UUID = self.task.scope.workspace_id
        if record.view.discussion is not None:
            await store.chat(record.view.chat_id, lock=True)
        await store.architecture.publication.lock_task(workspace_id)
        current: ProposalRecord = await store.get(record.view.proposal_id, lock=True)
        require_review(current, command)
        require_transition(current.view.status, ProposalAction.ACCEPT)
        revision: DraftRevision | None = await store.architecture.current(
            self.actor.task_id, lock=True
        )
        status: TaskArchitectureStatus = await store.architecture.publication.architecture_status(
            workspace_id
        )
        base: VerifiedProposalBase = locked_base(
            current,
            revision,
            replace(status, observed_head=verified.pins.observed_head),
            self.task.binding,
            verified,
            self.codec,
        )
        if current.view.discussion is not None:
            await self.preflight.discussions.verify_locked(store, current)
        if isinstance(current.command, StartFirstDesign | StartDialogue):
            base = replace(
                base,
                mitigations=await self.preflight.verify_first_design(
                    store.architecture, base.model, current.command
                ),
            )
        return await self._save(store, current, command, digest, base)

    async def _save(
        self,
        store: ProposalStore,
        current: ProposalRecord,
        command: ProposalCommand,
        digest: str,
        base: VerifiedProposalBase,
    ) -> ProposalView:
        candidate: ArchitectureModel = validated_candidate(current, base, self.codec)
        validation: ValidationResult = await self._validate(
            store, candidate, self.task.scope.workspace_id
        )
        canonical: str = self.codec.encode(candidate)
        saved: DraftRevision = await store.architecture.append(
            self.actor.task_id,
            command.expected_version,
            canonical,
            canonical,
            validation=validation,
            base_head=base.pins.effective_base_head,
        )
        view: ProposalView = current.state.accept(
            ProposalAcceptanceReceipt(
                version=saved.version, digest=current.view.candidate_digest or ""
            ),
            ProposalDecisionAudit(
                reason=command.reason,
                decision_actor_id=self.actor.id,
                decision_actor_name=self.actor.name,
                decided_at=datetime.now(UTC),
            ),
        ).to_view()
        await store.decision(view, command.operation_id, digest, ProposalAction.ACCEPT)
        return view

    async def _validate(
        self, store: ProposalStore, candidate: ArchitectureModel, workspace_id: UUID
    ) -> ValidationResult:
        issues: tuple[
            ValidationIssue, ...
        ] = await store.architecture.validate_registered_revisions(workspace_id, candidate)
        if issues:
            raise ArchitectureFailure("proposal_revision_conflict", "Редакции основания изменились")
        result: ValidationResult = await validate_draft_for_save(
            store.architecture, candidate, workspace_id
        )
        if not result.valid:
            raise ArchitectureFailure("proposal_candidate_invalid", "Кандидат не прошёл проверку")
        return result

    async def _stale(
        self,
        record: ProposalRecord,
        command: ProposalCommand,
        digest: str,
        error: ArchitectureFailure,
    ) -> ProposalView:
        stale_base: ProposalStaleBase | None = await read_stale_base(
            record, self.preflight, error.code, self.task, self.codec, self.publication.repository
        )
        store: ProposalStore
        async with self.context.open() as store:
            await store.lock_commands()
            replay: ProposalView | None = await store.replay_acceptance(
                command.operation_id, digest
            )
            if replay is not None:
                return replay
            current: ProposalRecord = await store.get(record.view.proposal_id, lock=True)
            require_review(current, command)
            require_transition(current.view.status, ProposalAction.ACCEPT)
            view: ProposalView = current.view.mark_stale(
                stale_base, (*current.view.diagnostics, error.code)
            )
            await store.decision(view, command.operation_id, digest, ProposalAction.ACCEPT)
        return view

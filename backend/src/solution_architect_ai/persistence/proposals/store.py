from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import ScalarResult, Select, cast, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    deadline_termination,
    proposal_actions,
    proposal_receipt,
    require_transition,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.models.inbound.discussion_basis import (
    DiscussionBasis,
    DiscussionSelection,
)
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesignBasis,
    StartDialogue,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalIndexItem,
    ProposalProgress,
    ProposalReceipt,
    ProposalRequirement,
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import (
    ProposalRecord,
    ProposalTermination,
)
from solution_architect_ai.application.protocols.outbound.proposal_protocols import (
    ProposalArchitectureStore,
)
from solution_architect_ai.domain.proposals import ProposalTransition
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.models import MessageRow, WorkspaceRepositoryRow
from solution_architect_ai.persistence.proposals.discussion_basis import DiscussionBasisReader
from solution_architect_ai.persistence.proposals.mapping import (
    proposal_record,
    terminate_attempt,
    write_view,
)
from solution_architect_ai.persistence.proposals.models import ProposalCommandRow, ProposalRow
from solution_architect_ai.persistence.queries import Queries
from solution_architect_ai.persistence.stored_data import read_stored_json


def _same_review_base(parent: ProposalRecord, record: ProposalRecord) -> bool:
    before: ProposalView = parent.view
    after: ProposalView = record.view
    command: StartProposal | StartFirstDesign | StartDialogue = record.command
    if not isinstance(command, StartFirstDesign) or not command.change:
        return before.requirement == after.requirement
    # A generated alternative has its own object namespace and comparison data.
    # Recheck all stable pins and the selected review under the parent row lock.
    old: ProposalRequirement | FirstDesignBasis = before.requirement
    new: ProposalRequirement | FirstDesignBasis = after.requirement
    if not isinstance(old, FirstDesignBasis) or not isinstance(new, FirstDesignBasis):
        return False
    return (
        before.status == ProposalStatus.READY
        and before.proposal_id == command.change.parent_id
        and before.review_digest == command.change.review_digest
        and parent.pins_json == record.pins_json
        and new.previous is not None
        and new.previous.source == "proposal"
        and new.previous.instruction == command.change.instruction
        and (old.run_id, old.cycle, old.resume_version, old.digest)
        == (new.run_id, new.cycle, new.resume_version, new.digest)
    )


def compatible(parent: ProposalRecord, record: ProposalRecord) -> bool:
    if (
        parent.view.chat_id != record.view.chat_id
        or parent.view.design_scope != record.view.design_scope
    ):
        return False
    if (
        isinstance(record.command, StartDialogue)
        and record.command.adjustment
        and (
            parent.view.status != ProposalStatus.READY
            or parent.view.review_digest != record.command.adjustment.review_digest
        )
    ):
        return False
    if parent.view.design_scope == "architecture_dialogue":
        return (
            parent.view.base_digest == record.view.base_digest
            and parent.view.view_id == record.view.view_id
            and parent.view.data_subject_id == record.view.data_subject_id
            and parent.view.interaction_subject_id == record.view.interaction_subject_id
        )
    if parent.view.design_scope == "initial_architecture":
        return _same_review_base(parent, record)
    return parent.scoped_command.requirement_id == record.scoped_command.requirement_id


class SqlAlchemyProposalStore:
    def __init__(self, session: AsyncSession, *, actor: ActorContext, workspace_id: UUID) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor
        self.workspace_id: UUID = workspace_id
        self.discussion_documents: SqlAlchemyDocumentStore = SqlAlchemyDocumentStore(
            session, task_id=actor.task_id
        )
        self.architecture: ProposalArchitectureStore = SqlAlchemyArchitectureStore(
            session, actor=actor
        )

    async def discussion_basis(
        self, chat_id: UUID, selection: DiscussionSelection, *, lock: bool = False
    ) -> DiscussionBasis:
        await self.chat(chat_id, lock=lock)
        return await DiscussionBasisReader(self.session, self.actor).read(
            chat_id, selection, lock=lock
        )

    async def lock_commands(self) -> None:
        ensure_can_write(self.actor)
        await self.session.scalar(
            select(WorkspaceRepositoryRow)
            .where(WorkspaceRepositoryRow.workspace_id == self.workspace_id)
            .with_for_update()
        )

    async def chat(self, chat_id: UUID, *, lock: bool = False) -> None:
        if lock:
            ensure_can_write(self.actor)
        await Queries(self.session, task_id=self.actor.task_id).chat_row(chat_id, lock=lock)

    async def get(self, proposal_id: UUID, *, lock: bool = False) -> ProposalRecord:
        query = (
            select(ProposalRow)
            .where(
                ProposalRow.id == proposal_id,
                ProposalRow.task_id == self.actor.task_id,
                ProposalRow.workspace_id == self.workspace_id,
            )
            .execution_options(populate_existing=True)
        )
        row: ProposalRow | None = await self.session.scalar(
            query.with_for_update() if lock else query
        )
        if row is None:
            raise Missing("proposal")
        await self.chat(row.chat_id)
        return proposal_record(row)

    async def progress(self, proposal_id: UUID) -> ProposalProgress:
        result = await self.session.execute(
            select(
                ProposalRow.chat_id,
                ProposalRow.state,
                cast(ProposalRow.command_json, JSONB)["expected_version"].as_integer(),
            ).where(
                ProposalRow.id == proposal_id,
                ProposalRow.task_id == self.actor.task_id,
                ProposalRow.workspace_id == self.workspace_id,
            )
        )
        row = result.one_or_none()
        if row is None:
            raise Missing("proposal")
        await self.chat(row.chat_id)
        status: ProposalStatus = ProposalStatus(row.state)
        return ProposalProgress(
            proposal_id=proposal_id,
            chat_id=row.chat_id,
            status=status,
            base_version=row[2],
            actions=tuple(
                action
                for action in proposal_actions(status, write=self.actor.can_write)
                if action == ProposalAction.CANCEL
            ),
        )

    async def replay(self, operation_id: UUID, digest: str) -> ProposalReceipt | None:
        row: ProposalCommandRow | None = await self.session.get(
            ProposalCommandRow, (self.workspace_id, operation_id)
        )
        if row is None:
            return None
        progress: ProposalProgress = await self.progress(row.proposal_id)
        if row.payload_digest != digest:
            raise ProposalFailure(
                ProposalErrorCode.OPERATION_CONFLICT, "Параметры ключа команды изменились"
            )
        if row.action == "start":
            return ProposalReceipt(
                proposal_id=progress.proposal_id,
                chat_id=progress.chat_id,
                parent_proposal_id=ProposalReceipt.model_validate_json(
                    row.receipt_json, extra="ignore"
                ).parent_proposal_id,
                status=progress.status,
            )
        return ProposalReceipt.model_validate_json(row.receipt_json, extra="ignore")

    async def replay_acceptance(self, operation_id: UUID, digest: str) -> ProposalView | None:
        return await self._replay_view(operation_id, digest, ProposalAction.ACCEPT)

    async def replay_applicability(self, operation_id: UUID, digest: str) -> ProposalView | None:
        return await self._replay_view(operation_id, digest, "applicability")

    async def _replay_view(
        self, operation_id: UUID, digest: str, action: str
    ) -> ProposalView | None:
        receipt: ProposalReceipt | None = await self.replay(operation_id, digest)
        if receipt is None:
            return None
        row: ProposalCommandRow | None = await self.session.get(
            ProposalCommandRow, (self.workspace_id, operation_id)
        )
        if row is None or row.action != action:
            raise ProposalFailure(
                ProposalErrorCode.OPERATION_CONFLICT, "Команда принятия изменилась"
            )
        return ProposalView.model_validate_json(row.receipt_json)

    async def save_applicability(
        self, record: ProposalRecord, operation_id: UUID, digest: str
    ) -> None:
        ensure_can_write(self.actor)
        row: ProposalRow = await self._lock_attempt(record.view.proposal_id)
        write_view(row, record.view, transition=ProposalTransition.APPLICABILITY)
        row.applicability_json = record.applicability_json
        row.candidate_json = record.candidate_json
        await self.session.flush()
        await self._receipt(record.view, operation_id, digest, "applicability")

    async def claim(self, record: ProposalRecord, digest: str) -> tuple[ProposalReceipt, bool]:
        ensure_can_write(self.actor)
        await self.lock_commands()
        await self.chat(record.view.chat_id, lock=True)
        replay: ProposalReceipt | None = await self.replay(record.command.operation_id, digest)
        if replay is not None:
            return replay, False
        await Queries(self.session, task_id=self.actor.task_id).chat_row(
            record.view.chat_id, require_open=True
        )
        if record.command.parent_proposal_id is not None:
            await self._link_parent(record.command.parent_proposal_id, record)
        last: int | None = await self.session.scalar(
            select(func.max(MessageRow.position)).where(MessageRow.chat_id == record.view.chat_id)
        )
        self.session.add(
            MessageRow(
                id=record.view.message_id,
                chat_id=record.view.chat_id,
                role="assistant",
                content="Предложение изменения архитектуры",
                position=(last or 0) + 1,
                incomplete=False,
            )
        )
        await self.session.flush()
        self.session.add(
            ProposalRow(
                id=record.view.proposal_id,
                workspace_id=self.workspace_id,
                task_id=record.view.task_id,
                chat_id=record.view.chat_id,
                parent_id=record.command.parent_proposal_id,
                command_json=record.command.model_dump_json(),
                base_json=record.base_json,
                pins_json=record.pins_json,
                context_json=record.context_json,
                profile_json=record.profile_json,
                deadline=record.deadline,
                view_json=record.view.model_dump_json(),
                state=record.view.status,
                candidate_json=None,
                response_json=None,
            )
        )
        await self.session.flush()
        return await self._start_receipt(record, digest), True

    async def _link_parent(self, parent_id: UUID, record: ProposalRecord) -> None:
        parent: ProposalRecord = await self.get(parent_id, lock=True)
        if not compatible(parent, record):
            raise Missing("parent_proposal")
        # A failed AI alternative must not consume the last reviewable design.
        # Acceptance still compares the exact draft version before any write.
        if isinstance(record.command, StartFirstDesign) and record.command.change:
            return
        # A follow-up can cite a rejected decision without replacing its audit.
        if parent.view.status == ProposalStatus.REJECTED and (
            record.view.design_scope == "architecture_dialogue"
            or record.view.discussion is not None
        ):
            return
        state: ProposalStatus = require_transition(parent.view.status, ProposalAction.REVISE)
        await self._update_view(parent.view.with_status(state))

    async def _start_receipt(self, record: ProposalRecord, digest: str) -> ProposalReceipt:
        # Legacy starts report live progress. Initial designs freeze the exact
        # acknowledgement, even when a later decision supersedes the review.
        receipt: ProposalReceipt = proposal_receipt(record.view)
        action: str = "start"
        if record.view.design_scope in {"initial_architecture", "architecture_dialogue"}:
            action = "first_design"
            if (
                isinstance(record.command, StartFirstDesign)
                and record.command.selection is not None
            ) or (
                isinstance(record.command, StartDialogue)
                and (
                    record.command.adjustment is not None
                    or record.command.connection_edit is not None
                )
            ):
                # Manual selection or adjustment and validated candidate commit in this transaction.
                receipt = receipt.model_copy(update={"status": ProposalStatus.READY})
        await self._receipt(receipt, record.command.operation_id, digest, action)
        return receipt

    async def _update_view(self, view: ProposalView) -> ProposalRow:
        row: ProposalRow = await self._lock_attempt(view.proposal_id)
        write_view(row, view)
        await self.session.flush()
        return row

    async def finish(self, record: ProposalRecord) -> bool:
        row: ProposalRow = await self._lock_attempt(record.view.proposal_id)
        if row.state != ProposalStatus.RUNNING:
            return False
        termination: ProposalTermination | None = deadline_termination(
            row.deadline, datetime.now(UTC)
        )
        if termination is not None:
            terminate_attempt(row, termination)
            return False
        write_view(row, record.view, transition=ProposalTransition.GENERATION)
        row.candidate_json = record.candidate_json
        row.response_json = record.response_json
        await self.session.flush()
        return True

    async def fail(self, proposal_id: UUID, status: ProposalStatus, diagnostic: str) -> None:
        row: ProposalRow = await self._lock_attempt(proposal_id)
        if row.state == ProposalStatus.RUNNING:
            terminate_attempt(row, ProposalTermination(ProposalStatus.RUNNING, status, diagnostic))

    async def _lock_attempt(self, proposal_id: UUID) -> ProposalRow:
        row: ProposalRow | None = await self.session.scalar(
            select(ProposalRow)
            .where(
                ProposalRow.id == proposal_id,
                ProposalRow.task_id == self.actor.task_id,
                ProposalRow.workspace_id == self.workspace_id,
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        if row is None:
            raise Missing("proposal")
        await self.chat(row.chat_id)
        return row

    async def _receipt(
        self, view: ProposalView | ProposalReceipt, operation_id: UUID, digest: str, action: str
    ) -> None:
        self.session.add(
            ProposalCommandRow(
                workspace_id=self.workspace_id,
                operation_id=operation_id,
                proposal_id=view.proposal_id,
                action=action,
                payload_digest=digest,
                receipt_json=(
                    view
                    if isinstance(view, ProposalReceipt)
                    or action in {ProposalAction.ACCEPT, "applicability"}
                    else proposal_receipt(view)
                ).model_dump_json(),
            )
        )
        await self.session.flush()

    async def decision(
        self, view: ProposalView, operation_id: UUID, digest: str, action: ProposalAction
    ) -> None:
        ensure_can_write(self.actor)
        await self._update_view(view)
        await self._receipt(view, operation_id, digest, action)

    async def index(self) -> tuple[ProposalIndexItem, ...]:
        rows: tuple[ProposalRow, ...] = tuple(
            await self.session.scalars(
                select(ProposalRow)
                .join(MessageRow, MessageRow.id == ProposalRow.id)
                .where(
                    ProposalRow.task_id == self.actor.task_id,
                    ProposalRow.workspace_id == self.workspace_id,
                )
                .order_by(
                    cast(ProposalRow.view_json, JSONB)["created_at"].as_string().desc(),
                    ProposalRow.id.desc(),
                )
            )
        )
        return tuple(
            ProposalIndexItem.model_validate(
                read_stored_json(
                    ProposalView,
                    row.view_json,
                    failure=ProposalFailure(
                        ProposalErrorCode.SNAPSHOT_CORRUPT, "Список предложений недоступен"
                    ),
                ).model_dump(),
                extra="ignore",
            )
            for row in rows
        )

    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        await self.chat(chat_id)
        return tuple(
            await self.session.scalars(
                select(ProposalRow.id).where(
                    ProposalRow.task_id == self.actor.task_id,
                    ProposalRow.chat_id == chat_id,
                    ProposalRow.workspace_id == self.workspace_id,
                )
            )
        )

    async def recover(
        self, termination: ProposalTermination, *, expired_before: datetime | None = None
    ) -> None:
        query: Select[ProposalRow] = select(ProposalRow).where(
            ProposalRow.workspace_id == self.workspace_id,
            ProposalRow.state == termination.expected_status,
        )
        if expired_before is not None:
            query = query.where(ProposalRow.deadline <= expired_before)
        rows: ScalarResult[ProposalRow] = await self.session.scalars(
            query.with_for_update(skip_locked=expired_before is not None).execution_options(
                populate_existing=True
            )
        )
        row: ProposalRow
        for row in rows:
            terminate_attempt(row, termination)

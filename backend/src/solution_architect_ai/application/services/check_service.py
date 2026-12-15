from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.internal.architecture.check_inputs import (
    VALIDATOR,
    CheckInputs,
    open_risks,
    resolve_inputs,
)
from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.check_models import (
    CheckCommand,
    CheckJournal,
    CheckRecord,
    DeadlineRule,
    ReadConfirmation,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    CheckStore,
)
from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.architecture.deadline import deadline_outcome
from solution_architect_ai.domain.architecture.model import AccessMode, ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.requirements import EvidenceStatus


def draft_source(revision: DraftRevision) -> DraftDiagramSource:
    return DraftDiagramSource(
        version=revision.version,
        digest=sha256((revision.canonical_json or revision.raw_json).encode()).hexdigest(),
    )


def record_check(
    command: CheckCommand, inputs: CheckInputs, actor: ActorContext, *, verified: bool
) -> CheckRecord:
    rule: DeadlineRule | ReadConfirmation = command.declaration
    actual: str | None = attribute_text(inputs.flow.attributes, "readiness")
    outcome: CheckOutcome | None = None
    if isinstance(rule, DeadlineRule):
        access: str | None = rule.applies_to
        outcome = deadline_outcome(
            actual,
            rule.limit,
            rule.zone,
            inputs.flow.semantics.access_mode,
            AccessMode(access) if access else None,
            verified=verified,
        )
    elif not verified:
        raise ArchitectureFailure("source_pin_unverifiable", "Evidence unavailable")
    return CheckRecord(
        command=command,
        actor_id=actor.id,
        author=actor.name,
        created_at=datetime.now(UTC),
        validator=VALIDATOR if isinstance(rule, DeadlineRule) else "human-reading/1",
        dependency_digest=inputs.digest(),
        requirement=inputs.requirement.original_text,
        source=inputs.pin,
        flow=inputs.label(),
        access=inputs.flow.semantics.access_mode,
        actual=actual,
        outcome=outcome,
        verified=verified,
    )


def current_inputs(
    model: ArchitectureModel, draft: DraftDiagramSource, entry: CheckRecord
) -> CheckInputs | None:
    command: CheckCommand = entry.command
    if isinstance(command.declaration, DeadlineRule) and (
        command.draft != draft or entry.validator != VALIDATOR
    ):
        return None
    try:
        inputs: CheckInputs = resolve_inputs(model, command.declaration)
    except ArchitectureFailure:
        return None
    return inputs if inputs.digest() == entry.dependency_digest else None


class CheckService:
    def __init__(
        self,
        task: ArchitectureTaskContext[CheckStore],
        codec: ArchitectureCodec,
        sources: SourcePinService,
    ) -> None:
        self._task: ArchitectureTaskContext[CheckStore] = task
        self._codec: ArchitectureCodec = codec
        self._sources: SourcePinService = sources

    async def _verified(self, pin: SourcePin) -> bool:
        if pin.evidence_status != EvidenceStatus.VERIFIED:
            return False
        try:
            return (await self._sources.verify_source_pin(self._task.scope, pin)).verified
        except (DocumentFailure, Missing, ArchitectureFailure):
            return False

    async def _current(
        self, model: ArchitectureModel, draft: DraftDiagramSource, history: tuple[CheckRecord, ...]
    ) -> tuple[UUID, ...]:
        ids: list[UUID] = []
        verified: dict[UUID, bool] = {}
        for entry in history:
            inputs: CheckInputs | None = current_inputs(model, draft, entry)
            if inputs is None:
                continue
            if inputs.pin.id not in verified:
                verified[inputs.pin.id] = await self._verified(inputs.pin)
            if verified[inputs.pin.id] or not entry.verified:
                ids.append(entry.command.operation_id)
        return tuple(ids)

    async def journal(self) -> CheckJournal:
        store: CheckStore
        async with self._task.store_context.open() as store:
            revision: DraftRevision | None = await store.current(self._task.actor.task_id)
            history: tuple[CheckRecord, ...] = await store.checks.check_history()
        if revision is None:
            return CheckJournal(
                version=None, draft=None, issues=(), history=(), current_ids=(), risks=()
            )
        decoded: DecodedModel = self._codec.decode(revision.canonical_json or revision.raw_json)
        if decoded.model is None or not decoded.validation.valid or not revision.validation.valid:
            return CheckJournal(
                version=revision.version,
                draft=None,
                issues=revision.validation.issues or decoded.validation.issues,
                history=history,
                current_ids=(),
                risks=(),
            )
        draft: DraftDiagramSource = draft_source(revision)
        return await self._journal(decoded.model, draft, history)

    async def journal_for_export(
        self, model: ArchitectureModel, draft: DraftDiagramSource
    ) -> CheckJournal:
        """Freeze reports up to the selected version. Never consult a later draft."""
        task_id: UUID = self._task.actor.task_id
        store: CheckStore
        async with self._task.store_context.open() as store:
            if model.analysis:
                original: DraftRevision = await store.analysis_revision(
                    task_id, model.analysis.run_id, model.analysis.cycle
                )
                imported: ArchitectureModel | None = self._codec.decode(
                    original.canonical_json or original.raw_json
                ).model
                if (
                    not imported
                    or original.version > draft.version
                    or imported.analysis != model.analysis
                    or imported.requirements != model.requirements
                ):
                    raise ArchitectureFailure(
                        "analysis_version_conflict",
                        "Расхождение версий анализа",
                    )
            history: tuple[CheckRecord, ...] = tuple(
                entry
                for entry in await store.checks.check_history()
                if entry.command.draft.version <= draft.version
            )
        pins: tuple[SourcePin, ...] = tuple(
            pin for pin in model.sources if isinstance(pin, SourcePin)
        )
        if len(pins) != len(model.sources):
            raise ArchitectureFailure("source_pin_unverifiable", "Нет привязки к версии документа")
        await self._sources.read_pinned_parses(
            self._task.scope,
            (*pins, *(entry.source for entry in history if entry.verified)),
            task_id=task_id,
        )
        return await self._journal(model, draft, history)

    async def _journal(
        self, model: ArchitectureModel, draft: DraftDiagramSource, history: tuple[CheckRecord, ...]
    ) -> CheckJournal:
        return CheckJournal(
            version=draft.version,
            draft=draft,
            issues=(),
            history=history,
            current_ids=await self._current(model, draft, history),
            risks=open_risks(model),
        )

    async def run(self, command: CheckCommand) -> CheckRecord:
        actor: ActorContext = self._task.actor
        ensure_can_write(actor)
        if actor.task_id != command.task_id:
            raise Missing("task")
        store: CheckStore
        async with self._task.store_context.open() as store:
            current: DraftRevision | None = await store.current(actor.task_id, lock=True)
            record: CheckRecord | None = await store.checks.find_check(command.operation_id)
            if record is not None:
                if command != record.command or actor.id != record.actor_id:
                    raise ArchitectureFailure("operation_conflict", "Command changed")
                return record
            if (
                current is None
                or draft_source(current) != command.draft
                or not current.validation.valid
            ):
                raise ArchitectureFailure(
                    "draft_version_conflict", "Reopen the current valid draft"
                )
            inputs: CheckInputs = await self._inputs(store, current, command)
            receipt: CheckRecord = record_check(
                command, inputs, actor, verified=await self._verified(inputs.pin)
            )
            await store.checks.save_check(receipt)
            return receipt

    async def _inputs(
        self, store: CheckStore, current: DraftRevision, command: CheckCommand
    ) -> CheckInputs:
        decoded: DecodedModel = self._codec.decode(current.canonical_json or current.raw_json)
        model: ArchitectureModel | None = decoded.model
        if model is None or not decoded.validation.valid or model.analysis is None:
            raise ArchitectureFailure("analysis_missing", "Use an imported analysis")
        inputs: CheckInputs = resolve_inputs(model, command.declaration)
        original: DraftRevision = await store.analysis_revision(
            command.task_id, model.analysis.run_id, model.analysis.cycle
        )
        imported: ArchitectureModel | None = self._codec.decode(
            original.canonical_json or original.raw_json
        ).model
        if (
            imported is None
            or imported.analysis != model.analysis
            or inputs.requirement not in imported.requirements
        ):
            raise ArchitectureFailure("analysis_version_conflict", "Use the imported requirement")
        return inputs

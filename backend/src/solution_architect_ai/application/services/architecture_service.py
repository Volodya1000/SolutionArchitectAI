from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.models.architecture_dto import (
    DraftCommand,
    DraftView,
    EditDraft,
    ImportDraft,
    ValidationView,
    ViewProjection,
)
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.protocols.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureStore,
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.protocols.store_context_protocols import StoreContext
from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.operations import (
    ArchitectureCommandError,
    apply_command,
    find_record,
    project_view,
)
from solution_architect_ai.domain.architecture.validation import validate_model


class ArchitectureService:
    def __init__(
        self,
        store_context: StoreContext[ArchitectureStore],
        codec: ArchitectureCodec,
        actor: ActorContext,
    ) -> None:
        self.store_context: StoreContext[ArchitectureStore] = store_context
        self.codec: ArchitectureCodec = codec
        self.actor: ActorContext = actor

    def authorize(self, task_id: UUID, *, write: bool = False) -> None:
        if task_id != self.actor.task_id:
            raise Missing("task")
        if write and not self.actor.can_write:
            raise PermissionDenied("architecture_write_denied")

    def view(self, revision: DraftRevision) -> DraftView:
        decoded: DecodedModel = self.codec.decode(revision.raw_json)
        return DraftView(
            task_id=revision.task_id,
            version=revision.version,
            last_valid_version=revision.last_valid_version,
            raw_json=revision.raw_json,
            canonical_json=revision.canonical_json,
            model=decoded.model,
            validation=ValidationView(
                valid=revision.validation.valid, issues=revision.validation.issues
            ),
            author_id=revision.author_id,
            author_name=revision.author_name,
            created_at=revision.created_at,
        )

    async def get(
        self, task_id: UUID, version: int | None = None, *, last_valid: bool = False
    ) -> DraftView:
        self.authorize(task_id)
        store: ArchitectureStore
        async with self.store_context.open() as store:
            current: DraftRevision | None = await store.current(task_id)
            if current is None:
                raise Missing("architecture_draft")
            if last_valid:
                version = current.last_valid_version
                if version is None:
                    raise Missing("last_valid_draft")
            revision: DraftRevision = (
                await store.revision(task_id, version) if version is not None else current
            )
            return self.view(revision)

    async def import_draft(self, task_id: UUID, command: ImportDraft) -> DraftView:
        self.authorize(task_id, write=True)
        decoded: DecodedModel = self.codec.decode(command.model_json)
        canonical: str | None = (
            self.codec.encode(decoded.model) if decoded.model is not None else None
        )
        store: ArchitectureStore
        async with self.store_context.open() as store:
            revision: DraftRevision = await store.append(
                task_id,
                command.expected_version,
                command.model_json,
                canonical,
                validation=decoded.validation,
            )
            return self.view(revision)

    async def edit(self, task_id: UUID, command: EditDraft) -> DraftView:
        self.authorize(task_id, write=True)
        store: ArchitectureStore
        async with self.store_context.open() as store:
            current: DraftRevision | None = await store.current(task_id, lock=True)
            if current is None:
                raise Missing("architecture_draft")
            if current.version != command.expected_version:
                raise ArchitectureFailure(
                    "draft_version_conflict", "Reopen the current draft before saving"
                )
            decoded: DecodedModel = self.codec.decode(current.raw_json)
            if decoded.model is None:
                raise ArchitectureFailure(
                    "draft_not_restorable", "Import corrected JSON before applying domain commands"
                )
            model: ArchitectureModel = decoded.model
            edit: DraftCommand
            try:
                for edit in command.commands:
                    model = apply_command(model, edit.to_domain())
            except ArchitectureCommandError as error:
                raise ArchitectureFailure("invalid_domain_command", str(error)) from None
            canonical: str = self.codec.encode(model)
            result: ValidationResult = validate_model(model)
            revision: DraftRevision = await store.append(
                task_id,
                command.expected_version,
                canonical,
                canonical,
                validation=result,
            )
            return self.view(revision)

    async def projection(
        self, task_id: UUID, view_id: UUID, version: int | None = None
    ) -> ViewProjection:
        draft: DraftView = await self.get(task_id, version)
        if draft.model is None:
            raise ArchitectureFailure("draft_not_restorable", "This draft has no restorable model")
        try:
            return ViewProjection(
                version=draft.version,
                view=find_record(draft.model.views, view_id),
                nodes=project_view(draft.model, view_id),
            )
        except ArchitectureCommandError:
            raise Missing("view") from None

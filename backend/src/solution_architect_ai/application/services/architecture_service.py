from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftCommand,
    DraftView,
    EditDraft,
    ImportDraft,
    ValidationView,
    ViewProjection,
)
from solution_architect_ai.application.models.inbound.clarification_models import ActorContext
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.operations import (
    ArchitectureCommandError,
    apply_command,
    find_record,
    project_view,
)
from solution_architect_ai.domain.architecture.validation import validate_model


def ensure_can_write(actor: ActorContext) -> None:
    if not actor.can_write:
        raise PermissionDenied("architecture_write_denied")


def draft_view(revision: DraftRevision, codec: ArchitectureCodec) -> DraftView:
    decoded: DecodedModel = codec.decode(revision.canonical_json or revision.raw_json)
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
        base_head=revision.base_head,
    )


class ArchitectureService:
    def __init__(
        self,
        store_context: StoreContext[ArchitectureStore],
        codec: ArchitectureCodec,
        actor: ActorContext,
        workspace_id: UUID,
    ) -> None:
        self.store_context: StoreContext[ArchitectureStore] = store_context
        self.codec: ArchitectureCodec = codec
        self.actor: ActorContext = actor
        self.workspace_id: UUID = workspace_id

    def view(self, revision: DraftRevision) -> DraftView:
        return draft_view(revision, self.codec)

    async def get(self, version: int | None = None, *, last_valid: bool = False) -> DraftView:
        task_id: UUID = self.actor.task_id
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

    async def import_draft(self, command: ImportDraft) -> DraftView:
        task_id: UUID = self.actor.task_id
        ensure_can_write(self.actor)
        decoded: DecodedModel = self.codec.decode(command.model_json)
        store: ArchitectureStore
        async with self.store_context.open() as store:
            current: DraftRevision | None = await store.current(task_id, lock=True)
            canonical: str | None = None
            validation: ValidationResult = decoded.validation
            if decoded.model is not None:
                previous: ArchitectureModel | None = (
                    self.codec.decode(current.canonical_json or current.raw_json).model
                    if current is not None
                    else None
                )
                candidate: ArchitectureModel = invalidate_changes(
                    previous or ArchitectureModel(decoded.model.workspace_id, decoded.model.name),
                    decoded.model,
                )
                canonical = self.codec.encode(candidate)
                validation = await self.validate_for_save(store, candidate)
            revision: DraftRevision = await store.append(
                task_id,
                command.expected_version,
                command.model_json,
                canonical,
                validation=validation,
            )
            return self.view(revision)

    def validate(self, model: ArchitectureModel) -> ValidationResult:
        result: ValidationResult = validate_model(model)
        if model.workspace_id == self.workspace_id:
            return result
        return ValidationResult(
            (
                *result.issues,
                ValidationIssue(
                    "workspace_mismatch",
                    None,
                    "workspace_id",
                    "Model Workspace differs from the server task scope",
                ),
            )
        )

    async def validate_for_save(
        self, store: ArchitectureStore, model: ArchitectureModel
    ) -> ValidationResult:
        result: ValidationResult = self.validate(model)
        if model.workspace_id != self.workspace_id:
            return result
        issues: tuple[ValidationIssue, ...] = (
            await store.register_model_revisions(self.workspace_id, model)
            if result.valid
            else await store.validate_registered_revisions(self.workspace_id, model)
        )
        return ValidationResult((*result.issues, *issues))

    async def edit(self, command: EditDraft) -> DraftView:
        task_id: UUID = self.actor.task_id
        ensure_can_write(self.actor)
        store: ArchitectureStore
        async with self.store_context.open() as store:
            current: DraftRevision | None = await store.current(task_id, lock=True)
            if current is None:
                raise Missing("architecture_draft")
            if current.version != command.expected_version:
                raise ArchitectureFailure(
                    "draft_version_conflict", "Reopen the current draft before saving"
                )
            decoded: DecodedModel = self.codec.decode(current.canonical_json or current.raw_json)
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
            result: ValidationResult = await self.validate_for_save(store, model)
            revision: DraftRevision = await store.append(
                task_id,
                command.expected_version,
                canonical,
                canonical,
                validation=result,
            )
            return self.view(revision)

    async def projection(self, view_id: UUID, version: int | None = None) -> ViewProjection:
        draft: DraftView = await self.get(version)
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

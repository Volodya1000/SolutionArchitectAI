from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.workspace.architecture_reads import (
    read_draft,
)
from solution_architect_ai.application.internal.architecture.workspace.catalog_import import (
    catalog_candidate,
    catalog_payload_digest,
)
from solution_architect_ai.application.internal.architecture.workspace.draft_mapping import (
    draft_view,
)
from solution_architect_ai.application.internal.architecture.workspace.draft_validation import (
    validate_draft_for_save,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftCommand,
    DraftView,
    EditDraft,
    ImportDraft,
    ViewProjection,
)
from solution_architect_ai.application.models.inbound.catalog_models import ImportCatalog
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureCatalogStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.operations import (
    ArchitectureCommandError,
    apply_command,
    find_record,
    project_view,
)


class ArchitectureService:
    def __init__(
        self,
        store_context: StoreContext[ArchitectureCatalogStore],
        codec: ArchitectureCodec,
        actor: ActorContext,
        workspace_id: UUID,
    ) -> None:
        self.store_context: StoreContext[ArchitectureCatalogStore] = store_context
        self.codec: ArchitectureCodec = codec
        self.actor: ActorContext = actor
        self.workspace_id: UUID = workspace_id

    async def get(self, version: int | None = None, *, last_valid: bool = False) -> DraftView:
        return await read_draft(
            self.store_context, self.codec, self.actor.task_id, version, last_valid=last_valid
        )

    async def import_draft(self, command: ImportDraft) -> DraftView:
        task_id: UUID = self.actor.task_id
        ensure_can_write(self.actor)
        decoded: DecodedModel = self.codec.decode(command.model_json)
        store: ArchitectureCatalogStore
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
                validation = await validate_draft_for_save(store, candidate, self.workspace_id)
            revision: DraftRevision = await store.append(
                task_id,
                command.expected_version,
                command.model_json,
                canonical,
                validation=validation,
            )
            return draft_view(revision, self.codec)

    async def import_catalog(self, command: ImportCatalog) -> DraftView:
        ensure_can_write(self.actor)
        payload_digest: str = catalog_payload_digest(self.actor.id, command)
        store: ArchitectureCatalogStore
        async with self.store_context.open() as store:
            # Serialize against draft writes before testing the receipt so concurrent
            # retries return the same immutable revision.
            current: DraftRevision | None = await store.current(self.actor.task_id, lock=True)
            replay: DraftRevision | None = await store.find_catalog_import(
                self.workspace_id, command.operation_id, payload_digest
            )
            if replay is not None:
                return draft_view(replay, self.codec)
            model: ArchitectureModel = self._catalog_base(current, command)
            candidate: ArchitectureModel = catalog_candidate(
                model, command, author=self.actor.name, task_id=self.actor.task_id
            )
            await self._require_catalog_analysis(store, model, command)
            validation: ValidationResult = await validate_draft_for_save(
                store, candidate, self.workspace_id
            )
            if not validation.valid:
                raise ArchitectureFailure(
                    "catalog_invalid", "Catalogue failed structural validation"
                )
            canonical: str = self.codec.encode(candidate)
            revision: DraftRevision = await store.append(
                self.actor.task_id,
                command.expected_version,
                canonical,
                canonical,
                validation=validation,
            )
            await store.save_catalog_import(
                self.workspace_id, command.operation_id, payload_digest, revision.version
            )
            return draft_view(revision, self.codec)

    def _catalog_base(
        self, current: DraftRevision | None, command: ImportCatalog
    ) -> ArchitectureModel:
        if current is None:
            raise Missing("architecture_draft")
        if (
            current.version != command.expected_version
            or current.canonical_json is None
            or sha256(current.canonical_json.encode()).hexdigest() != command.expected_digest
        ):
            raise ArchitectureFailure("draft_version_conflict", "Reopen the current draft")
        decoded: DecodedModel = self.codec.decode(current.canonical_json)
        if decoded.model is None or not current.validation.valid:
            raise ArchitectureFailure("catalog_invalid", "The accepted model must be valid")
        return decoded.model

    async def _require_catalog_analysis(
        self, store: ArchitectureCatalogStore, model: ArchitectureModel, command: ImportCatalog
    ) -> None:
        accepted: DraftRevision = await store.analysis_revision(
            self.actor.task_id, command.expected_analysis_id, command.expected_cycle
        )
        accepted_model: ArchitectureModel | None = self.codec.decode(
            accepted.canonical_json or accepted.raw_json
        ).model
        if accepted_model is None or accepted_model.analysis != model.analysis:
            raise ArchitectureFailure("analysis_version_conflict", "Use the imported analysis")

    async def edit(self, command: EditDraft) -> DraftView:
        task_id: UUID = self.actor.task_id
        ensure_can_write(self.actor)
        store: ArchitectureCatalogStore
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
            result: ValidationResult = await validate_draft_for_save(
                store, model, self.workspace_id
            )
            revision: DraftRevision = await store.append(
                task_id,
                command.expected_version,
                canonical,
                canonical,
                validation=result,
            )
            return draft_view(revision, self.codec)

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

import hashlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4, uuid5

from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.internal.documents.brd_addendum import (
    eligible_basis,
    prepare_text,
    select_basis,
)
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    BrdAddendumView,
    PrepareBrdAddendum,
    PreparedBrdAddendum,
    SaveBrdAddendum,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.outbound.document_models import StagedFile
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    DocumentVersionReader,
)
from solution_architect_ai.application.protocols.outbound.brd_addendum_protocols import (
    BrdAddendumStore,
)
from solution_architect_ai.application.protocols.outbound.document_protocols import FileStorage
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)


class BrdAddendumService:
    def __init__(
        self,
        addendum_store_context: StoreContext[BrdAddendumStore],
        documents: DocumentVersionReader,
        files_storage: FileStorage,
        actor: ActorContext,
    ) -> None:
        self.store_context: StoreContext[BrdAddendumStore] = addendum_store_context
        self.documents: DocumentVersionReader = documents
        self.files_storage: FileStorage = files_storage
        self.actor: ActorContext = actor

    async def candidates(self, version_id: UUID) -> list[AddendumBasis]:
        version: DocumentVersionView = await self.documents.get_version(version_id)
        store: BrdAddendumStore
        async with self.store_context.open() as store:
            return [item for item in await store.list_basis() if eligible_basis(item, version)]

    async def prepare(self, version_id: UUID, command: PrepareBrdAddendum) -> PreparedBrdAddendum:
        version: DocumentVersionView = await self.documents.get_version(version_id)
        store: BrdAddendumStore
        async with self.store_context.open() as store:
            basis: list[AddendumBasis] = select_basis(
                await store.list_basis(), command.decisions, version
            )
        return PreparedBrdAddendum(
            source=version, basis=basis, text=prepare_text(basis, version.original_name)
        )

    async def save(self, version_id: UUID, command: SaveBrdAddendum) -> BrdAddendumView:
        ensure_can_write(self.actor)
        version: DocumentVersionView = await self.documents.get_version(version_id)
        normalized: SaveBrdAddendum = SaveBrdAddendum(
            operation_id=command.operation_id,
            text=command.text,
            decisions=sorted(command.decisions, key=lambda pin: str(pin.decision_id)),
        )
        digest: str = hashlib.sha256(
            f"{version_id}/{normalized.model_dump_json()}".encode()
        ).hexdigest()
        store: BrdAddendumStore
        async with self.store_context.open() as store:
            await store.lock_task()
            existing: BrdAddendumView | None = await store.get_operation(
                command.operation_id, digest
            )
            if existing is not None:
                return await self._verified(existing)
            basis: list[AddendumBasis] = select_basis(
                await store.list_basis(lock=True), command.decisions, version
            )
            return await self._save_content(store, version, normalized, basis, digest)

    async def _save_content(
        self,
        store: BrdAddendumStore,
        version: DocumentVersionView,
        command: SaveBrdAddendum,
        basis: list[AddendumBasis],
        digest: str,
    ) -> BrdAddendumView:
        async def chunks() -> AsyncIterator[bytes]:
            yield command.text.encode("utf-8")

        staged: StagedFile = await self.files_storage.stage(chunks())
        try:
            content_id: UUID = uuid5(self.actor.task_id, f"brd-addendum/{staged.sha256}")
            storage_key: str = f"{self.actor.task_id}/{content_id}"
            await self.files_storage.publish(staged, storage_key)
            view: BrdAddendumView = BrdAddendumView(
                id=uuid4(),
                operation_id=command.operation_id,
                source_version_id=version.version_id,
                source_sha256=version.sha256,
                task_id=self.actor.task_id,
                author_id=self.actor.id,
                author=self.actor.name,
                created_at=datetime.now(UTC),
                text=command.text,
                sha256=staged.sha256,
                size=staged.size,
                storage_key=storage_key,
                basis=basis,
            )
            return await store.save(view, digest)
        finally:
            await self.files_storage.discard(staged)

    async def list_addendums(self, version_id: UUID) -> list[BrdAddendumView]:
        await self.documents.get_version(version_id)
        store: BrdAddendumStore
        async with self.store_context.open() as store:
            views: list[BrdAddendumView] = await store.list_addendums(version_id)
        return [await self._verified(view) for view in views]

    async def _verified(self, view: BrdAddendumView) -> BrdAddendumView:
        content: bytes = await self.files_storage.read(view.storage_key, view.size, view.sha256)
        if content != view.text.encode("utf-8"):
            raise DocumentFailure(DocumentErrorCode.CORRUPT_METADATA)
        return view

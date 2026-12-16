import hashlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid5

from solution_architect_ai.application.errors.brd_addendum_errors import BrdAddendumConflict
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
    eligible_refinement,
    prepare_text,
    refinement_text,
    select_basis,
    select_refinements,
)
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    AddendumRefinementBasis,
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

    async def candidates(self, version_id: UUID) -> list[AddendumBasis | AddendumRefinementBasis]:
        version: DocumentVersionView = await self.documents.get_version(version_id)
        store: BrdAddendumStore
        async with self.store_context.open() as store:
            return [item for item in await store.list_basis() if eligible_basis(item, version)] + [
                item
                for item in await store.list_refinements()
                if eligible_refinement(item, version)
            ]

    async def prepare(self, version_id: UUID, command: PrepareBrdAddendum) -> PreparedBrdAddendum:
        version: DocumentVersionView = await self.documents.get_version(version_id)
        store: BrdAddendumStore
        async with self.store_context.open() as store:
            basis: list[AddendumBasis] = select_basis(
                await store.list_basis(), command.decisions, version
            )
            refinements: list[AddendumRefinementBasis] = select_refinements(
                await store.list_refinements(), command.refinements, version
            )
        return PreparedBrdAddendum(
            source=version,
            basis=basis,
            refinements=refinements,
            text=prepare_text(basis, version.original_name) + "\n\n" + refinement_text(refinements),
        )

    async def save(self, version_id: UUID, command: SaveBrdAddendum) -> BrdAddendumView:
        ensure_can_write(self.actor)
        version: DocumentVersionView = await self.documents.get_version(version_id)
        normalized: SaveBrdAddendum = SaveBrdAddendum(
            operation_id=command.operation_id,
            text=command.text,
            decisions=sorted(command.decisions, key=lambda pin: str(pin.decision_id)),
            refinements=sorted(command.refinements, key=lambda pin: str(pin.refinement_id)),
        )
        digest: str = hashlib.sha256(
            f"{version_id}/{normalized.model_dump_json()}".encode()
        ).hexdigest()
        view: BrdAddendumView
        installed: bool
        view, installed = await self._reserve(version, normalized, digest)
        if not installed:
            await self._publish(view)
            await self._install(version, normalized, digest)
        return await self._verified(view)

    async def _reserve(
        self, version: DocumentVersionView, command: SaveBrdAddendum, digest: str
    ) -> tuple[BrdAddendumView, bool]:
        store: BrdAddendumStore
        async with self.store_context.open() as store:
            await store.lock_task()
            existing: BrdAddendumView | None = await store.get_operation(
                command.operation_id, digest
            )
            if existing is not None and existing.author_id != self.actor.id:
                raise BrdAddendumConflict("addendum_author_mismatch")
            if existing is not None and await store.installed(command.operation_id):
                return existing, True
            basis: list[AddendumBasis]
            refinements: list[AddendumRefinementBasis]
            basis, refinements = await self._select(store, version, command)
            if existing is not None:
                check_addendum_basis(existing, basis, refinements)
                return existing, False
            view: BrdAddendumView = self._snapshot(version, command, basis, refinements)
            await store.save(view, digest)
            return view, False

    async def _install(
        self, version: DocumentVersionView, command: SaveBrdAddendum, digest: str
    ) -> None:
        store: BrdAddendumStore
        async with self.store_context.open() as store:
            await store.lock_task()
            existing: BrdAddendumView | None = await store.get_operation(
                command.operation_id, digest
            )
            if existing is None:
                raise BrdAddendumConflict("addendum_operation_missing")
            if await store.installed(command.operation_id):
                return
            basis: list[AddendumBasis]
            refinements: list[AddendumRefinementBasis]
            basis, refinements = await self._select(store, version, command)
            check_addendum_basis(existing, basis, refinements)
            await self._verified(existing)
            await store.install(command.operation_id)

    async def _select(
        self, store: BrdAddendumStore, version: DocumentVersionView, command: SaveBrdAddendum
    ) -> tuple[list[AddendumBasis], list[AddendumRefinementBasis]]:
        if command.refinements and not await store.source_current(version.version_id):
            raise BrdAddendumConflict("addendum_source_changed")
        return (
            select_basis(await store.list_basis(lock=True), command.decisions, version),
            select_refinements(await store.list_refinements(), command.refinements, version),
        )

    def _snapshot(
        self,
        version: DocumentVersionView,
        command: SaveBrdAddendum,
        basis: list[AddendumBasis],
        refinements: list[AddendumRefinementBasis],
    ) -> BrdAddendumView:
        content_id: UUID = uuid5(
            self.actor.task_id, f"brd-addendum/operation/{command.operation_id}"
        )
        content: bytes = command.text.encode("utf-8")
        return BrdAddendumView(
            id=content_id,
            operation_id=command.operation_id,
            source_version_id=version.version_id,
            source_sha256=version.sha256,
            task_id=self.actor.task_id,
            author_id=self.actor.id,
            author=self.actor.name,
            created_at=datetime.now(UTC),
            text=command.text,
            sha256=hashlib.sha256(content).hexdigest(),
            size=len(content),
            storage_key=f"{self.actor.task_id}/{content_id}",
            basis=basis,
            refinements=refinements,
        )

    async def _publish(self, view: BrdAddendumView) -> None:
        async def chunks() -> AsyncIterator[bytes]:
            yield view.text.encode("utf-8")

        staged: StagedFile = await self.files_storage.stage(chunks())
        try:
            if (staged.sha256, staged.size) != (view.sha256, view.size):
                raise DocumentFailure(DocumentErrorCode.CORRUPT_METADATA)
            await self.files_storage.publish(staged, view.storage_key)
            await self._verified(view)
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


def check_addendum_basis(
    view: BrdAddendumView, basis: list[AddendumBasis], refinements: list[AddendumRefinementBasis]
) -> None:
    if view.basis != basis or view.refinements != refinements:
        raise BrdAddendumConflict("addendum_basis_changed")

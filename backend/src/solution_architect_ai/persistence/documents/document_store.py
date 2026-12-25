from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Final
from uuid import UUID, uuid4

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Nullable, Result, ScalarResult, Select, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from solution_architect_ai.application.errors.chat_errors import Conflict, Missing
from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.application.internal.documents.document_identity import PARSED_DOCUMENT
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    DocumentView,
    StoredParse,
    UploadDocument,
    UploadOperationView,
    UploadStage,
)
from solution_architect_ai.domain.documents import DocumentFragment, SourceLocator
from solution_architect_ai.persistence.documents.document_models import (
    DocumentFragmentRow,
    DocumentRow,
    DocumentUploadRow,
    DocumentVersionRow,
    MessageDocumentVersionRow,
    ParsedDocumentRow,
)
from solution_architect_ai.persistence.models import ChatRow, MessageRow, ProjectRow, TaskRow
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.stored_data import (
    read_stored_json,
    read_stored_json_value,
    read_stored_model,
    read_stored_value,
)

LOCATOR: Final[TypeAdapter[SourceLocator]] = TypeAdapter(SourceLocator)


def upload_view(row: DocumentUploadRow) -> UploadOperationView:
    return UploadOperationView(
        operation_id=row.operation_id,
        payload_digest=row.payload_digest,
        stage=read_stored_value(
            TypeAdapter(UploadStage),
            row.stage,
            strict=False,
            failure=DocumentFailure(DocumentErrorCode.CORRUPT_METADATA),
        ),
        version=read_stored_json(
            DocumentVersionView,
            row.version_json,
            failure=DocumentFailure(DocumentErrorCode.CORRUPT_METADATA),
            strict=True,
        ),
    )


class SqlAlchemyDocumentStore:
    def __init__(self, session: AsyncSession, *, task_id: UUID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    async def list_documents(self, *, include_archived: bool = False) -> list[DocumentView]:
        latest_version_id: Select[UUID] = (
            select(DocumentVersionRow.version_id)
            .where(
                DocumentVersionRow.file_id == DocumentRow.file_id,
                DocumentVersionRow.task_id == self.task_id,
                DocumentVersionRow.archived_at.is_(None),
                DocumentRow.archived_at.is_(None),
            )
            .order_by(DocumentVersionRow.uploaded_at.desc(), DocumentVersionRow.version_id)
            .limit(1)
            .correlate(DocumentRow)
        )
        # Send only hidden IDs with the card. History, version labels and old
        # source links continue to use the complete immutable sequence.
        exclusions: Select[Sequence[UUID] | None] = (
            select(Nullable(func.array_agg(DocumentVersionRow.version_id)))
            .where(
                DocumentVersionRow.file_id == DocumentRow.file_id,
                DocumentVersionRow.task_id == self.task_id,
                or_(
                    DocumentRow.archived_at.is_not(None),
                    DocumentVersionRow.archived_at.is_not(None),
                ),
            )
            .correlate(DocumentRow)
        )
        latest_version: type[DocumentVersionRow] = aliased(DocumentVersionRow)
        rows: Result[
            DocumentRow, DocumentVersionRow | None, Sequence[UUID] | None
        ] = await self.session.execute(
            select(DocumentRow, latest_version, exclusions.scalar_subquery())
            .outerjoin(
                latest_version, latest_version.version_id == latest_version_id.scalar_subquery()
            )
            .where(
                DocumentRow.task_id == self.task_id,
                true() if include_archived else DocumentRow.archived_at.is_(None),
            )
            .order_by(DocumentRow.created_at.desc(), DocumentRow.file_id)
        )
        return [
            read_stored_model(
                DocumentView, document, failure=DocumentFailure(DocumentErrorCode.CORRUPT_METADATA)
            ).model_copy(
                update={
                    "latest_version": read_stored_model(
                        DocumentVersionView,
                        version,
                        failure=DocumentFailure(DocumentErrorCode.CORRUPT_METADATA),
                    )
                    if version
                    else None,
                    "archived_version_ids": sorted(excluded or []),
                }
            )
            for document, version, excluded in rows
        ]

    async def set_archive(self, file_id: UUID, version_id: UUID | None, *, archived: bool) -> None:
        # Use the same lock order as version publication. A repeated PUT is a
        # no-op, including its timestamp. A parent never modifies child flags.
        await self._lock_task()
        document: DocumentRow = await self.document_row(file_id)
        target: DocumentRow | DocumentVersionRow = document
        if version_id is not None:
            version: DocumentVersionRow = await self.version_row(version_id, lock=True)
            if version.file_id != file_id:
                raise Missing("document_version")
            if document.archived_at is not None:
                raise DocumentFailure(DocumentErrorCode.ARCHIVED)
            target = version
        if (target.archived_at is not None) != archived:
            target.archived_at = datetime.now(UTC) if archived else None
            await self.session.flush()

    async def document_row(self, file_id: UUID) -> DocumentRow:
        row: DocumentRow | None = await self.session.scalar(
            select(DocumentRow).where(
                DocumentRow.file_id == file_id, DocumentRow.task_id == self.task_id
            )
        )
        if row is None:
            raise Missing("document")
        return row

    async def list_versions(self, file_id: UUID) -> list[DocumentVersionView]:
        await self.document_row(file_id)
        rows: ScalarResult[DocumentVersionRow] = await self.session.scalars(
            select(DocumentVersionRow)
            .where(
                DocumentVersionRow.file_id == file_id, DocumentVersionRow.task_id == self.task_id
            )
            .order_by(DocumentVersionRow.uploaded_at.desc(), DocumentVersionRow.version_id)
        )
        return [
            read_stored_model(
                DocumentVersionView,
                row,
                failure=DocumentFailure(DocumentErrorCode.CORRUPT_METADATA),
            )
            for row in rows
        ]

    async def version_row(self, version_id: UUID, *, lock: bool = False) -> DocumentVersionRow:
        query: Select[DocumentVersionRow] = select(DocumentVersionRow).where(
            DocumentVersionRow.version_id == version_id, DocumentVersionRow.task_id == self.task_id
        )
        row: DocumentVersionRow | None = await self.session.scalar(
            query.with_for_update() if lock else query
        )
        if row is None:
            raise Missing("document_version")
        return row

    async def get_version(self, version_id: UUID) -> DocumentVersionView:
        return read_stored_model(
            DocumentVersionView,
            await self.version_row(version_id),
            failure=DocumentFailure(DocumentErrorCode.CORRUPT_METADATA),
        )

    async def get_version_in_workspace(
        self, version_id: UUID, workspace_id: UUID
    ) -> DocumentVersionView:
        row: DocumentVersionRow | None = await self.session.scalar(
            select(DocumentVersionRow)
            .join(TaskRow, TaskRow.id == DocumentVersionRow.task_id)
            .join(ProjectRow, ProjectRow.id == TaskRow.project_id)
            .where(
                DocumentVersionRow.version_id == version_id,
                ProjectRow.workspace_id == workspace_id,
            )
        )
        if row is None:
            raise Missing("document_version")
        return read_stored_model(
            DocumentVersionView,
            row,
            failure=DocumentFailure(DocumentErrorCode.CORRUPT_METADATA),
        )

    async def get_parse_in_workspace(
        self, version_id: UUID, workspace_id: UUID
    ) -> StoredParse | None:
        await self.get_version_in_workspace(version_id, workspace_id)
        row: ParsedDocumentRow | None = await self.session.get(ParsedDocumentRow, version_id)
        if row is None:
            return None
        parsed: StoredParse = StoredParse(
            document=read_stored_json_value(
                PARSED_DOCUMENT,
                row.body,
                failure=DocumentFailure(DocumentErrorCode.CORRUPT_PARSE),
            ),
            digest=row.digest,
        )
        if row.parser_version != parsed.document.parser_version:
            raise DocumentFailure(DocumentErrorCode.CORRUPT_PARSE)
        fragments: list[DocumentFragmentRow] = list(
            await self.session.scalars(
                select(DocumentFragmentRow).where(DocumentFragmentRow.version_id == version_id)
            )
        )
        persisted: dict[UUID, DocumentFragment] = {
            item.fragment_id: DocumentFragment(
                item.fragment_id,
                item.text,
                read_stored_json_value(
                    LOCATOR,
                    item.locator_json,
                    failure=DocumentFailure(DocumentErrorCode.CORRUPT_PARSE),
                ),
            )
            for item in fragments
        }
        expected: dict[UUID, DocumentFragment] = {
            item.fragment_id: item for item in parsed.document.fragments
        }
        if len(parsed.document.fragments) != len(expected) or persisted != expected:
            raise DocumentFailure(DocumentErrorCode.CORRUPT_PARSE)
        return parsed

    async def upload_row(self, operation_id: UUID) -> DocumentUploadRow | None:
        return await self.session.scalar(
            select(DocumentUploadRow)
            .where(
                DocumentUploadRow.operation_id == operation_id,
                DocumentUploadRow.task_id == self.task_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def prepare(
        self, command: UploadDocument, size: int, digest: str, payload_digest: str
    ) -> UploadOperationView:
        await self._lock_task()
        existing: DocumentUploadRow | None = await self.upload_row(command.operation_id)
        if existing is not None:
            if existing.payload_digest != payload_digest:
                raise Conflict("upload_payload_mismatch")
            return upload_view(existing)
        await guard_operation_scope(
            self.session,
            "document-upload",
            command.operation_id,
            select(DocumentUploadRow.operation_id).where(
                DocumentUploadRow.operation_id == command.operation_id,
                DocumentUploadRow.task_id != self.task_id,
            ),
        )
        file_id: UUID = command.file_id or uuid4()
        if command.file_id is None:
            self.session.add(
                DocumentRow(
                    file_id=file_id,
                    task_id=self.task_id,
                    name=command.filename,
                    created_at=datetime.now(UTC),
                )
            )
            await self.session.flush()
        elif (await self.document_row(file_id)).archived_at is not None:
            raise DocumentFailure(DocumentErrorCode.ARCHIVED)
        version_id: UUID = uuid4()
        version: DocumentVersionView = DocumentVersionView(
            file_id=file_id,
            version_id=version_id,
            task_id=self.task_id,
            sha256=digest,
            mime_type=command.mime_type,
            size=size,
            original_name=command.filename,
            uploaded_at=datetime.now(UTC),
            storage_key=f"{self.task_id}/{version_id}",
        )
        row: DocumentUploadRow = DocumentUploadRow(
            id=uuid4(),
            task_id=self.task_id,
            operation_id=command.operation_id,
            payload_digest=payload_digest,
            stage=UploadStage.PREPARED.value,
            version_json=version.model_dump_json(),
        )
        self.session.add(row)
        await self.session.flush()
        return upload_view(row)

    async def _lock_task(self) -> None:
        task: TaskRow | None = await self.session.scalar(
            select(TaskRow).where(TaskRow.id == self.task_id).with_for_update()
        )
        if task is None:
            raise Missing("task")

    async def complete(self, operation_id: UUID) -> DocumentVersionView:
        # Serialize version visibility with acceptance before taking the upload lock.
        await self._lock_task()
        row: DocumentUploadRow | None = await self.upload_row(operation_id)
        if row is None:
            raise Missing("document_upload")
        operation: UploadOperationView = upload_view(row)
        if operation.stage == UploadStage.COMPLETED:
            return await self.get_version(operation.version.version_id)
        version: DocumentVersionView = operation.version
        self.session.add(DocumentVersionRow(**version.model_dump()))
        row.stage = UploadStage.COMPLETED.value
        await self.session.flush()
        return version

    async def pending(self) -> list[UploadOperationView]:
        rows: ScalarResult[DocumentUploadRow] = await self.session.scalars(
            select(DocumentUploadRow).where(
                DocumentUploadRow.task_id == self.task_id,
                DocumentUploadRow.stage == UploadStage.PREPARED.value,
            )
        )
        return [upload_view(row) for row in rows]

    async def get_upload_operation(self, operation_id: UUID) -> UploadOperationView:
        row: DocumentUploadRow | None = await self.upload_row(operation_id)
        if row is None:
            raise Missing("document_upload")
        return upload_view(row)

    async def get_parse(self, version_id: UUID) -> StoredParse | None:
        await self.version_row(version_id)
        row: ParsedDocumentRow | None = await self.session.get(ParsedDocumentRow, version_id)
        if row is None:
            return None
        try:
            return StoredParse(
                document=PARSED_DOCUMENT.validate_json(row.body, strict=True), digest=row.digest
            )
        except ValidationError:
            raise DocumentFailure(DocumentErrorCode.CORRUPT_PARSE) from None

    async def save_parse(self, parsed: StoredParse) -> StoredParse:
        await self.version_row(parsed.document.version_id, lock=True)
        existing: StoredParse | None = await self.get_parse(parsed.document.version_id)
        if existing is not None:
            return existing
        self.session.add(
            ParsedDocumentRow(
                version_id=parsed.document.version_id,
                parser_version=parsed.document.parser_version,
                body=PARSED_DOCUMENT.dump_json(parsed.document, exclude={"structure"}).decode(),
                digest=parsed.digest,
            )
        )
        await self.session.flush()
        fragment: DocumentFragment
        for fragment in parsed.document.fragments:
            self.session.add(
                DocumentFragmentRow(
                    fragment_id=fragment.fragment_id,
                    version_id=parsed.document.version_id,
                    text=fragment.text,
                    locator_json=LOCATOR.dump_json(fragment.locator).decode(),
                )
            )
        await self.session.flush()
        return parsed

    async def attach_document(self, message_id: UUID, version_id: UUID) -> DocumentVersionView:
        message: MessageRow | None = await self.session.scalar(
            select(MessageRow)
            .join(ChatRow, ChatRow.id == MessageRow.chat_id)
            .where(MessageRow.id == message_id, ChatRow.task_id == self.task_id)
            .with_for_update(of=MessageRow)
        )
        if message is None:
            raise Missing("message")
        version: DocumentVersionView = await self.get_version(version_id)
        row: MessageDocumentVersionRow | None = await self.session.get(
            MessageDocumentVersionRow, (message_id, version_id)
        )
        if row is None:
            self.session.add(
                MessageDocumentVersionRow(message_id=message_id, version_id=version_id)
            )
            await self.session.flush()
        return version

    async def list_attachments(self, message_id: UUID) -> list[DocumentVersionView]:
        message: MessageRow | None = await self.session.scalar(
            select(MessageRow)
            .join(ChatRow, ChatRow.id == MessageRow.chat_id)
            .where(MessageRow.id == message_id, ChatRow.task_id == self.task_id)
        )
        if message is None:
            raise Missing("message")
        rows: ScalarResult[DocumentVersionRow] = await self.session.scalars(
            select(DocumentVersionRow)
            .join(
                MessageDocumentVersionRow,
                MessageDocumentVersionRow.version_id == DocumentVersionRow.version_id,
            )
            .where(
                MessageDocumentVersionRow.message_id == message_id,
                DocumentVersionRow.task_id == self.task_id,
            )
            .order_by(DocumentVersionRow.uploaded_at, DocumentVersionRow.version_id)
        )
        return [
            read_stored_model(
                DocumentVersionView,
                row,
                failure=DocumentFailure(DocumentErrorCode.CORRUPT_METADATA),
            )
            for row in rows
        ]

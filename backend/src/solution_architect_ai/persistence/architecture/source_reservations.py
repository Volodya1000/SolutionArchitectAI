from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.persistence.architecture.models import (
    SourcePublicationPinRow,
    SourceReservationRow,
)
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.models import WorkspaceRepositoryRow


async def reserve_sources(
    session: AsyncSession,
    task_id: UUID,
    workspace_id: UUID,
    operation_id: UUID,
    version_ids: tuple[UUID, ...],
) -> None:
    repository_id: UUID | None = await session.scalar(
        select(WorkspaceRepositoryRow.repository_id).where(
            WorkspaceRepositoryRow.workspace_id == workspace_id
        )
    )
    if repository_id is None:
        raise Missing("repository")
    documents: SqlAlchemyDocumentStore = SqlAlchemyDocumentStore(session, task_id=task_id)
    version_id: UUID
    for version_id in sorted(set(version_ids), key=str):
        await documents.get_version_in_workspace(version_id, workspace_id)
        if await documents.get_parse_in_workspace(version_id, workspace_id) is None:
            raise Missing("document_parse")
        await session.execute(
            insert(SourceReservationRow)
            .values(
                workspace_id=workspace_id,
                operation_id=operation_id,
                version_id=version_id,
                repository_id=repository_id,
            )
            .on_conflict_do_nothing()
        )


async def finalize_source_pins(
    session: AsyncSession, workspace_id: UUID, operation_id: UUID, commit_sha: str
) -> None:
    if len(commit_sha) != 40 or any(
        character not in "0123456789abcdef" for character in commit_sha
    ):
        raise ArchitectureFailure("invalid_commit_sha", "Expected a full Git commit SHA")
    rows: list[SourceReservationRow] = list(
        await session.scalars(
            select(SourceReservationRow)
            .where(
                SourceReservationRow.workspace_id == workspace_id,
                SourceReservationRow.operation_id == operation_id,
            )
            .with_for_update()
        )
    )
    row: SourceReservationRow
    for row in rows:
        await session.execute(
            insert(SourcePublicationPinRow)
            .values(
                repository_id=row.repository_id,
                commit_sha=commit_sha,
                version_id=row.version_id,
            )
            .on_conflict_do_nothing()
        )
    await session.execute(
        delete(SourceReservationRow).where(
            SourceReservationRow.workspace_id == workspace_id,
            SourceReservationRow.operation_id == operation_id,
        )
    )

from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine

from backend.test_helpers.postgres_isolation import isolated_test_database
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.protocols.architecture_protocols import DraftRevision
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.di.providers import database_url
from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(name="engine")
async def migration_engine() -> AsyncGenerator[AsyncEngine]:
    database: str
    async with isolated_test_database(bootstrap().database) as database:
        engine: AsyncEngine = create_async_engine(database_url(bootstrap()).set(database=database))
        try:
            yield engine
        finally:
            await engine.dispose()


def run_migration(connection: Connection, target: str, workspace_id: UUID | None) -> None:
    config: Config = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    config.attributes["connection"] = connection
    config.attributes["workspace_id"] = workspace_id
    if target == "0010_architecture_drafts":
        command.downgrade(config, target)
    else:
        command.upgrade(config, target)


async def test_workspace_migration_preserves_4a_raw_history_and_diagnostics(
    engine: AsyncEngine,
) -> None:
    workspace_id: UUID = uuid4()
    raw: bytes = (Path(__file__).parents[1] / "fixtures/pr4a/reporting-draft.json").read_bytes()
    connection: AsyncConnection
    async with engine.begin() as connection:
        await connection.run_sync(run_migration, "0010_architecture_drafts", None)
        await connection.execute(
            text(
                "INSERT INTO architecture_drafts VALUES ('10000000-0000-4000-8000-000000000002',1)"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO architecture_draft_revisions VALUES ('10000000-0000-4000-8000-000000000002',1,1,:raw,:canonical,:validation,'10000000-0000-4000-8000-000000000003','Legacy author',now())"
            ),
            {
                "raw": raw,
                "canonical": raw.decode("utf-8"),
                "validation": '{"issues":[],"scope":"structure"}',
            },
        )
        await connection.run_sync(run_migration, "head", workspace_id)
    async with engine.connect() as connection:
        saved: tuple[object, ...] = (
            await connection.execute(
                text(
                    "SELECT raw_bytes, validation_json, author_name FROM architecture_draft_revisions"
                )
            )
        ).one()
        assert saved == (raw, '{"issues":[],"scope":"structure"}', "Legacy author")
        assert (
            await connection.execute(
                text("SELECT last_valid_version FROM architecture_draft_revisions")
            )
        ).scalar_one() == 1
        assert (
            await connection.execute(
                text("SELECT canonical_json FROM architecture_draft_revisions")
            )
        ).scalar_one() == raw.decode("utf-8")
        assert (
            await connection.execute(text("SELECT workspace_id FROM projects"))
        ).scalar_one() == workspace_id
        assert (await connection.execute(text("SELECT head_sha FROM tasks"))).scalar_one() is None
        assert (
            await connection.execute(text("SELECT base_head FROM architecture_draft_revisions"))
        ).scalar_one() is None
        assert (
            await connection.execute(
                text("SELECT count(*) FROM tasks WHERE git_state='uninitialized'")
            )
        ).scalar_one() == 1


async def test_migration_requires_explicit_workspace_and_rolls_back(engine: AsyncEngine) -> None:
    connection: AsyncConnection
    async with engine.begin() as connection:
        await connection.run_sync(run_migration, "0010_architecture_drafts", None)
    with pytest.raises(ValueError, match="Workspace"):
        async with engine.begin() as connection:
            await connection.run_sync(run_migration, "0011_workspace_scope", None)


async def test_database_prevents_project_and_task_reparent(engine: AsyncEngine) -> None:
    connection: AsyncConnection
    async with engine.begin() as connection:
        await connection.execute(
            text("INSERT INTO projects(id,title,workspace_id) VALUES (:id,'other',:workspace)"),
            {"id": uuid4(), "workspace": UUID("10000000-0000-4000-8000-000000000004")},
        )
    with pytest.raises(DBAPIError):
        async with engine.begin() as connection:
            await connection.execute(
                text("UPDATE tasks SET project_id=(SELECT id FROM projects WHERE title='other')")
            )
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE projects SET workspace_id=:id"), {"id": uuid4()})


@pytest.mark.parametrize(
    "mutation",
    [
        "UPDATE architecture_draft_revisions SET raw_bytes='tampered'",
        "UPDATE architecture_draft_revisions SET canonical_json='{}'",
        "UPDATE architecture_draft_revisions SET validation_json='{}'",
        "UPDATE architecture_draft_revisions SET base_head=repeat('a',40)",
        "DELETE FROM architecture_draft_revisions",
    ],
)
async def test_draft_history_rejects_sql_mutation_and_allows_append(
    engine: AsyncEngine, mutation: str
) -> None:
    task_id: UUID = UUID("10000000-0000-4000-8000-000000000002")
    async with AsyncSession(engine) as session, session.begin():
        store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
            session, actor=ActorContext.local(task_id)
        )
        await store.append(
            task_id, 0, "first raw", "first canonical", validation=ValidationResult()
        )
    with pytest.raises(IntegrityError, match="Architecture history is immutable"):
        async with engine.begin() as connection:
            await connection.execute(text(mutation))
    async with AsyncSession(engine) as session, session.begin():
        store = SqlAlchemyArchitectureStore(session, actor=ActorContext.local(task_id))
        await store.append(
            task_id, 1, "second raw", "second canonical", validation=ValidationResult()
        )
    async with AsyncSession(engine) as session:
        store = SqlAlchemyArchitectureStore(session, actor=ActorContext.local(task_id))
        first: DraftRevision = await store.revision(task_id, 1)
        current: DraftRevision | None = await store.current(task_id)
        assert first.raw_json == "first raw"
        assert first.canonical_json == "first canonical"
        assert current is not None
        assert (current.version, current.last_valid_version, current.raw_json) == (
            2,
            2,
            "second raw",
        )

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.di.providers import database_url
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


def migrate_title_status(connection: Connection, *, upgrade: bool) -> None:
    config: Config = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    config.attributes["connection"] = connection
    if upgrade:
        command.upgrade(config, "head")
    else:
        command.downgrade(config, "0020_llm_chat_titles")


async def test_title_status_migration_preserves_existing_names_and_generation_progress() -> None:
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    states: tuple[str, ...] = ("manual", "pending", "running", "completed", "failed")
    chat_ids: list[UUID] = [uuid4() for _ in states]
    claimed_at: datetime = datetime(2026, 12, 8, tzinfo=UTC)
    try:
        connection: AsyncConnection
        async with engine.begin() as connection:
            await connection.run_sync(migrate_title_status, upgrade=False)
            state: str
            for index, state in enumerate(states):
                await connection.execute(
                    text("""
                        INSERT INTO chats
                            (id, task_id, title, pinned, title_state, title_revision,
                                title_claimed_at, created_at)
                        VALUES (:id, :task, :title, :pinned, :state, :revision, :claimed_at, :created_at)
                    """),
                    {
                        "id": chat_ids[index],
                        "task": DEFAULT_TASK_ID,
                        "title": state,
                        "pinned": state == "manual",
                        "state": state,
                        "revision": index + 1,
                        "claimed_at": claimed_at if state == "running" else None,
                        "created_at": datetime(2026, 12, 7, tzinfo=UTC),
                    },
                )
            await connection.run_sync(migrate_title_status, upgrade=True)

        async with engine.connect() as connection:
            migrated: Sequence[tuple[UUID, str, bool, str | None, int, datetime | None]] = (
                (
                    await connection.execute(
                        text("""
                            SELECT id, title, pinned, title_generation_status,
                                title_revision, title_claimed_at FROM chats ORDER BY title_revision
                        """)
                    )
                )
                .tuples()
                .all()
            )
            assert migrated == [
                (chat_ids[0], "manual", True, None, 1, None),
                (chat_ids[1], "pending", False, "queued", 2, None),
                (chat_ids[2], "running", False, "running", 3, claimed_at),
                (chat_ids[3], "completed", False, "completed", 4, None),
                (chat_ids[4], "failed", False, "failed", 5, None),
            ]

        async with engine.begin() as connection:
            await connection.run_sync(migrate_title_status, upgrade=False)
        async with engine.connect() as connection:
            restored: Sequence[tuple[str, str]] = (
                (
                    await connection.execute(
                        text("SELECT title, title_state FROM chats ORDER BY title_revision")
                    )
                )
                .tuples()
                .all()
            )
            assert restored == [
                ("manual", "manual"),
                ("pending", "pending"),
                ("running", "running"),
                ("completed", "completed"),
                ("failed", "failed"),
            ]
    finally:
        await engine.dispose()

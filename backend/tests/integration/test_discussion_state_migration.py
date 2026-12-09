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


def migrate_discussions(connection: Connection, *, upgrade: bool) -> None:
    config: Config = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    config.attributes["connection"] = connection
    if upgrade:
        command.upgrade(config, "head")
    else:
        command.downgrade(config, "0022_question_creation_time")


async def test_existing_chats_keep_ids_titles_pins_and_messages_and_start_open() -> None:
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    chat_id: UUID = uuid4()
    message_id: UUID = uuid4()
    try:
        connection: AsyncConnection
        async with engine.begin() as connection:
            await connection.run_sync(migrate_discussions, upgrade=False)
            await connection.execute(
                text("""
                INSERT INTO chats (id, task_id, title, pinned, title_revision, created_at)
                VALUES (:id, :task, 'Старое имя', true, 7, :created)
            """),
                {
                    "id": chat_id,
                    "task": DEFAULT_TASK_ID,
                    "created": datetime(2026, 12, 1, tzinfo=UTC),
                },
            )
            await connection.execute(
                text("""
                INSERT INTO messages (id, chat_id, role, content, position, incomplete)
                VALUES (:id, :chat, 'assistant', 'Сохранённый частичный ответ', 1, true)
            """),
                {"id": message_id, "chat": chat_id},
            )
            await connection.run_sync(migrate_discussions, upgrade=True)
        async with engine.connect() as connection:
            rows: Sequence[tuple[UUID, str, bool, int, str, int, UUID, str, bool]] = (
                (
                    await connection.execute(
                        text("""
                    SELECT c.id, c.title, c.pinned, c.title_revision, c.state, c.state_revision,
                        m.id, m.content, m.incomplete
                    FROM chats c JOIN messages m ON m.chat_id = c.id WHERE c.id = :id
                """),
                        {"id": chat_id},
                    )
                )
                .tuples()
                .all()
            )
            assert rows == [
                (
                    chat_id,
                    "Старое имя",
                    True,
                    7,
                    "open",
                    0,
                    message_id,
                    "Сохранённый частичный ответ",
                    True,
                )
            ]
    finally:
        await engine.dispose()

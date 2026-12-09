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


def migrate_question_time(connection: Connection, *, upgrade: bool) -> None:
    config: Config = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    config.attributes["connection"] = connection
    if upgrade:
        command.upgrade(config, "head")
    else:
        command.downgrade(config, "0021_title_generation_run_status")


async def test_question_migration_dates_only_new_questions() -> None:
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    old_id: UUID = uuid4()
    new_id: UUID = uuid4()
    try:
        connection: AsyncConnection
        async with engine.begin() as connection:
            await connection.run_sync(migrate_question_time, upgrade=False)
            await connection.execute(
                text("""INSERT INTO clarification_questions (id, task_id, history_id, gap_key, revision)
                        VALUES (:id, :task_id, :task_id, 'old-question', 1)"""),
                {"id": old_id, "task_id": DEFAULT_TASK_ID},
            )
            await connection.run_sync(migrate_question_time, upgrade=True)
        async with engine.begin() as connection:
            await connection.execute(
                text("""INSERT INTO clarification_questions (id, task_id, history_id, gap_key, revision)
                        VALUES (:id, :task_id, :task_id, 'new-question', 1)"""),
                {"id": new_id, "task_id": DEFAULT_TASK_ID},
            )
        async with engine.connect() as connection:
            old_created: object = await connection.scalar(
                text("SELECT created_at FROM clarification_questions WHERE id = :id"),
                {"id": old_id},
            )
            new_dated: object = await connection.scalar(
                text("SELECT created_at IS NOT NULL FROM clarification_questions WHERE id = :id"),
                {"id": new_id},
            )
            assert old_created is None
            assert new_dated is True
    finally:
        await engine.dispose()

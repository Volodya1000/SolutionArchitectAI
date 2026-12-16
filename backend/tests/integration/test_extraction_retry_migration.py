from typing import Final

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from backend.test_helpers.extraction_resources import ExtractionResources

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_retry_journal_migration_downgrades_and_returns_to_actual_head(
    resources: ExtractionResources,
) -> None:
    engine: AsyncEngine = await resources.container.get(AsyncEngine)

    def migrate(connection: Connection) -> None:
        config: Config = Config("backend/alembic.ini")
        config.set_main_option("path_separator", "os")
        config.attributes["connection"] = connection
        command.downgrade(config, "0026_chat_sketches")
        assert connection.scalar(text("SELECT to_regclass('architecture_check_records')")) is None
        assert connection.scalar(text("SELECT to_regclass('extraction_retry_operations')")) is None
        command.upgrade(config, "head")
        assert (
            connection.scalar(text("SELECT to_regclass('architecture_check_records')"))
            == "architecture_check_records"
        )
        assert (
            connection.scalar(text("SELECT version_num FROM alembic_version"))
            == "0031_requirement_refinements"
        )
        assert (
            connection.scalar(text("SELECT to_regclass('extraction_retry_operations')"))
            == "extraction_retry_operations"
        )

    async with engine.begin() as connection:
        await connection.run_sync(migrate)

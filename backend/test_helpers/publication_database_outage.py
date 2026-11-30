from uuid import UUID

from psycopg import AsyncConnection, sql

from solution_architect_ai.config.models import DatabaseSettings


class PublicationDatabaseOutage:
    def __init__(self, settings: DatabaseSettings) -> None:
        if not settings.database.startswith("saa_") or not settings.database.endswith("_test"):
            raise ValueError("Outage injection requires a disposable per-test database")
        self.settings: DatabaseSettings = settings
        self.armed: bool = True

    async def connect(self) -> AsyncConnection[tuple[object, ...]]:
        return await AsyncConnection.connect(
            host=self.settings.host,
            port=self.settings.port,
            user=self.settings.user,
            password=self.settings.credentials.password.get_secret_value(),
            dbname="postgres",
            autocommit=True,
        )

    async def reached(self, point: str, operation_id: UUID) -> None:
        del operation_id
        if point != "after_ref_cas" or not self.armed:
            return
        self.armed = False
        connection: AsyncConnection[tuple[object, ...]] = await self.connect()
        async with connection:
            await connection.execute(
                sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS false").format(
                    sql.Identifier(self.settings.database)
                )
            )
            await connection.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s",
                (self.settings.database,),
            )

    async def restore(self) -> None:
        connection: AsyncConnection[tuple[object, ...]] = await self.connect()
        async with connection:
            await connection.execute(
                sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(
                    sql.Identifier(self.settings.database)
                )
            )

from uuid import UUID


class PublicationEvents:
    async def reached(self, point: str, operation_id: UUID) -> None:
        # Composition injects a controlled observer only for fault tests.
        del point, operation_id

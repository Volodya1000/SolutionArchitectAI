from collections.abc import Awaitable, Callable
from typing import Protocol


class PublicationCommandRunner(Protocol):
    """Run an accepted command independently of the caller's lifetime."""

    async def run[ResultT](self, command: Callable[[], Awaitable[ResultT]]) -> ResultT: ...

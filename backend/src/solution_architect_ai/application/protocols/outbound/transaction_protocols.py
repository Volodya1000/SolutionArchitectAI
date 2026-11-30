from collections.abc import Awaitable, Callable
from typing import Protocol


class TransactionRunner(Protocol):
    async def run[ResultT](self, operation: Callable[[], Awaitable[ResultT]]) -> ResultT: ...

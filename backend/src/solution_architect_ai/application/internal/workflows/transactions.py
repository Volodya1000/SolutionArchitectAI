from collections.abc import Awaitable, Callable


class DirectTransactionRunner:
    async def run[ResultT](self, operation: Callable[[], Awaitable[ResultT]]) -> ResultT:
        return await operation()

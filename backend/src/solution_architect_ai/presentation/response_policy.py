"""Application-wide API headers; representation-specific protection stays in responses."""

from typing import Final

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

PRIVATE_NO_STORE: Final[str] = "private, no-store"
API_RESPONSE_HEADERS: Final[dict[str, object]] = {
    "Cache-Control": {"schema": {"type": "string", "const": PRIVATE_NO_STORE}},
    "X-Content-Type-Options": {"schema": {"type": "string", "const": "nosniff"}},
}


class ApiResponsePolicy:
    """Protect API data, including errors and streams, without buffering bodies."""

    def __init__(self, app: ASGIApp) -> None:
        self.app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return

        async def send_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers: MutableHeaders = MutableHeaders(scope=message)
                headers["Cache-Control"] = PRIVATE_NO_STORE
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        await self.app(scope, receive, send_headers)

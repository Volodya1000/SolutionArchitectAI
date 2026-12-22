"""Keep provider switches exclusive with other writes in the single-process server."""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class ProviderReloadGuard:
    def __init__(self, app: ASGIApp) -> None:
        self.app: ASGIApp = app
        self.writers: int = 0
        self.switching: bool = False
        self.restarting: bool = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return
        switch: bool = scope["path"].rstrip("/") == "/api/model/providers/activate"
        if self.restarting or self.switching or (switch and self.writers):
            await JSONResponse(
                {"code": "provider_busy"},
                status_code=409,
                headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
            )(scope, receive, send)
            return
        self.switching = switch
        self.writers += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.writers -= 1
            if switch:
                self.switching = False

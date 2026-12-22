import re
from collections.abc import Callable, Coroutine
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from solution_architect_ai.application.models.inbound.providers import (
    NewProvider,
    ProviderCatalog,
    ProviderConnection,
    SelectProvider,
)
from solution_architect_ai.application.services.provider_service import ProviderService


def local_settings_request(request: Request) -> bool:
    host: str = request.headers.get("x-saa-ui-host", "")
    if not re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?", host):
        return False
    if request.headers.get("sec-fetch-site") != "same-origin":
        return False
    return request.method == "GET" or request.headers.get("origin") in {
        f"http://{host}",
        f"https://{host}",
    }


class SettingsRoute(DishkaRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[object, object, Response]]:
        handle: Callable[[Request], Coroutine[object, object, Response]] = (
            super().get_route_handler()
        )

        async def guarded(request: Request) -> Response:
            if not local_settings_request(request):
                return JSONResponse({"code": "local_settings_only"}, status_code=403)
            try:
                return await handle(request)
            except RequestValidationError:
                # FastAPI's default validation errors can echo the input, including credentials.
                return JSONResponse({"code": "invalid_provider"}, status_code=422)
            except OSError:
                return JSONResponse({"code": "provider_storage_unavailable"}, status_code=503)

        return guarded


router: APIRouter = APIRouter(prefix="/api/model/providers", route_class=SettingsRoute)


@router.get("")
async def list_providers(service: FromDishka[ProviderService]) -> ProviderCatalog:
    return service.catalog()


@router.post("")
async def add_provider(body: NewProvider, service: FromDishka[ProviderService]) -> ProviderCatalog:
    return service.add(body)


@router.post("/models")
async def list_models(body: ProviderConnection, service: FromDishka[ProviderService]) -> list[str]:
    return await service.models(body)


@router.post("/activate")
async def activate_provider(
    body: SelectProvider, service: FromDishka[ProviderService]
) -> ProviderCatalog:
    return await service.activate(body)


@router.delete("/{provider_id}")
async def remove_provider(
    provider_id: UUID, service: FromDishka[ProviderService]
) -> ProviderCatalog:
    return service.remove(provider_id)

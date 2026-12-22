import uvicorn

from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.main import bootstrap, create_app
from solution_architect_ai.infrastructure.llm.provider_reload import ProviderReloadGuard


def main() -> None:
    settings: Settings = bootstrap()
    while serve(settings):
        settings = bootstrap()


def serve(settings: Settings) -> bool:
    def reload_provider() -> None:
        guard.restarting = True
        server.should_exit = True

    guard: ProviderReloadGuard = ProviderReloadGuard(create_app(restart=reload_provider))
    server: uvicorn.Server = uvicorn.Server(
        uvicorn.Config(
            guard,
            host=settings.server.host,
            port=settings.server.port,
            workers=1,
            timeout_graceful_shutdown=3,
        )
    )
    server.run()
    return guard.restarting


if __name__ == "__main__":
    main()

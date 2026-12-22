from pathlib import Path
from typing import Final

import pytest
import uvicorn

from solution_architect_ai.di import container
from solution_architect_ai.infrastructure.llm.provider_reload import ProviderReloadGuard

BIND_ALL_HOST: Final[str] = "0.0.0.0"  # nosec B104


@pytest.mark.parametrize("host", [None, "127.0.0.1"])
def test_container_entrypoint_defaults_to_reachable_host_and_honors_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, host: str | None
) -> None:
    monkeypatch.setenv("SAA_CONFIG_ROOT", str(tmp_path))
    monkeypatch.setenv("SAA_SERVER__PORT", "8200")
    monkeypatch.delenv("SAA_SERVER__HOST", raising=False)
    if host is not None:
        monkeypatch.setenv("SAA_SERVER__HOST", host)
    launches: list[uvicorn.Config] = []

    def launch(server: uvicorn.Server) -> None:
        launches.append(server.config)

    monkeypatch.setattr(uvicorn.Server, "run", launch)
    container.main()
    assert len(launches) == 1
    options: uvicorn.Config = launches[0]
    assert options.host == (host or BIND_ALL_HOST)
    assert options.port == 8200
    assert isinstance(options.app, ProviderReloadGuard)
    assert options.workers == 1
    assert options.timeout_graceful_shutdown == 3

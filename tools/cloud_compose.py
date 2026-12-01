"""Opt-in Compose launcher for a VM with an HTTPS proxy and a session CA."""

import os
import shutil
import socket
import subprocess  # nosec B404
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final
from urllib.parse import SplitResult, urlsplit, urlunsplit

INTERNAL_HOSTS: Final[tuple[str, ...]] = (
    "localhost",
    "127.0.0.1",
    "::1",
    "backend",
    "migrate",
    "postgres",
    "fake-llm",
    "plantuml",
    "frontend",
    "vllm",
    "host.docker.internal",
)


def proxy_address(value: str) -> str:
    if not value:
        return ""
    parsed: SplitResult = urlsplit(value)
    if parsed.scheme != "http" or parsed.hostname is None:
        raise ValueError("Cloud launcher requires an http:// CONNECT proxy")
    # The outer VM's proxy hostname need not exist in Docker's DNS namespace.
    address: str = socket.gethostbyname(parsed.hostname)
    credentials: str = parsed.netloc.rpartition("@")[0]
    authority: str = (credentials + "@" if credentials else "") + address
    if parsed.port is not None:
        authority += f":{parsed.port}"
    return urlunsplit(parsed._replace(netloc=authority))


def cloud_environment(original: Mapping[str, str]) -> dict[str, str]:
    result: dict[str, str] = dict(original)
    ca: Path = Path(
        original.get("CLOUD_COMPOSE_CA_FILE")
        or original.get("SSL_CERT_FILE")
        or "/etc/ssl/certs/ca-certificates.crt"
    ).resolve()
    if not ca.is_file() or not os.access(ca, os.R_OK):
        raise ValueError("Cloud CA bundle must be an existing readable file")
    if ca.stat().st_mode & 0o444 != 0o444:
        raise ValueError("Cloud CA bundle must be readable by the container (mode 644 or 444)")
    bypass: list[str] = [
        *original.get("NO_PROXY", "").split(","),
        *original.get("no_proxy", "").split(","),
        *INTERNAL_HOSTS,
    ]
    result.update(
        {
            "CLOUD_COMPOSE_CA_FILE": str(ca),
            "CLOUD_COMPOSE_HTTP_PROXY": proxy_address(
                original.get("http_proxy") or original.get("HTTP_PROXY", "")
            ),
            "CLOUD_COMPOSE_HTTPS_PROXY": proxy_address(
                original.get("https_proxy") or original.get("HTTPS_PROXY", "")
            ),
            "CLOUD_COMPOSE_NO_PROXY": ",".join(dict.fromkeys(item for item in bypass if item)),
        }
    )
    # Avoid the Cloud desktop/browser's reserved ports; explicit values win.
    name: str
    port: str
    for name, port in (
        ("COMPOSE_BACKEND_PORT", "18000"),
        ("COMPOSE_FRONTEND_PORT", "18080"),
        ("COMPOSE_FAKE_LLM_PORT", "18001"),
        ("COMPOSE_POSTGRES_PORT", "15433"),
    ):
        result.setdefault(name, port)
    return result


def prepare_config_permissions(root: Path) -> None:
    # Only this tracked non-secret configuration is shared with UID 10001.
    config: Path = root / "config"
    app: Path = config / "app.yaml"
    if config.is_symlink() or app.is_symlink():
        raise ValueError("Cloud configuration must not be a symbolic link")
    config.chmod(0o755)
    app.chmod(0o644)


def main(arguments: Sequence[str] | None = None) -> int:
    args: list[str] = list(sys.argv[1:] if arguments is None else arguments)
    if not args:
        print("Usage: python -m tools.cloud_compose [Compose options] COMMAND [ARGS...]")
        return 2
    root: Path = Path(__file__).resolve().parents[1]
    try:
        docker: str | None = shutil.which("docker")
        if docker is None:
            raise ValueError("Docker CLI is required")
        environment: dict[str, str] = cloud_environment(os.environ)
        prepare_config_permissions(root)
    except ValueError as error:
        print(f"Cloud setup failed: {error}", file=sys.stderr)
        return 2
    except OSError:
        print(
            "Cloud setup failed: check Docker CLI, proxy DNS/URL, CA bundle and config permissions.",
            file=sys.stderr,
        )
        return 2
    return subprocess.run(  # nosec B603
        [
            docker,
            "compose",
            "-f",
            str(root / "docker-compose.yml"),
            "-f",
            str(root / "docker-compose.cloud.yml"),
            *args,
        ],
        cwd=root,
        env=environment,
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())

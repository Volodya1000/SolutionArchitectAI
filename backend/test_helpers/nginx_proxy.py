"""Exercise the pinned Nginx image with the production entrypoint and template."""

import os
import re
import subprocess  # nosec B404
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from shutil import copyfile
from typing import Final
from uuid import uuid4

import httpx

ROOT: Final[Path] = Path(__file__).resolve().parents[2]
# Production path inside a private container tmpfs; never a host temporary file.
NGINX_CONFIG: Final[str] = "/tmp/nginx/nginx.conf"  # nosec B108
NGINX_DIRECTORY: Final[str] = NGINX_CONFIG.rpartition("/")[0]
UPSTREAM_SCRIPT: Final[str] = "/app/nginx_upstream.py"


def docker(*arguments: str, check: bool = True) -> str:
    # Fixed executable and controlled argument vectors; no shell expansion.
    result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603 B607
        ["docker", *arguments], capture_output=True, text=True, check=check, timeout=120
    )
    return result.stdout + result.stderr


def frontend_image_settings() -> tuple[str, str]:
    source: str = (ROOT / "frontend/Dockerfile").read_text(encoding="utf-8")
    image: str = next(
        line.split()[1] for line in source.splitlines() if line.startswith("FROM nginx:")
    )
    match: re.Match[str] | None = re.search(r'NGINX_ENVSUBST_FILTER="([^"]+)"', source)
    if match is None:
        raise ValueError("Frontend Dockerfile must declare its substitution filter")
    return image, match.group(1)


@dataclass(frozen=True)
class NginxProxy:
    container: str
    base_url: str

    def default_timeout(self) -> str:
        return docker(
            "exec",
            self.container,
            "env",
            "-u",
            "API_PROXY_READ_TIMEOUT",
            "sh",
            "-c",
            '. /docker-entrypoint.d/15-app-defaults.envsh; printf "%s" "$API_PROXY_READ_TIMEOUT"',
        ).strip()

    def effective_config(self) -> str:
        return docker("exec", self.container, "nginx", "-T", "-c", NGINX_CONFIG)


def stage_inputs(directory: Path) -> None:
    source: Path
    for source in (
        ROOT / "frontend/nginx.conf",
        ROOT / "frontend/container-defaults.envsh",
        ROOT / "backend/test_helpers/nginx_upstream.py",
    ):
        target: Path = directory / source.name
        copyfile(source, target)
        target.chmod(0o755 if source.suffix == ".envsh" else 0o644)


def start_upstream(network: str, directory: Path) -> None:
    prefix: str = os.environ.get("QUALITY_IMAGE_PREFIX", "")
    if not prefix:
        raise RuntimeError("Use tools.quality backend-integration to prepare the test images")
    docker(
        "run",
        "-d",
        "--name",
        network + "-backend",
        "--network",
        network,
        "--network-alias",
        "backend",
        "--entrypoint",
        "python",
        "--mount",
        f"type=bind,source={directory / 'nginx_upstream.py'},target={UPSTREAM_SCRIPT},readonly",
        prefix + "-fake-llm",
        UPSTREAM_SCRIPT,
    )


def start_proxy(network: str, directory: Path) -> str:
    image: str
    substitution: str
    image, substitution = frontend_image_settings()
    name: str = network + "-nginx"
    docker(
        "run",
        "-d",
        "--name",
        name,
        "--network",
        network,
        "--user",
        "101:101",
        "--publish",
        "127.0.0.1::8080",
        "--tmpfs",
        NGINX_DIRECTORY + ":uid=101,gid=101,mode=0755",
        "--env",
        "NGINX_ENVSUBST_OUTPUT_DIR=" + NGINX_DIRECTORY,
        "--env",
        "NGINX_ENVSUBST_FILTER=" + substitution,
        "--env",
        "API_PROXY_READ_TIMEOUT=1s",
        "--env",
        "BACKEND_PORT=8000",
        "--env",
        "FRONTEND_PORT=8080",
        "--mount",
        f"type=bind,source={directory / 'nginx.conf'},target=/etc/nginx/templates/nginx.conf.template,readonly",
        "--mount",
        f"type=bind,source={directory / 'container-defaults.envsh'},target=/docker-entrypoint.d/15-app-defaults.envsh,readonly",
        image,
        "nginx",
        "-c",
        NGINX_CONFIG,
        "-g",
        "daemon off;",
    )
    address: str = docker("port", name, "8080/tcp").strip()
    if not re.fullmatch(r"127\.0\.0\.1:\d+", address):
        raise RuntimeError("Nginx test port must be published on loopback")
    return "http://" + address


def wait_until_ready(proxy: NginxProxy) -> None:
    with httpx.Client(base_url=proxy.base_url, trust_env=False, timeout=1) as client:
        _attempt: int
        for _attempt in range(100):
            try:
                if client.get("/api/ready").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
    raise RuntimeError("Nginx did not become ready: " + docker("logs", proxy.container))


@contextmanager
def nginx_proxy(directory: Path) -> Iterator[NginxProxy]:
    network: str = "saa-nginx-test-" + uuid4().hex[:12]
    stage_inputs(directory)
    docker("network", "create", network)
    try:
        start_upstream(network, directory)
        proxy: NginxProxy = NginxProxy(network + "-nginx", start_proxy(network, directory))
        wait_until_ready(proxy)
        yield proxy
    finally:
        docker("rm", "-f", network + "-nginx", network + "-backend", check=False)
        docker("network", "rm", network, check=False)

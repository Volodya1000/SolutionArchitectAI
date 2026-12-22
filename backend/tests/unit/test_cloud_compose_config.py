"""Compose interpolation/merge checks: no daemon, containers or external API."""

import os
import shutil
import subprocess  # nosec B404
from pathlib import Path
from typing import Final

import pytest
from pydantic import BaseModel

ROOT: Final[Path] = Path(__file__).resolve().parents[3]


class Mount(BaseModel):
    type: str
    source: str
    target: str
    read_only: bool = False


class PublishedPort(BaseModel):
    target: int
    published: str
    host_ip: str


class ComposeService(BaseModel):
    image: str
    environment: dict[str, str | None] = {}
    volumes: list[Mount] = []
    ports: list[PublishedPort] = []


class NamedResource(BaseModel):
    name: str


class ComposeConfig(BaseModel):
    name: str
    services: dict[str, ComposeService]
    volumes: dict[str, NamedResource]
    networks: dict[str, NamedResource]


def compose_config(project: str, *, cloud: bool) -> ComposeConfig:
    docker: str | None = shutil.which("docker")
    if docker is None:
        pytest.skip("Docker CLI is required for Compose interpolation, daemon is unused")
    environment: dict[str, str] = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("SAA_", "COMPOSE_", "QUALITY_", "CLOUD_COMPOSE_"))
    }
    environment.update(
        {
            "COMPOSE_PROJECT_NAME": "lower-priority-project",
            "SAA_LLM__INPUT_LIMIT": "32768",
            "SAA_LLM__SHARED_CONTEXT": "false",
            "COMPOSE_BACKEND_PORT": "19000",
            "COMPOSE_FRONTEND_PORT": "19080",
            "COMPOSE_FAKE_LLM_PORT": "19001",
            "COMPOSE_POSTGRES_PORT": "16433",
            "CLOUD_COMPOSE_HTTP_PROXY": "http://127.0.0.2:8080",
            "CLOUD_COMPOSE_HTTPS_PROXY": "http://127.0.0.2:8080",
            "CLOUD_COMPOSE_NO_PROXY": "backend,postgres",
            "CLOUD_COMPOSE_CA_FILE": "/unused-test-ca.pem",
            "CLOUD_COMPOSE_CONFIG_DIR": str(ROOT / ".build" / "cloud-config"),
        }
    )
    files: list[str] = ["-f", str(ROOT / "docker-compose.yml")]
    if cloud:
        files.extend(["-f", str(ROOT / "docker-compose.cloud.yml")])
    result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603
        [docker, "compose", *files, "-p", project, "config", "--format", "json"],
        cwd=ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return ComposeConfig.model_validate_json(result.stdout)


@pytest.mark.parametrize("cloud", [False, True])
def test_project_option_isolates_images_volumes_networks_and_ports(cloud: bool) -> None:
    first: ComposeConfig = compose_config("cloud-review-a", cloud=cloud)
    second: ComposeConfig = compose_config("cloud-review-b", cloud=cloud)
    assert first.name == "cloud-review-a"
    assert second.name == "cloud-review-b"
    service: str
    for service in ("backend", "migrate", "frontend", "fake-llm"):
        suffix: str = "backend" if service == "migrate" else service
        assert first.services[service].image == f"cloud-review-a-{suffix}"
        assert second.services[service].image == f"cloud-review-b-{suffix}"
    assert {volume.name for volume in first.volumes.values()} == {
        "cloud-review-a_postgres-data",
        "cloud-review-a_git-data",
        "cloud-review-a_file-data",
        "cloud-review-a_provider-data",
        "cloud-review-a_provider-keys",
    }
    assert {volume.name for volume in second.volumes.values()} == {
        "cloud-review-b_postgres-data",
        "cloud-review-b_git-data",
        "cloud-review-b_file-data",
        "cloud-review-b_provider-data",
        "cloud-review-b_provider-keys",
    }
    assert first.networks["default"].name == "cloud-review-a_default"
    assert second.networks["default"].name == "cloud-review-b_default"
    assert first.services["backend"].ports == [
        PublishedPort(target=8000, published="19000", host_ip="127.0.0.1")
    ]
    assert first.services["frontend"].ports == [
        PublishedPort(target=8080, published="19080", host_ip="127.0.0.1")
    ]
    assert first.services["fake-llm"].ports == [
        PublishedPort(target=8000, published="19001", host_ip="127.0.0.1")
    ]
    assert first.services["postgres"].ports == [
        PublishedPort(target=5432, published="16433", host_ip="127.0.0.1")
    ]


def test_cloud_overlay_replaces_source_mount_and_preserves_data_volumes() -> None:
    config: ComposeConfig = compose_config("cloud-review-a", cloud=True)
    provider_mounts: list[Mount] = [
        Mount(type="volume", source="provider-keys", target="/data/provider-keys"),
        Mount(type="volume", source="provider-data", target="/data/providers"),
    ]
    service: str
    for service in ("backend", "migrate"):
        assert config.services[service].environment["SAA_LLM__TRUST_ENV"] == "true"
        assert sorted(config.services[service].volumes, key=lambda mount: mount.target) == [
            Mount(
                type="bind",
                source=str(ROOT / ".build" / "cloud-config"),
                target="/app/config",
                read_only=True,
            ),
            Mount(type="volume", source="file-data", target="/data/files"),
            Mount(type="volume", source="git-data", target="/data/git"),
            *(provider_mounts if service == "backend" else []),
            Mount(
                type="bind",
                source="/unused-test-ca.pem",
                target="/run/cloud-ca.pem",
                read_only=True,
            ),
        ]


@pytest.mark.parametrize("cloud", [False, True])
def test_independent_input_limit_reaches_backend(cloud: bool) -> None:
    config: ComposeConfig = compose_config("pilot-profile", cloud=cloud)
    environment: dict[str, str | None] = config.services["backend"].environment
    assert environment["SAA_LLM__INPUT_LIMIT"] == "32768"
    assert environment["SAA_LLM__SHARED_CONTEXT"] == "false"

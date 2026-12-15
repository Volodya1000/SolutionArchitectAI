"""Run acceptance checks without touching the developer's Compose project or model."""

import hashlib
import os
import re
import shutil
import subprocess  # nosec B404
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from uuid import uuid4

CONTAINER_HOST: Final[str] = "0.0.0.0"  # nosec B104

PORT_VARIABLES: Final[tuple[str, ...]] = (
    "COMPOSE_BACKEND_PORT",
    "COMPOSE_FRONTEND_PORT",
    "COMPOSE_POSTGRES_PORT",
    "COMPOSE_FAKE_LLM_PORT",
    "COMPOSE_PLANTUML_PORT",
)


@dataclass(frozen=True)
class RuntimeEnvironment:
    backend: dict[str, str]
    browser: dict[str, str]


def runtime_environment(original: Mapping[str, str]) -> dict[str, str]:
    result: dict[str, str] = {
        key: value for key, value in original.items() if not key.startswith(("SAA_", "COMPOSE_"))
    }
    result.update(
        {
            "SAA_LLM__BASE_URL": "http://fake-llm:8000/v1",
            "SAA_LLM__MODEL": "fake-chat",
            "SAA_LLM__CONNECTION_MODE": "fake",
            # Review snapshots include accepted decisions and their audit. Keep the
            # isolated fake fixture large enough while production budgets stay intact.
            "SAA_LLM__CONTEXT_WINDOW": "32768",
            "SAA_LLM__API_KEY": "local-no-external-key",
            "SAA_DATABASE__CREDENTIALS__PASSWORD": uuid4().hex,
            "SAA_SERVER__HOST": CONTAINER_HOST,
            "SAA_SERVER__PORT": "8000",
            "COMPOSE_BIND_HOST": "127.0.0.1",
            "COMPOSE_FRONTEND_LISTEN_PORT": "8080",
            "PYTHONUTF8": "1",
        }
    )
    name: str
    for name in PORT_VARIABLES:
        result[name] = "0"
    return result


def compose_command(root: Path, project: str) -> list[str]:
    if re.fullmatch(r"saa-quality-[a-z0-9-]+", project) is None:
        raise ValueError("Quality cleanup requires an isolated project name")
    return [
        "docker",
        "compose",
        "--project-name",
        project,
        "--env-file",
        str(root / ".env.quality"),
        "--file",
        str(root / "docker-compose.yml"),
        "--file",
        str(root / "docker-compose.quality.yml"),
    ]


def compose(
    root: Path,
    command: Sequence[str],
    env: Mapping[str, str],
    *,
    capture: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        command,
        cwd=root,
        env=env,
        check=check,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        timeout=900,
    )


def published_port(
    root: Path, command: list[str], env: Mapping[str, str], service: str, port: int
) -> str:
    result: subprocess.CompletedProcess[str] = compose(
        root,
        [*command, "port", service, str(port)],
        env,
        capture=True,
    )
    address: str = result.stdout.strip()
    host: str
    published: str
    host, published = address.rsplit(":", 1)
    if host != "127.0.0.1" or not published.isdecimal():
        raise ValueError("Quality service must publish a loopback port")
    return published


def service_environments(
    root: Path,
    command: list[str],
    env: dict[str, str],
    directory: Path,
    project: str,
    *,
    integration_only: bool = False,
) -> RuntimeEnvironment:
    config_root: Path = directory / "config-root"
    (config_root / "config").mkdir(parents=True)
    shutil.copyfile(root / "config/app.yaml", config_root / "config/app.yaml")
    plantuml_url: str = "http://127.0.0.1:" + published_port(root, command, env, "plantuml", 8080)
    backend: dict[str, str] = dict(env)
    backend.update(
        {
            "SAA_MODE": "test",
            "SAA_CONFIG_ROOT": str(config_root),
            "SAA_DATABASE__HOST": "127.0.0.1",
            "SAA_DATABASE__PORT": published_port(root, command, env, "postgres", 5432),
            "SAA_DATABASE__DATABASE": "solution_architect_test",
            "SAA_LLM__BASE_URL": "http://127.0.0.1:"
            + published_port(root, command, env, "fake-llm", 8000)
            + "/v1",
            "SAA_GIT__ROOT": str(directory / "git"),
            "SAA_STORAGE__ROOT": str(directory / "files"),
            "SAA_PLANTUML__BASE_URL": plantuml_url,
            "PLANTUML_TEST_URL": plantuml_url,
        }
    )
    (directory / "git").mkdir()
    (directory / "files").mkdir()
    browser: dict[str, str] = dict(env)
    browser["STAGE5_DISPOSABLE_RUNTIME"] = "1"
    browser["STAGE11_SYNTHETIC_WORKFLOW"] = "1"
    browser["SAA_TEST_LLM_URL"] = backend["SAA_LLM__BASE_URL"].removesuffix("/v1")
    if not integration_only:
        browser["SAA_APP_URL"] = "http://127.0.0.1:" + published_port(
            root, command, env, "frontend", 8080
        )

    browser["SAA_QUALITY_PROJECT"] = project
    return RuntimeEnvironment(backend=backend, browser=browser)


def reusable_project(root: Path) -> str:
    identity: str = hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:16]
    return f"saa-quality-{identity}-integration"


@contextmanager
def runtime_lease(root: Path, *, reuse: bool) -> Iterator[tuple[str, Path, dict[str, str]]]:
    project: str = reusable_project(root) if reuse else f"saa-quality-{uuid4().hex[:12]}"
    state: Path = root / ".build" / "quality" / project
    state.mkdir(parents=True, exist_ok=True)
    lock: Path = state / "active.lock"
    if reuse:
        acquire_lock(lock)
    try:
        env: dict[str, str] = runtime_environment(os.environ)
        env.setdefault("QUALITY_IMAGE_PREFIX", reusable_project(root).removesuffix("-integration"))
        if reuse:
            retain_credentials(state, env)
        directory: Path = state / uuid4().hex[:12]
        directory.mkdir()
        yield project, directory, env
    finally:
        if reuse:
            lock.rmdir()


def acquire_lock(lock: Path) -> None:
    try:
        lock.mkdir()
    except FileExistsError:
        raise RuntimeError(f"Reusable integration runtime is busy; inspect {lock}") from None


def retain_credentials(state: Path, env: dict[str, str]) -> None:
    password: Path = state / "postgres-password"
    if not password.exists():
        password.write_text(env["SAA_DATABASE__CREDENTIALS__PASSWORD"], encoding="utf-8")
        password.chmod(0o600)
    env["SAA_DATABASE__CREDENTIALS__PASSWORD"] = password.read_text(encoding="utf-8")


def ensure_test_template(root: Path, command: list[str], env: dict[str, str]) -> None:
    arguments: list[str] = [*command, "exec", "-T", "postgres"]
    compose(
        root,
        [
            *arguments,
            "dropdb",
            "-U",
            "solution_architect",
            "--if-exists",
            "solution_architect_test",
        ],
        env,
    )
    compose(
        root, [*arguments, "createdb", "-U", "solution_architect", "solution_architect_test"], env
    )


@contextmanager
def isolated_runtime(
    root: Path, *, integration_only: bool = False, reuse: bool = False
) -> Iterator[RuntimeEnvironment]:
    if reuse and not integration_only:
        raise ValueError("Only the dedicated integration runtime supports reuse")
    with runtime_lease(root, reuse=reuse) as (project, directory, env):
        command: list[str] = compose_command(root, project)
        try:
            start_runtime(root, command, env, integration_only=integration_only)
            yield service_environments(
                root, command, env, directory, project, integration_only=integration_only
            )
        finally:
            cleanup_runtime(
                root, command, env, directory, failed=sys.exc_info()[0] is not None, keep=reuse
            )


def start_runtime(
    root: Path, command: list[str], env: dict[str, str], *, integration_only: bool
) -> None:
    compose(root, [*command, "config", "--quiet"], env)
    build: str = "--no-build" if env.get("QUALITY_IMAGES_READY") == "1" else "--build"
    services: list[str] = ["postgres", "fake-llm", "plantuml"] if integration_only else []
    compose(
        root,
        [*command, "up", "-d", build, "--wait", "--wait-timeout", "180", *services],
        env,
    )
    ensure_test_template(root, command, env)
    if not integration_only:
        compose(
            root,
            [
                *command,
                "exec",
                "-T",
                "-w",
                "/app",
                "backend",
                "python",
                "-m",
                "tools.diagram_demo",
                "prepare",
            ],
            env,
        )


def stop_reused_runtime(root: Path) -> None:
    with runtime_lease(root, reuse=True) as (project, directory, env):
        cleanup_runtime(root, compose_command(root, project), env, directory, failed=False)


def cleanup_runtime(
    root: Path,
    command: list[str],
    env: dict[str, str],
    directory: Path,
    *,
    failed: bool,
    keep: bool = False,
) -> None:
    logs: subprocess.CompletedProcess[str] = compose(
        root, [*command, "logs", "--no-color"], env, capture=True, check=False
    )
    (directory / "compose.log").write_text(logs.stdout + logs.stderr, encoding="utf-8")
    if keep:
        return
    cleanup: subprocess.CompletedProcess[str] = compose(
        root,
        [*command, "down", "--volumes", "--remove-orphans"],
        env,
        check=False,
    )
    if cleanup.returncode and not failed:
        raise RuntimeError("Quality project cleanup failed; see compose.log")

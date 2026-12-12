"""Opt-in Compose launcher for a VM with an HTTPS proxy and a session CA."""

import os
import shutil
import socket
import stat
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Final
from urllib.parse import SplitResult, urlsplit, urlunsplit
from uuid import uuid4

from solution_architect_ai.config.settings import Settings
from solution_architect_ai.config.sources import read_yaml, validate_keys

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


def parse_proxy(value: str) -> tuple[SplitResult, str]:
    message: str = "Cloud launcher requires a valid IPv4 http:// CONNECT proxy URL"
    try:
        parsed: SplitResult = urlsplit(value)
        port: int | None = parsed.port
    except ValueError:
        raise ValueError(message) from None
    hostname: str | None = parsed.hostname
    if hostname is None:
        raise ValueError(message)
    whitespace: bool = any(character.isspace() for character in value)
    if any(
        (
            parsed.scheme != "http",
            ":" in hostname,
            port == 0,
            parsed.path not in {"", "/"},
            bool(parsed.query),
            bool(parsed.fragment),
            whitespace,
        )
    ):
        raise ValueError(message)
    return parsed, hostname


def proxy_address(value: str) -> str:
    parsed: SplitResult
    hostname: str
    parsed, hostname = parse_proxy(value)
    # The outer VM's proxy hostname need not exist in Docker's DNS namespace.
    try:
        address: str = socket.gethostbyname(hostname)
    except OSError:
        raise ValueError("Cloud proxy DNS resolution failed") from None
    credentials: str = parsed.netloc.rpartition("@")[0]
    authority: str = (credentials + "@" if credentials else "") + address
    if parsed.port is not None:
        authority += f":{parsed.port}"
    return urlunsplit(parsed._replace(netloc=authority))


def cloud_environment(original: Mapping[str, str]) -> dict[str, str]:
    result: dict[str, str] = dict(original)
    ca: Path = Path(
        original.get("CLOUD_COMPOSE_CA_FILE")
        or original.get("CODEX_PROXY_CERT")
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
    return result


@contextmanager
def directory(parent: int, name: str, mode: int = 0o700) -> Iterator[int]:
    created: bool = False
    try:
        os.mkdir(name, mode=mode, dir_fd=parent)
        created = True
    except FileExistsError:
        pass
    descriptor: int = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        if created:
            os.fchmod(descriptor, mode)
        yield descriptor
    finally:
        os.close(descriptor)


def prepare_config(root: Path) -> Path:
    # Read through no-follow directory/file descriptors; never chmod a source.
    config: int = os.open(root / "config", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        descriptor: int = os.open(
            "app.yaml", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=config
        )
        with os.fdopen(descriptor, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError("Cloud config/app.yaml must be a regular file")
            content: bytes = source.read()
    finally:
        os.close(config)
    # Validate an immutable private snapshot with the backend's YAML rules.
    # No environment credentials or unrelated files are copied to the snapshot.
    with tempfile.TemporaryDirectory(prefix="saa-config-") as temporary:
        app: Path = Path(temporary) / "app.yaml"
        app.write_bytes(content)
        data: dict[str, object] = read_yaml(app)
        validate_keys(data, Settings)
        Settings.model_validate({**data, "config_root": root})
    root_descriptor: int = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        with (
            directory(root_descriptor, ".build") as build,
            directory(build, "cloud-config", 0o755) as staged,
        ):
            if os.fstat(staged).st_mode & 0o555 != 0o555:
                raise ValueError("Cloud snapshot directory must be readable by the container")
            name: str = f".app-{uuid4().hex}"
            try:
                descriptor = os.open(
                    name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=staged
                )
                with os.fdopen(descriptor, "wb") as destination:
                    destination.write(content)
                    destination.flush()
                    os.fchmod(destination.fileno(), 0o644)
                os.replace(name, "app.yaml", src_dir_fd=staged, dst_dir_fd=staged)
            finally:
                with suppress(FileNotFoundError):
                    os.unlink(name, dir_fd=staged)
    finally:
        os.close(root_descriptor)
    return root / ".build" / "cloud-config"


def config_snapshot(root: Path) -> Path:
    try:
        return prepare_config(root)
    except FileNotFoundError:
        raise ValueError("Cloud config/app.yaml or its directory is missing") from None
    except (ValueError, OSError):
        raise ValueError(
            "Cannot prepare valid non-secret config/app.yaml; check YAML, file permissions and symlinks"
        ) from None


def compose(root: Path, arguments: Sequence[str], environment: Mapping[str, str]) -> int:
    docker: str | None = shutil.which("docker")
    if docker is None:
        raise ValueError("Docker CLI is required")
    try:
        return subprocess.run(  # nosec B603
            [docker, "compose", *arguments], cwd=root, env=environment, check=False
        ).returncode
    except (ValueError, OSError):
        raise ValueError("Docker CLI execution failed") from None


def launch_application(
    root: Path, arguments: Sequence[str], environment: Mapping[str, str], files: Sequence[str]
) -> int:
    prepared: dict[str, str] = dict(environment)
    prepared["COMPOSE_FILE"] = os.pathsep.join(files[1::2])
    prepared["SAA_CLOUD_LAUNCHER_READY"] = "1"
    bash: str | None = shutil.which("bash")
    if bash is None:
        raise ValueError("The application launcher requires Bash")
    return subprocess.run(  # nosec B603 - fixed local launcher and argv, no shell.
        [bash, str(root / "start.sh"), *arguments], cwd=root, env=prepared, check=False
    ).returncode


def launch_arguments(arguments: Sequence[str] | None) -> tuple[bool, bool, list[str]]:
    args: list[str] = list(sys.argv[1:] if arguments is None else arguments)
    transport: bool = args[:1] == ["--transport"]
    if transport:
        args.pop(0)
    launcher: bool = args[:1] == ["--launcher"]
    if launcher:
        args.pop(0)
    return transport, launcher, args


def main(arguments: Sequence[str] | None = None) -> int:
    transport: bool
    launcher: bool
    args: list[str]
    transport, launcher, args = launch_arguments(arguments)
    if not args and not launcher:
        print(
            "Usage: python -m tools.cloud_compose [--transport] [Compose options] COMMAND [ARGS...]"
        )
        return 2
    root: Path = Path(__file__).resolve().parents[1]
    try:
        environment: dict[str, str] = dict(os.environ)
        files: list[str] = ["-f", str(root / "docker-compose.yml")]
        if transport:
            environment = cloud_environment(environment)
            environment["CLOUD_COMPOSE_CONFIG_DIR"] = str(config_snapshot(root))
            files.extend(["-f", str(root / "docker-compose.cloud.yml")])
        if launcher:
            return launch_application(root, args, environment, files)
        return compose(root, [*files, *args], environment)
    except ValueError as error:
        # Only controlled messages reach here; external errors are translated above.
        print(f"Cloud setup failed: {error}", file=sys.stderr)
        return 2
    except OSError:
        print(
            "Cloud setup failed: cannot launch Docker or prepare proxy DNS, CA bundle or config/app.yaml. Check that the configuration exists and paths are regular files/directories, not symlinks.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

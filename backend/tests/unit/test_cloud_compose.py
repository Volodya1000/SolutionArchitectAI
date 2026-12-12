import json
import os
import sys
from pathlib import Path
from subprocess import CompletedProcess  # nosec B404 - Result typing for the launcher double.

import pytest

from tools import cloud_compose
from tools.cloud_compose import cloud_environment, prepare_config, proxy_address


def configuration(root: Path, content: str = "llm: {}") -> Path:
    config: Path = root / "config"
    config.mkdir(mode=0o700)
    app: Path = config / "app.yaml"
    app.write_text(content)
    app.chmod(0o600)
    return app


def proxy_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    def resolve(_host: str) -> str:
        return "127.0.0.2"

    monkeypatch.setattr("tools.cloud_compose.socket.gethostbyname", resolve)
    ca: Path = tmp_path / "ca.pem"
    ca.write_text("test-only")
    ca.chmod(0o644)
    return {
        "HTTP_PROXY": "http://proxy.test:8080",
        "HTTPS_PROXY": "http://proxy.test:8081",
        "SSL_CERT_FILE": str(ca),
    }


@pytest.mark.parametrize(
    "value",
    [
        "",
        "https://proxy:443",
        "socks5://proxy:80",
        "http://",
        "http://proxy:bad",
        "http://proxy:0",
        "http://proxy:65536",
        "http://proxy/path",
        "http://proxy?key=secret",
        "http://proxy/#secret",
        "http://[::1]:80",
    ],
)
def test_proxy_rejects_invalid_or_unsupported_urls(value: str) -> None:
    with pytest.raises(ValueError, match="CONNECT proxy"):
        proxy_address(value)


def test_proxy_preserves_encoded_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    def resolve(_host: str) -> str:
        return "127.0.0.2"

    monkeypatch.setattr("tools.cloud_compose.socket.gethostbyname", resolve)
    assert (
        proxy_address("http://user:p%40ss@proxy.test:8080") == "http://user:p%40ss@127.0.0.2:8080"
    )


def test_cloud_environment_preserves_overrides_and_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original: dict[str, str] = {
        **proxy_environment(tmp_path, monkeypatch),
        "NO_PROXY": "custom.local",
        "no_proxy": "another.local",
        "SAA_LLM__API_KEY": "placeholder-test-only",
        "COMPOSE_PROJECT_NAME": "task-b",
        "COMPOSE_BACKEND_PORT": "19000",
        "COMPOSE_FRONTEND_PORT": "19080",
        "COMPOSE_FAKE_LLM_PORT": "19001",
        "COMPOSE_POSTGRES_PORT": "16433",
    }
    result: dict[str, str] = cloud_environment(original)
    assert all(result[key] == value for key, value in original.items())
    assert result["CLOUD_COMPOSE_HTTP_PROXY"] == "http://127.0.0.2:8080"
    assert result["CLOUD_COMPOSE_HTTPS_PROXY"] == "http://127.0.0.2:8081"
    assert set(result["CLOUD_COMPOSE_NO_PROXY"].split(",")) >= {
        "custom.local",
        "another.local",
        "localhost",
        "127.0.0.1",
        "::1",
        "backend",
        "postgres",
        "fake-llm",
        "plantuml",
        "frontend",
        "host.docker.internal",
    }
    assert "CLOUD_COMPOSE_NO_PROXY" not in original


@pytest.mark.parametrize("name", ["HTTP_PROXY", "HTTPS_PROXY"])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_cloud_environment_requires_both_proxies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
) -> None:
    original: dict[str, str] = proxy_environment(tmp_path, monkeypatch)
    original.pop(name)
    if value is not None:
        original[name] = value
    with pytest.raises(ValueError, match="CONNECT proxy"):
        cloud_environment(original)


def test_cloud_environment_rejects_missing_ca(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="CA bundle"):
        cloud_environment({"SSL_CERT_FILE": str(tmp_path / "absent.pem")})


def test_cloud_environment_rejects_private_ca(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original: dict[str, str] = proxy_environment(tmp_path, monkeypatch)
    ca: Path = Path(original["SSL_CERT_FILE"])
    ca.chmod(0o600)
    with pytest.raises(ValueError, match="readable by the container"):
        cloud_environment(original)
    assert ca.stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(os.name == "nt", reason="Cloud runtime uses Linux permissions")
def test_config_snapshot_preserves_private_source_and_other_files(tmp_path: Path) -> None:
    app: Path = configuration(tmp_path)
    key: Path = tmp_path / "config" / "private.key"
    key.write_text("private-test-only")
    key.chmod(0o600)
    prepare_config(tmp_path)
    assert app.stat().st_mode & 0o777 == 0o600
    assert app.parent.stat().st_mode & 0o777 == 0o700
    assert key.stat().st_mode & 0o777 == 0o600
    staged: Path = tmp_path / ".build" / "cloud-config" / "app.yaml"
    assert staged.read_text() == app.read_text()
    assert staged.stat().st_mode & 0o777 == 0o644
    assert list(staged.parent.iterdir()) == [staged]


@pytest.mark.parametrize(
    "content",
    [
        "llm:\n  api_key: mistakenly-pasted-test-key",
        "database:\n  credentials:\n    password: test-password",
        "unknown: 1",
        "llm: {model: a, model: b}",
        "invalid: [",
    ],
)
def test_invalid_yaml_never_exposes_source(tmp_path: Path, content: str) -> None:
    app: Path = configuration(tmp_path, content)
    with pytest.raises(ValueError, match=r"YAML|configuration field"):
        prepare_config(tmp_path)
    assert app.stat().st_mode & 0o777 == 0o600
    assert app.parent.stat().st_mode & 0o777 == 0o700
    assert not (tmp_path / ".build" / "cloud-config" / "app.yaml").exists()


@pytest.mark.parametrize(
    "content",
    [
        "llm: {base_url: 'https://user:password@example.com/v1'}",
        "llm: {base_url: 'https://example.com/v1?token=secret'}",
        "llm: {base_url: 'https://example.com/v1#secret'}",
        "llm: {output_limit: 4096, context_window: 4096}",
        "llm: {retry: {request_timeout_seconds: 200, deadline_seconds: 100}}",
        "server: {port: 70000}",
    ],
)
def test_invalid_yaml_values_preserve_previous_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str
) -> None:
    app: Path = configuration(tmp_path)
    staged: Path = prepare_config(tmp_path) / "app.yaml"
    previous: bytes = staged.read_bytes()
    monkeypatch.setenv("SAA_LLM__BASE_URL", "https://valid.example.com/v1")
    monkeypatch.setenv("SAA_SERVER__PORT", "8000")
    app.write_text(content)

    with pytest.raises(ValueError, match="validation error"):
        prepare_config(tmp_path)

    assert staged.read_bytes() == previous
    assert app.stat().st_mode & 0o777 == 0o600
    assert app.parent.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("name", ["config", "app.yaml", ".build", "cloud-config"])
def test_preparation_rejects_symlinks_without_touching_target(tmp_path: Path, name: str) -> None:
    app: Path = configuration(tmp_path)
    target: Path = tmp_path / "private-target"
    target.mkdir(mode=0o700)
    private: Path = target / "app.yaml"
    private.write_text("llm: {}")
    private.chmod(0o600)
    link: Path
    if name == "config":
        app.unlink()
        app.parent.rmdir()
        link = app.parent
    elif name == "app.yaml":
        app.unlink()
        link = app
    elif name == ".build":
        link = tmp_path / ".build"
    else:
        (tmp_path / ".build").mkdir()
        link = tmp_path / ".build" / "cloud-config"
    link.symlink_to(private if name == "app.yaml" else target)
    with pytest.raises((ValueError, OSError)):
        prepare_config(tmp_path)
    assert private.stat().st_mode & 0o777 == 0o600
    assert target.stat().st_mode & 0o777 == 0o700
    assert private.read_text() == "llm: {}"


@pytest.mark.parametrize("failure", ["missing", "blocked-destination"])
def test_preparation_errors_preserve_source_permissions(tmp_path: Path, failure: str) -> None:
    app: Path = configuration(tmp_path)
    if failure == "missing":
        app.unlink()
    else:
        (tmp_path / ".build").write_text("not a directory")
    with pytest.raises((ValueError, OSError)):
        prepare_config(tmp_path)
    assert app.parent.stat().st_mode & 0o777 == 0o700
    if app.exists():
        assert app.stat().st_mode & 0o777 == 0o600


def docker_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    executable: Path = tmp_path / "docker"
    record: Path = tmp_path / "invocation.json"
    executable.write_text(
        f"#!{sys.executable}\nimport json, os, pathlib, sys\n"
        f"pathlib.Path({str(record)!r}).write_text(json.dumps({{'args': sys.argv[1:], 'port': os.environ.get('COMPOSE_BACKEND_PORT'), 'project': os.environ.get('COMPOSE_PROJECT_NAME')}}))\n"
        "sys.exit(17)\n"
    )
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(cloud_compose, "__file__", str(tmp_path / "tools" / "cloud_compose.py"))
    monkeypatch.setenv("HTTP_PROXY", "http://user:private@invalid.invalid:broken")
    monkeypatch.setenv("HTTPS_PROXY", "http://invalid.invalid:80")
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    monkeypatch.delenv("SAA_LLM__API_KEY", raising=False)
    monkeypatch.delenv("http_proxy", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)
    return record


@pytest.mark.parametrize("command", ["down", "stop", "ps", "logs"])
def test_management_forwards_arguments_without_external_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    record: Path = docker_cli(tmp_path, monkeypatch)
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "task-b")
    monkeypatch.setenv("COMPOSE_BACKEND_PORT", "19000")
    assert cloud_compose.main(["-p", "task-a", command, "--help"]) == 17
    assert json.loads(record.read_text()) == {
        "args": [
            "compose",
            "-f",
            str(tmp_path / "docker-compose.yml"),
            "-p",
            "task-a",
            command,
            "--help",
        ],
        "port": "19000",
        "project": "task-b",
    }
    assert not (tmp_path / ".build").exists()


def test_docker_execution_failure_is_controlled_and_redacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    docker_cli(tmp_path, monkeypatch)
    (tmp_path / "docker").write_text("#!/missing/interpreter\n")
    assert cloud_compose.main(["ps"]) == 2
    assert "Docker" in capsys.readouterr().err


def test_missing_docker_and_arguments_are_controlled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert cloud_compose.main([]) == 2
    assert cloud_compose.main(["ps"]) == 2


def test_transport_prepares_overlay_and_private_config_before_compose(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record: Path = docker_cli(tmp_path, monkeypatch)
    original: dict[str, str] = proxy_environment(tmp_path, monkeypatch)
    name: str
    value: str
    for name, value in original.items():
        monkeypatch.setenv(name, value)
    app: Path = configuration(tmp_path)
    assert cloud_compose.main(["--transport", "-p", "task-a", "up", "-d", "--wait"]) == 17
    assert json.loads(record.read_text())["args"] == [
        "compose",
        "-f",
        str(tmp_path / "docker-compose.yml"),
        "-f",
        str(tmp_path / "docker-compose.cloud.yml"),
        "-p",
        "task-a",
        "up",
        "-d",
        "--wait",
    ]
    assert app.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("failure", ["dns", "missing-config", "secret-config", "proxy-url"])
def test_transport_fails_before_compose_with_safe_specific_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: str,
) -> None:
    record: Path = docker_cli(tmp_path, monkeypatch)
    original: dict[str, str] = proxy_environment(tmp_path, monkeypatch)
    name: str
    value: str
    for name, value in original.items():
        monkeypatch.setenv(name, value)
    expected: str = "config/app.yaml"
    if failure == "dns":

        def resolve(_host: str) -> str:
            raise OSError("private-user:private-pass@proxy")

        monkeypatch.setattr("tools.cloud_compose.socket.gethostbyname", resolve)
        expected = "DNS"
    elif failure == "proxy-url":
        monkeypatch.setenv("HTTP_PROXY", "http://private-user:private-pass@proxy:bad")
        expected = "CONNECT proxy"
    elif failure == "secret-config":
        configuration(tmp_path, "llm: {api_key: private-api-key}")
    assert cloud_compose.main(["--transport", "up", "-d"]) == 2
    error: str = capsys.readouterr().err
    assert expected in error
    assert "private-" not in error
    assert not record.exists()


def test_failed_publication_leaves_previous_snapshot_and_source_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app: Path = configuration(tmp_path)
    snapshot: Path = prepare_config(tmp_path) / "app.yaml"
    app.write_text("llm: {model: changed}")

    def fail_replace(_source: str, _destination: str, *, src_dir_fd: int, dst_dir_fd: int) -> None:
        assert src_dir_fd == dst_dir_fd
        raise OSError("disk failure")

    monkeypatch.setattr("tools.cloud_compose.os.replace", fail_replace)
    with pytest.raises(OSError, match="disk failure"):
        prepare_config(tmp_path)
    assert snapshot.read_text() == "llm: {}"
    assert list(snapshot.parent.iterdir()) == [snapshot]
    assert app.read_text() == "llm: {model: changed}"
    assert app.stat().st_mode & 0o777 == 0o600
    assert app.parent.stat().st_mode & 0o777 == 0o700


def test_rejected_secret_does_not_replace_previous_snapshot(tmp_path: Path) -> None:
    app: Path = configuration(tmp_path)
    snapshot: Path = prepare_config(tmp_path) / "app.yaml"
    app.write_text("llm: {api_key: mistakenly-pasted-test-key}")
    with pytest.raises(ValueError, match="Secrets are forbidden"):
        prepare_config(tmp_path)
    assert snapshot.read_text() == "llm: {}"
    assert app.stat().st_mode & 0o777 == 0o600
    assert app.parent.stat().st_mode & 0o777 == 0o700


def test_snapshot_is_container_readable_under_private_umask(tmp_path: Path) -> None:
    app: Path = configuration(tmp_path)
    previous: int = os.umask(0o077)
    try:
        snapshot: Path = prepare_config(tmp_path)
    finally:
        os.umask(previous)
    assert snapshot.stat().st_mode & 0o777 == 0o755
    assert (snapshot / "app.yaml").stat().st_mode & 0o777 == 0o644
    assert app.stat().st_mode & 0o777 == 0o600
    assert app.parent.stat().st_mode & 0o777 == 0o700


def test_existing_private_snapshot_directory_is_not_relaxed(tmp_path: Path) -> None:
    configuration(tmp_path)
    build: Path = tmp_path / ".build"
    build.mkdir(mode=0o700)
    snapshot: Path = build / "cloud-config"
    snapshot.mkdir(mode=0o700)
    key: Path = snapshot / "private.key"
    key.write_text("private-test-only")
    key.chmod(0o644)
    with pytest.raises(ValueError, match="snapshot directory"):
        prepare_config(tmp_path)
    assert snapshot.stat().st_mode & 0o777 == 0o700
    assert key.read_text() == "private-test-only"


def test_application_launcher_reuses_prepared_cloud_transport(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[tuple[list[str], dict[str, str]]] = []

    def run(
        arguments: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        check: bool,
    ) -> CompletedProcess[bytes]:
        assert cwd == tmp_path
        assert not check
        observed.append((arguments, env))
        return CompletedProcess(arguments, 0)

    monkeypatch.setattr("tools.cloud_compose.shutil.which", lambda _name: "/bin/bash")
    monkeypatch.setattr("tools.cloud_compose.subprocess.run", run)
    result: int = cloud_compose.launch_application(
        tmp_path,
        ["stop"],
        {"CLOUD_COMPOSE_HTTPS_PROXY": "http://proxy.test:80"},
        ["-f", "docker-compose.yml", "-f", "docker-compose.cloud.yml"],
    )
    assert result == 0
    assert observed == [
        (
            ["/bin/bash", str(tmp_path / "start.sh"), "stop"],
            {
                "CLOUD_COMPOSE_HTTPS_PROXY": "http://proxy.test:80",
                "COMPOSE_FILE": os.pathsep.join(["docker-compose.yml", "docker-compose.cloud.yml"]),
                "SAA_CLOUD_LAUNCHER_READY": "1",
            },
        )
    ]


def test_managed_proxy_certificate_is_selected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original: dict[str, str] = proxy_environment(tmp_path, monkeypatch)
    certificate: Path = tmp_path / "managed-ca.pem"
    certificate.write_text("public-test-ca")
    certificate.chmod(0o644)
    original["CODEX_PROXY_CERT"] = str(certificate)
    assert cloud_environment(original)["CLOUD_COMPOSE_CA_FILE"] == str(certificate)

import os
from pathlib import Path

import pytest

from tools.cloud_compose import cloud_environment, prepare_config_permissions, proxy_address


def test_cloud_launcher_rejects_tls_proxy_before_rewriting_its_hostname(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def resolve(_host: str) -> str:
        return "127.0.0.2"

    monkeypatch.setattr("tools.cloud_compose.socket.gethostbyname", resolve)
    with pytest.raises(ValueError, match="http:// CONNECT proxy"):
        proxy_address("https://proxy.test:443")


def test_cloud_environment_preserves_secrets_and_bypasses_internal_hosts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def resolve(host: str) -> str:
        return {"http.proxy.test": "127.0.0.2", "https.proxy.test": "127.0.0.3"}[host]

    monkeypatch.setattr("tools.cloud_compose.socket.gethostbyname", resolve)
    ca: Path = tmp_path / "ca.pem"
    ca.write_text("test-only")
    ca.chmod(0o644)
    original: dict[str, str] = {
        "HTTP_PROXY": "http://http.proxy.test:8080",
        "HTTPS_PROXY": "http://https.proxy.test:8081",
        "SSL_CERT_FILE": str(ca),
        "NO_PROXY": "custom.local",
        "no_proxy": "another.local",
        "SAA_LLM__API_KEY": "placeholder-test-only",
    }
    result: dict[str, str] = cloud_environment(original)
    assert result["SAA_LLM__API_KEY"] == "placeholder-test-only"
    assert result["CLOUD_COMPOSE_HTTP_PROXY"] == "http://127.0.0.2:8080"
    assert result["CLOUD_COMPOSE_HTTPS_PROXY"] == "http://127.0.0.3:8081"
    assert result["CLOUD_COMPOSE_CA_FILE"] == str(ca)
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


def test_cloud_environment_rejects_missing_ca(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="CA bundle"):
        cloud_environment({"SSL_CERT_FILE": str(tmp_path / "absent.pem")})


@pytest.mark.skipif(os.name == "nt", reason="Cloud runtime uses Linux file permissions")
def test_cloud_environment_rejects_ca_unreadable_by_runtime_user(tmp_path: Path) -> None:
    ca: Path = tmp_path / "ca.pem"
    ca.write_text("test-only")
    ca.chmod(0o600)
    with pytest.raises(ValueError, match="readable by the container"):
        cloud_environment({"SSL_CERT_FILE": str(ca)})


@pytest.mark.skipif(os.name == "nt", reason="Cloud launcher sets POSIX modes on a Linux VM")
def test_config_permissions_do_not_relax_secrets(tmp_path: Path) -> None:
    config: Path = tmp_path / "config"
    config.mkdir(mode=0o700)
    app: Path = config / "app.yaml"
    app.write_text("llm: {}")
    app.chmod(0o600)
    secrets: Path = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    key: Path = secrets / "SAA_LLM__API_KEY"
    key.write_text("test-only")
    key.chmod(0o600)
    prepare_config_permissions(tmp_path)
    assert config.stat().st_mode & 0o777 == 0o755
    assert app.stat().st_mode & 0o777 == 0o644
    assert secrets.stat().st_mode & 0o777 == 0o700
    assert key.stat().st_mode & 0o777 == 0o600

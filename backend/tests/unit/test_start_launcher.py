import os
import shutil
import subprocess  # nosec B404
from pathlib import Path
from typing import Final

import pytest

ROOT: Final[Path] = Path(__file__).resolve().parents[3]
FAKE_PROFILE: Final[str] = (
    "SAA_LLM__BASE_URL=http://fake-llm:8000/v1\n"
    "SAA_LLM__MODEL=fake-chat\n"
    "SAA_LLM__API_KEY=local-no-external-key\n"
    "SAA_LLM__CONNECTION_MODE=fake\n"
)


def launcher(tmp_path: Path, *, docker_available: bool = True) -> Path:
    shutil.copyfile(ROOT / "start.sh", tmp_path / "start.sh")
    scripts: Path = tmp_path / "bin"
    scripts.mkdir()
    docker: Path = scripts / "docker"
    docker.write_text(
        "#!/bin/sh\n"
        + (
            "exit 1\n"
            if not docker_available
            else 'case "$*" in '
            '*"config --environment"*) sed "s/\x27//g" .env;; '
            '*" up "*) echo started > docker-up.txt;; esac\nexit 0\n'
        ),
    )
    docker.chmod(0o700)
    listener: Path = scripts / "ss"
    listener.write_text("#!/bin/sh\necho LISTEN\n")
    listener.chmod(0o700)
    for program in ("env", "sed", "chmod", "mktemp", "mv", "curl", "dirname"):
        target: str | None = shutil.which(program)
        assert target is not None
        (scripts / program).symlink_to(target)
    return scripts


def run_launcher(
    tmp_path: Path, scripts: Path, *arguments: str, input_text: str = ""
) -> subprocess.CompletedProcess[str]:
    environment: dict[str, str] = {
        **os.environ,
        "PATH": str(scripts),
        "SAA_CLOUD_LAUNCHER_READY": "1",
    }
    return subprocess.run(  # nosec B603 B607 - fixed Bash, isolated executable fixtures.
        ["/bin/bash", str(tmp_path / "start.sh"), *arguments],
        cwd=tmp_path,
        env=environment,
        input=input_text,
        text=True,
        capture_output=True,
        check=False,
    )


def test_docker_unavailable_gives_actionable_error(tmp_path: Path) -> None:
    scripts: Path = launcher(tmp_path, docker_available=False)
    result: subprocess.CompletedProcess[str] = run_launcher(tmp_path, scripts)
    assert result.returncode == 1
    assert "Docker недоступен" in result.stderr
    assert not (tmp_path / ".env").exists()


def test_port_conflict_stops_before_compose_up(tmp_path: Path) -> None:
    scripts: Path = launcher(tmp_path)
    (tmp_path / ".env").write_text(FAKE_PROFILE)
    result: subprocess.CompletedProcess[str] = run_launcher(tmp_path, scripts)
    assert result.returncode == 1
    assert "Порт 3000 занят" in result.stderr
    assert "Данные не изменены" in result.stderr


def test_model_reconfiguration_keeps_database_credentials_and_key_private(tmp_path: Path) -> None:
    scripts: Path = launcher(tmp_path)
    config: Path = tmp_path / ".env"
    config.write_text(
        "SAA_DATABASE__CREDENTIALS__PASSWORD='keep-database'\nSAA_LLM__API_KEY='old'\n"
    )
    result: subprocess.CompletedProcess[str] = run_launcher(
        tmp_path,
        scripts,
        "configure",
        input_text="1\nhttps://example.invalid/v1\nmodel-name\nprivate-test-key\n",
    )
    assert result.returncode == 0
    assert "private-test-key" not in result.stdout + result.stderr
    assert config.read_text() == (
        "SAA_DATABASE__CREDENTIALS__PASSWORD='keep-database'\n"
        "SAA_LLM__BASE_URL='https://example.invalid/v1'\n"
        "SAA_LLM__MODEL='model-name'\nSAA_LLM__API_KEY='private-test-key'\n"
        "SAA_LLM__CONNECTION_MODE='external'\n"
    )
    assert config.stat().st_mode & 0o777 == 0o600


def test_gemini_configuration_selects_validated_json_text_and_preserves_other_settings(
    tmp_path: Path,
) -> None:
    scripts: Path = launcher(tmp_path)
    config: Path = tmp_path / ".env"
    config.write_text("SAA_LLM__STRUCTURED_MODE=native_json_schema\nSAA_LLM__OUTPUT_LIMIT=6912\n")
    result: subprocess.CompletedProcess[str] = run_launcher(
        tmp_path,
        scripts,
        "configure",
        input_text=(
            "1\nhttps://generativelanguage.googleapis.com/v1beta/openai/\n"
            "gemini-3.1-flash-lite\nprivate-test-key\n"
        ),
    )
    assert result.returncode == 0
    assert "SAA_LLM__STRUCTURED_MODE=json_text\n" in config.read_text()
    assert "native_json_schema" not in config.read_text()
    assert "SAA_LLM__OUTPUT_LIMIT=6912\n" in config.read_text()
    assert "private-test-key" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("action", "expected_flag"), [("start", "--no-build"), ("update", "--build")]
)
def test_restart_uses_installed_images_and_update_explicitly_builds(
    tmp_path: Path,
    action: str,
    expected_flag: str,
) -> None:
    scripts: Path = launcher(tmp_path)
    (tmp_path / ".env").write_text(FAKE_PROFILE)
    (scripts / "ss").write_text("#!/bin/sh\nexit 0\n")
    (scripts / "curl").unlink()
    (scripts / "curl").write_text("#!/bin/sh\necho '[{\"can_create_tasks\":true}]'\n")
    (scripts / "curl").chmod(0o700)
    (scripts / "docker").write_text(
        '#!/bin/sh\ncase "$*" in '
        '*"config --environment"*) sed "s/\x27//g" .env;; '
        '*" up "*) echo "$*" > docker-up.txt;; esac\nexit 0\n'
    )
    result: subprocess.CompletedProcess[str] = run_launcher(tmp_path, scripts, action)
    assert result.returncode == 0
    assert expected_flag in (tmp_path / "docker-up.txt").read_text().split()
    assert "Готово за" in result.stdout


@pytest.mark.parametrize(
    "profile",
    [
        "",
        "SAA_LLM__MODEL=gemini-3.1-flash-lite\n",
        FAKE_PROFILE.replace("SAA_LLM__CONNECTION_MODE=fake\n", ""),
        FAKE_PROFILE.replace("CONNECTION_MODE=fake", "CONNECTION_MODE=external"),
        FAKE_PROFILE.replace("http://fake-llm:8000/v1", "https://provider.invalid/v1"),
        (
            "SAA_LLM__BASE_URL=https://provider.invalid/v1\n"
            "SAA_LLM__MODEL=real-model\nSAA_LLM__CONNECTION_MODE=external\n"
        ),
        (
            "SAA_LLM__BASE_URL=https://provider.invalid/v1?key=private-test-key\n"
            "SAA_LLM__MODEL=real-model\nSAA_LLM__CONNECTION_MODE=external\n"
            "SAA_LLM__API_KEY=private-test-key\n"
        ),
    ],
)
def test_incomplete_or_inconsistent_profile_stops_before_start(
    tmp_path: Path, profile: str
) -> None:
    scripts: Path = launcher(tmp_path)
    (tmp_path / ".env").write_text(profile)
    (scripts / "ss").write_text("#!/bin/sh\nexit 0\n")
    result: subprocess.CompletedProcess[str] = run_launcher(tmp_path, scripts)
    assert result.returncode == 1
    assert "start.sh configure" in result.stderr
    assert "private-test-key" not in result.stdout + result.stderr
    assert not (tmp_path / "docker-up.txt").exists()
    assert (tmp_path / ".env").read_text() == profile


def test_generic_https_proxy_and_uv_do_not_force_cloud_transport(tmp_path: Path) -> None:
    scripts: Path = launcher(tmp_path, docker_available=False)
    uv: Path = scripts / "uv"
    uv.write_text("#!/bin/sh\necho unexpected-cloud > uv-called.txt\nexit 77\n")
    uv.chmod(0o700)
    environment: dict[str, str] = {
        **os.environ,
        "PATH": str(scripts),
        "SAA_CLOUD_LAUNCHER_READY": "",
        "SAA_CLOUD_TRANSPORT": "",
        "HTTP_PROXY": "",
        "http_proxy": "",
        "HTTPS_PROXY": "http://corporate.test:8080",
    }
    result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603 B607 - isolated local executable fixtures.
        ["/bin/bash", str(tmp_path / "start.sh")],
        cwd=tmp_path,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1
    assert "Docker недоступен" in result.stderr
    assert not (tmp_path / "uv-called.txt").exists()


def test_explicit_cloud_transport_dispatches_the_same_launcher_action(tmp_path: Path) -> None:
    scripts: Path = launcher(tmp_path)
    uv: Path = scripts / "uv"
    uv.write_text('#!/bin/sh\necho "$*" > uv-arguments.txt\nexit 17\n')
    uv.chmod(0o700)
    environment: dict[str, str] = {
        **os.environ,
        "PATH": str(scripts),
        "SAA_CLOUD_LAUNCHER_READY": "",
        "SAA_CLOUD_TRANSPORT": "1",
    }
    result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603 B607 - isolated local executable fixtures.
        ["/bin/bash", str(tmp_path / "start.sh"), "status"],
        cwd=tmp_path,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 17
    assert (
        (tmp_path / "uv-arguments.txt")
        .read_text()
        .strip()
        .endswith("--transport --launcher status")
    )

from pathlib import Path
from subprocess import CompletedProcess  # nosec B404
from unittest.mock import Mock

import pytest

from tools import quality_runtime
from tools.quality_runtime import RuntimeEnvironment, compose_command, runtime_environment


def test_quality_environment_cannot_inherit_the_developers_model_or_published_ports() -> None:
    original: dict[str, str] = {
        "PATH": "tool-path",
        "SAA_LLM__BASE_URL": "http://real-model:1234/v1",
        "SAA_LLM__MODEL": "real-model",
        "SAA_LLM__API_KEY": "must-not-enter-test-runtime",
        "COMPOSE_FRONTEND_PORT": "8080",
        "COMPOSE_PROJECT_NAME": "developer-app",
        "PLAYWRIGHT_CHANNEL": "msedge",
    }
    result: dict[str, str] = runtime_environment(original)
    assert result["SAA_LLM__BASE_URL"] == "http://fake-llm:8000/v1"
    assert result["SAA_LLM__MODEL"] == "fake-chat"
    assert result["SAA_LLM__CONNECTION_MODE"] == "fake"
    assert result["SAA_LLM__CONTEXT_WINDOW"] == "32768"
    assert result["COMPOSE_FRONTEND_PORT"] == "0"
    assert result["COMPOSE_POSTGRES_PORT"] == "0"
    assert "COMPOSE_PROJECT_NAME" not in result
    assert result["SAA_LLM__API_KEY"] == "local-no-external-key"
    assert result["PLAYWRIGHT_CHANNEL"] == "msedge"
    assert result["PATH"] == "tool-path"
    assert original["SAA_LLM__MODEL"] == "real-model"


def test_compose_cleanup_is_always_scoped_and_ignores_the_local_dotenv(tmp_path: Path) -> None:
    command: list[str] = compose_command(tmp_path, "saa-quality-example")
    assert command[:4] == ["docker", "compose", "--project-name", "saa-quality-example"]
    assert command[command.index("--env-file") + 1] == str(tmp_path / ".env.quality")
    assert command[command.index("--file") + 1] == str(tmp_path / "docker-compose.yml")


def test_backend_config_root_only_exposes_the_project_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project: str = "saa-quality-example"
    directory: Path = tmp_path / ".build" / project
    directory.mkdir(parents=True)
    source: Path = tmp_path / "config/app.yaml"
    source.parent.mkdir()
    source.write_bytes(b"llm:\n  output_limit: 192\n")
    (source.parent / "private.yaml").touch()
    (tmp_path / ".env.test").touch()
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets/SAA_LLM__API_KEY").touch()
    monkeypatch.setattr(quality_runtime, "published_port", Mock(return_value="12345"))
    runtime: RuntimeEnvironment = quality_runtime.service_environments(
        tmp_path, compose_command(tmp_path, project), {}, directory, project
    )
    config_root: Path = Path(runtime.backend["SAA_CONFIG_ROOT"])
    assert config_root.is_relative_to(directory)
    assert {path.relative_to(config_root).as_posix() for path in config_root.rglob("*")} == {
        "config",
        "config/app.yaml",
    }
    assert (config_root / "config/app.yaml").read_bytes() == source.read_bytes()


def test_cleanup_preserves_cached_images(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    command: list[str] = compose_command(tmp_path, "saa-quality-example")
    result: CompletedProcess[str] = CompletedProcess(command, 0, stdout="", stderr="")
    docker: Mock = Mock(return_value=result)
    monkeypatch.setattr(quality_runtime, "compose", docker)
    quality_runtime.cleanup_runtime(tmp_path, command, {}, tmp_path, failed=False)
    docker.assert_called_with(
        tmp_path,
        [*command, "down", "--volumes", "--remove-orphans"],
        {},
        check=False,
    )


def test_acceptance_browser_runs_self_preparing_data_flow_regression(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config: Path = tmp_path / "config/app.yaml"
    config.parent.mkdir()
    config.write_text("llm:\n  context_window: 12288\n", encoding="utf-8")
    directory: Path = tmp_path / "runtime"
    directory.mkdir()
    monkeypatch.setattr(quality_runtime, "published_port", Mock(return_value="12345"))
    runtime: RuntimeEnvironment = quality_runtime.service_environments(
        tmp_path,
        compose_command(tmp_path, "saa-quality-data-flows"),
        {},
        directory,
        "saa-quality-data-flows",
    )
    assert runtime.browser["STAGE11_SYNTHETIC_WORKFLOW"] == "1"
    assert "STAGE11_DISPOSABLE_RUNTIME" not in runtime.browser


def test_integration_runtime_starts_only_required_external_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source: Path = tmp_path / "config/app.yaml"
    source.parent.mkdir()
    source.write_text("{}", encoding="utf-8")
    commands: list[list[str]] = []

    def docker(
        _root: Path,
        command: list[str],
        _env: dict[str, str],
        *,
        capture: bool = False,
        check: bool = True,
    ) -> CompletedProcess[str]:
        del capture, check
        commands.append(command)
        if "port" in command:
            assert command[-2] in ("postgres", "fake-llm", "plantuml")
            return CompletedProcess(command, 0, stdout="127.0.0.1:12345", stderr="")
        return CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(quality_runtime, "compose", docker)
    with quality_runtime.isolated_runtime(tmp_path, integration_only=True) as runtime:
        assert runtime.backend["SAA_DATABASE__DATABASE"] == "solution_architect_test"
        assert runtime.backend["SAA_PLANTUML__BASE_URL"] == "http://127.0.0.1:12345"
        assert runtime.backend["PLANTUML_TEST_URL"] == "http://127.0.0.1:12345"
        assert "SAA_APP_URL" not in runtime.browser
    started: list[list[str]] = [command for command in commands if "up" in command]
    assert len(started) == 1
    assert started[0][-3:] == ["postgres", "fake-llm", "plantuml"]


def test_reuse_is_worktree_scoped_and_retains_only_credentials(tmp_path: Path) -> None:
    first_password: str
    first_directory: Path
    with quality_runtime.runtime_lease(tmp_path, reuse=True) as (project, directory, env):
        first_password = env["SAA_DATABASE__CREDENTIALS__PASSWORD"]
        first_directory = directory
        assert project == quality_runtime.reusable_project(tmp_path)
        with (
            pytest.raises(RuntimeError, match="busy"),
            quality_runtime.runtime_lease(tmp_path, reuse=True),
        ):
            pytest.fail("Overlapping runs must not share the migrated template")
        with quality_runtime.runtime_lease(tmp_path / "other-worktree", reuse=True) as other:
            assert other[0] != project
            assert other[2]["SAA_DATABASE__CREDENTIALS__PASSWORD"] != first_password
    with quality_runtime.runtime_lease(tmp_path, reuse=True) as (_project, directory, env):
        assert env["SAA_DATABASE__CREDENTIALS__PASSWORD"] == first_password
        assert directory != first_directory


def test_reused_cleanup_saves_logs_without_removing_containers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command: list[str] = compose_command(tmp_path, "saa-quality-example")
    result: CompletedProcess[str] = CompletedProcess(command, 0, stdout="test logs", stderr="")
    docker: Mock = Mock(return_value=result)
    monkeypatch.setattr(quality_runtime, "compose", docker)
    quality_runtime.cleanup_runtime(tmp_path, command, {}, tmp_path, failed=False, keep=True)
    assert (tmp_path / "compose.log").read_text(encoding="utf-8") == "test logs"
    docker.assert_called_once_with(
        tmp_path, [*command, "logs", "--no-color"], {}, capture=True, check=False
    )


def test_reused_template_is_recreated_before_migrations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands: list[list[str]] = []

    def docker(_root: Path, command: list[str], _env: dict[str, str]) -> CompletedProcess[str]:
        commands.append(command)
        return CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(quality_runtime, "compose", docker)
    quality_runtime.ensure_test_template(tmp_path, ["docker", "compose"], {})
    assert commands == [
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "postgres",
            "dropdb",
            "-U",
            "solution_architect",
            "--if-exists",
            "solution_architect_test",
        ],
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "postgres",
            "createdb",
            "-U",
            "solution_architect",
            "solution_architect_test",
        ],
    ]

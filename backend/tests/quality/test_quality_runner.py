import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest

from tools import quality
from tools.quality_runtime import RuntimeEnvironment


def test_quality_runner_selects_test_mode_and_excludes_real_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SAA_MODE", "production")
    monkeypatch.setenv("SAA_LLM__API_KEY", "private-developer-key")
    environment: dict[str, str] = quality.clean_environment()
    assert environment["SAA_MODE"] == "test"
    assert "SAA_LLM__API_KEY" not in environment


@pytest.fixture(name="commands")
def recorded_commands(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    monkeypatch.delenv("QUALITY_COVERAGE", raising=False)
    monkeypatch.delenv("QUALITY_FULL", raising=False)
    commands: list[list[str]] = []

    def run(
        _title: str, arguments: Sequence[str], _env: Mapping[str, str], *, cwd: Path = quality.ROOT
    ) -> None:
        assert cwd in (quality.ROOT, quality.ROOT / "frontend")
        commands.append(list(arguments))

    monkeypatch.setattr(quality, "pnpm", lambda: "pnpm")
    monkeypatch.setattr(quality, "run", run)
    return commands


def test_unit_command_needs_no_frontend_or_external_runtime(commands: list[list[str]]) -> None:
    quality.backend_unit({})
    assert len(commands) == 1
    assert commands[0][:3] == [quality.PYTHON, "-m", "pytest"]
    assert "backend/tests/unit" in commands[0]
    assert not any("--cov" in argument for argument in commands[0])
    assert "--disable-socket" in commands[0]


def test_frontend_unit_runs_without_backend(commands: list[list[str]]) -> None:
    quality.frontend_unit({})
    assert commands == [["pnpm", "exec", "vitest", "run"]]


def test_setup_does_not_install_hooks_or_browsers(commands: list[list[str]]) -> None:
    quality.setup({})
    assert commands == [
        ["uv", "sync", "--locked", "--project", "backend"],
        ["pnpm", "--dir", "frontend", "install", "--frozen-lockfile"],
        [quality.PYTHON, "-m", "tools.install_quality_tools"],
    ]


def test_fresh_local_browser_installs_chromium(
    commands: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PROGRAMFILES(X86)", raising=False)
    result: dict[str, str] = quality.browser_environment({})
    assert "PLAYWRIGHT_CHANNEL" not in result
    assert commands == [["pnpm", "exec", "playwright", "install", "--with-deps", "chromium"]]


def test_integration_keeps_runner_coverage_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    observed: list[dict[str, str]] = []

    def run(
        _title: str,
        _arguments: Sequence[str],
        env: Mapping[str, str],
        *,
        cwd: Path = quality.ROOT,
    ) -> None:
        del cwd
        observed.append(dict(env))

    @contextmanager
    def runtime(
        _root: Path, *, integration_only: bool, reuse: bool
    ) -> Iterator[RuntimeEnvironment]:
        assert integration_only
        assert not reuse
        yield RuntimeEnvironment(
            backend={"COVERAGE_FILE": "foreign.coverage", "QUALITY_COVERAGE": "0"}, browser={}
        )

    monkeypatch.setattr(quality, "run", run)
    monkeypatch.setattr(quality, "isolated_runtime", runtime)
    expected: str = str(tmp_path / "backend.coverage")
    quality.backend_integration({"COVERAGE_FILE": expected, "QUALITY_COVERAGE": "1"})
    assert len(observed) == 3
    assert all(env["COVERAGE_FILE"] == expected for env in observed)
    assert all(env["QUALITY_COVERAGE"] == "1" for env in observed)


@pytest.fixture(name="integration_runtime")
def integration_runtime_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    @contextmanager
    def runtime(
        _root: Path, *, integration_only: bool, reuse: bool
    ) -> Iterator[RuntimeEnvironment]:
        assert integration_only
        assert reuse
        yield RuntimeEnvironment(backend={}, browser={})

    monkeypatch.setattr(quality, "isolated_runtime", runtime)


@pytest.mark.usefixtures("integration_runtime")
@pytest.mark.parametrize(
    "selection",
    [
        ["backend/tests/integration/test_architecture_scope.py"],
        [
            "backend/tests/integration/test_architecture_scope.py::test_two_tasks_same_workspace_have_independent_drafts_and_no_actor_leak"
        ],
        [
            "backend/tests/integration/test_architecture_scope.py",
            "backend/tests/integration/test_chat.py",
        ],
        ["-k", "architecture and not recovery"],
    ],
)
def test_cli_selects_only_requested_integration_tests(
    commands: list[list[str]], monkeypatch: pytest.MonkeyPatch, selection: list[str]
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["quality", "backend-integration", "--reuse", "--workers", "0", "--", *selection],
    )
    quality.main()
    assert len(commands) == 2
    pytest_command: list[str] = commands[-1]
    assert all(argument in pytest_command for argument in selection)
    assert ("backend/tests/integration" in pytest_command) == (selection[0] == "-k")
    assert "--disable-socket" in pytest_command
    assert "--allow-hosts=127.0.0.1,localhost" in pytest_command
    assert "--cov" not in pytest_command
    assert "-n" not in pytest_command


@pytest.mark.parametrize(
    "selection", [["backend/tests/unit"], ["--allow-hosts=example.com"], ["-c", "other.toml"]]
)
def test_invalid_selection_fails_before_starting_infrastructure(
    monkeypatch: pytest.MonkeyPatch, selection: list[str], commands: list[list[str]]
) -> None:
    monkeypatch.setattr(sys, "argv", ["quality", "backend-integration", "--", *selection])
    with pytest.raises(SystemExit) as error:
        quality.main()
    assert error.value.code == 2
    assert not commands


@pytest.mark.usefixtures("integration_runtime")
@pytest.mark.parametrize("full", [False, True])
def test_integration_erases_old_coverage_only_for_standalone_runs(
    commands: list[list[str]], full: bool
) -> None:
    quality.backend_integration(
        {"QUALITY_REUSE": "1", "QUALITY_COVERAGE": "1", "QUALITY_FULL": "1" if full else "0"}
    )
    erase: list[str] = [quality.PYTHON, "-m", "coverage", "erase", "--rcfile", quality.CONFIG]
    assert (erase in commands) is not full
    assert "--append" in commands[-2]
    assert "--cov-append" in commands[-1]


@pytest.mark.usefixtures("integration_runtime")
def test_full_integration_selection_includes_postgres_and_git_boundaries_once(
    commands: list[list[str]],
) -> None:
    quality.backend_integration({"QUALITY_REUSE": "1"})
    assert commands[-1].count("backend/tests/integration") == 1
    assert commands[-1].count("backend/tests/infrastructure") == 1
    assert not any(argument.startswith("--ignore") for argument in commands[-1])

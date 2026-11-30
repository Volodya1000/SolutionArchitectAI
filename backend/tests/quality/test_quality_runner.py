from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest

from tools import quality
from tools.quality_runtime import RuntimeEnvironment


@pytest.fixture(name="commands")
def recorded_commands(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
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
    assert len(observed) == 2
    assert all(env["COVERAGE_FILE"] == expected for env in observed)
    assert all(env["QUALITY_COVERAGE"] == "1" for env in observed)

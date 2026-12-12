"""Independent voluntary checks and the CI quality entrypoint. Run from the repository root."""

import argparse
import os
import shutil
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

from tools.quality_runtime import RuntimeEnvironment, isolated_runtime, stop_reused_runtime

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
PYTHON: Final[str] = sys.executable
TARGETS: Final[tuple[str, ...]] = ("backend/src", "backend/tests", "backend/test_helpers", "tools")
CONFIG: Final[str] = "backend/pyproject.toml"
INTEGRATION_TESTS: Final[tuple[str, ...]] = (
    "backend/tests/integration",
    "backend/tests/infrastructure",
)
FAST_QUALITY_TESTS: Final[tuple[str, ...]] = (
    "backend/tests/quality/test_quality_runtime.py",
    "backend/tests/quality/test_quality_runner.py",
    "backend/tests/quality/test_runtime_smoke.py",
    "backend/tests/quality/test_sqlalchemy_mock_boundaries.py",
    "backend/tests/quality/test_gates.py::test_resource_construction_stays_in_composition_and_scoped_factories",
)


def run(title: str, arguments: Sequence[str], env: Mapping[str, str], *, cwd: Path = ROOT) -> None:
    print(f"Quality: {title}", flush=True)
    subprocess.run(  # nosec B603
        arguments,
        cwd=cwd,
        env=env,
        check=True,
        timeout=1800,
    )


def pnpm() -> str:
    executable: str | None = shutil.which("pnpm.cmd" if os.name == "nt" else "pnpm")
    if executable is None:
        raise RuntimeError("pnpm 12 is required; see README development setup")
    return executable


def python_tool(name: str, *arguments: str) -> list[str]:
    return [PYTHON, "-m", name, *arguments]


def clean_environment() -> dict[str, str]:
    env: dict[str, str] = {
        key: value for key, value in os.environ.items() if not key.startswith(("SAA_", "COMPOSE_"))
    }
    env["PYTHONUTF8"] = "1"
    env["SAA_MODE"] = "test"
    env["COVERAGE_FILE"] = str(ROOT / ".build" / "backend.coverage")
    return env


def quality_binary(name: str) -> Path:
    return ROOT / ".build" / "quality-tools" / name / (name + (".exe" if os.name == "nt" else ""))


def setup(env: dict[str, str]) -> None:
    run("locked Python dependencies", ["uv", "sync", "--locked", "--project", "backend"], env)
    run(
        "locked frontend dependencies",
        [pnpm(), "--dir", "frontend", "install", "--frozen-lockfile"],
        env,
    )
    run("pinned repository tools", python_tool("tools.install_quality_tools"), env)


def backend_static(env: dict[str, str]) -> None:
    run(
        "Python environment matches lockfile",
        ["uv", "sync", "--locked", "--check", "--project", "backend"],
        env,
    )
    run("Ruff", python_tool("ruff", "check", "--config", CONFIG, *TARGETS), env)
    run(
        "test private-member boundaries",
        python_tool(
            "ruff",
            "check",
            "--config",
            CONFIG,
            "--select",
            "SLF001",
            "backend/tests",
            "backend/test_helpers",
        ),
        env,
    )
    run("SQLAlchemy mock boundaries", python_tool("tools.check_sqlalchemy_mocks"), env)
    run("resource construction boundaries", python_tool("tools.check_resource_construction"), env)
    run("Ruff format", python_tool("ruff", "format", "--check", "--config", CONFIG, *TARGETS), env)
    run(
        "Mypy strict: source, tests, tools",
        python_tool("mypy", "--config-file", CONFIG, *TARGETS),
        env,
    )
    run("Pylint source, tests and tools", python_tool("pylint", "--rcfile", CONFIG, *TARGETS), env)
    run("Bandit source", python_tool("bandit", "-c", CONFIG, "-r", "backend/src", "-q"), env)
    run(
        "Bandit tests and tools",
        python_tool(
            "bandit", "-r", "backend/tests", "backend/test_helpers", "tools", "-s", "B101", "-q"
        ),
        env,
    )
    run(
        "application import contracts",
        ["uv", "run", "--locked", "--project", "backend", "lint-imports", "backend/.importlinter"],
        env,
    )
    run(
        "Python cognitive complexity",
        python_tool("flake8", "--config", "backend/.flake8", *TARGETS),
        env,
    )


def frontend_static(env: dict[str, str]) -> None:
    script: str
    for script in ("lint", "format:check", "typecheck"):
        run(f"frontend {script}", [pnpm(), script], env, cwd=ROOT / "frontend")


def frontend_unit(env: dict[str, str]) -> None:
    arguments: list[str] = [pnpm(), "exec", "vitest", "run"]
    if env.get("QUALITY_COVERAGE") == "1":
        arguments.append("--coverage")
    run("frontend unit tests", arguments, env, cwd=ROOT / "frontend")


def frontend_build(env: dict[str, str]) -> None:
    run("frontend production build", [pnpm(), "build"], env, cwd=ROOT / "frontend")


def repository_static(env: dict[str, str]) -> None:
    name: str
    for name in ("actionlint", "typos"):
        if not quality_binary(name).is_file():
            raise RuntimeError("Pinned repository tools are missing; run tools.quality setup")
        run(name, [str(quality_binary(name))], env)
    run("YAML", python_tool("yamllint", "."), env)
    run(
        "Markdown",
        ["node", "frontend/node_modules/markdownlint-cli2/markdownlint-cli2-bin.mjs"],
        env,
    )
    run("local documentation links", python_tool("tools.check_links"), env)


def backend_tests(
    env: dict[str, str], paths: Sequence[str], *, append: bool = False, workers: int = 0
) -> None:
    arguments: list[str] = python_tool("pytest", "-c", CONFIG, *paths)
    if workers:
        arguments.extend(["-n", str(workers)])
    if env.get("QUALITY_COVERAGE") == "1":
        arguments.extend(["--cov", "--cov-config=" + CONFIG, "--cov-report=", "--cov-fail-under=0"])
        if append:
            arguments.append("--cov-append")
    arguments.extend(
        [
            "--disable-socket",
            "--allow-hosts=127.0.0.1,localhost",
            "--allow-unix-socket",
        ]
    )
    run("Python tests", arguments, env)


def backend_unit(env: dict[str, str]) -> None:
    backend_tests(env, ("backend/tests/unit", "backend/tests/adapters", *FAST_QUALITY_TESTS))


def fast(env: dict[str, str]) -> None:
    """Compatibility alias for a voluntary cross-component check."""
    backend_static(env)
    frontend_static(env)
    frontend_unit(env)
    repository_static(env)
    backend_unit(env)


def audit(env: dict[str, str]) -> None:
    run(
        "frontend dependency audit",
        [pnpm(), "audit", "--audit-level", "low"],
        env,
        cwd=ROOT / "frontend",
    )
    requirements: Path = ROOT / ".build" / "quality-requirements.txt"
    requirements.parent.mkdir(exist_ok=True)
    run(
        "export hashed Python dependencies",
        [
            "uv",
            "export",
            "--project",
            "backend",
            "--frozen",
            "--no-emit-project",
            "--format",
            "requirements-txt",
            "--output-file",
            str(requirements),
        ],
        env,
    )
    run(
        "Python dependency audit",
        [
            "uvx",
            "pip-audit==2.10.1",
            "--require-hashes",
            "--no-deps",
            "--disable-pip",
            "-r",
            str(requirements),
        ],
        env,
    )


def browser_environment(env: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = dict(env)
    if os.name == "nt" and not result.get("CI"):
        base: str = os.environ.get("PROGRAMFILES(X86)", "")
        if base and (Path(base) / "Microsoft/Edge/Application/msedge.exe").is_file():
            result.setdefault("PLAYWRIGHT_CHANNEL", "msedge")
    if not result.get("PLAYWRIGHT_CHANNEL") and result.get("QUALITY_BROWSER_READY") != "1":
        run(
            "Chromium and system dependencies",
            [pnpm(), "exec", "playwright", "install", "--with-deps", "chromium"],
            result,
            cwd=ROOT / "frontend",
        )
    return result


def migrate(env: dict[str, str]) -> None:
    arguments: list[str] = python_tool("solution_architect_ai.di.migrate")
    if env.get("QUALITY_COVERAGE") == "1":
        arguments = python_tool(
            "coverage",
            "run",
            "--rcfile",
            CONFIG,
            "--append",
            "-m",
            "solution_architect_ai.di.migrate",
        )
    run("migrate dedicated test database", arguments, env)


def backend_integration(env: dict[str, str], selection: Sequence[str] = ()) -> None:
    if env.get("QUALITY_COVERAGE") == "1" and env.get("QUALITY_FULL") != "1":
        run(
            "discard previous standalone coverage",
            python_tool("coverage", "erase", "--rcfile", CONFIG),
            env,
        )
    runtime: RuntimeEnvironment
    with isolated_runtime(
        ROOT, integration_only=True, reuse=env.get("QUALITY_REUSE") == "1"
    ) as runtime:
        backend: dict[str, str] = {**runtime.backend, **env}
        migrate(backend)
        backend_tests(
            backend,
            selection or INTEGRATION_TESTS,
            append=True,
            workers=int(env.get("QUALITY_WORKERS", "2")),
        )


def acceptance(env: dict[str, str], *, smoke_only: bool = False) -> None:
    prepared: dict[str, str] = env if smoke_only else browser_environment(env)
    runtime: RuntimeEnvironment
    with isolated_runtime(ROOT) as runtime:
        browser: dict[str, str] = {**runtime.browser, **prepared}
        if not smoke_only:
            run("browser acceptance", [pnpm(), "test:e2e"], browser, cwd=ROOT / "frontend")
        if smoke_only or env.get("QUALITY_FULL") == "1":
            run("isolated restart and failure smoke", python_tool("tools.runtime_smoke"), browser)


def integration_stop(_env: dict[str, str]) -> None:
    stop_reused_runtime(ROOT)


def combine_coverage(env: dict[str, str]) -> None:
    run("combine required backend suites", python_tool("tools.combine_coverage"), env)
    coverage_report(env)


def runtime_smoke(env: dict[str, str]) -> None:
    acceptance(env, smoke_only=True)


def quality_probes(env: dict[str, str]) -> None:
    run(
        "Python quality gate probes",
        python_tool(
            "pytest",
            "-c",
            CONFIG,
            "backend/tests/quality",
            *(f"--deselect={path.removeprefix('backend/')}" for path in FAST_QUALITY_TESTS),
        ),
        env,
    )


def contracts(env: dict[str, str]) -> None:
    run("generated HTTP contracts", [pnpm(), "api:check"], env, cwd=ROOT / "frontend")
    run(
        "frontend architecture and type probes",
        ["node", "scripts/check-contracts.mjs"],
        env,
        cwd=ROOT / "frontend",
    )


def coverage_report(env: dict[str, str]) -> None:
    run(
        "backend coverage XML",
        python_tool(
            "coverage",
            "xml",
            "--rcfile",
            CONFIG,
            "-o",
            ".build/backend-coverage.xml",
            "--fail-under=0",
        ),
        env,
    )
    run(
        "backend coverage JSON",
        python_tool(
            "coverage",
            "json",
            "--rcfile",
            CONFIG,
            "-o",
            ".build/backend-coverage.json",
            "--fail-under=0",
        ),
        env,
    )

    run("backend coverage threshold", python_tool("coverage", "report", "--rcfile", CONFIG), env)


def full(env: dict[str, str]) -> None:
    env = {**env, "QUALITY_COVERAGE": "1", "QUALITY_FULL": "1"}
    fast(env)
    quality_probes(env)
    contracts(env)
    frontend_build(env)
    audit(env)
    backend_integration(env)
    coverage_report(env)
    acceptance(env)


MODES: Final[dict[str, Callable[[dict[str, str]], None]]] = {
    "setup": setup,
    "backend-static": backend_static,
    "backend-unit": backend_unit,
    "backend-integration": backend_integration,
    "frontend-static": frontend_static,
    "frontend-unit": frontend_unit,
    "frontend-build": frontend_build,
    "repository-static": repository_static,
    "quality-probes": quality_probes,
    "contracts": contracts,
    "security": audit,
    "e2e": acceptance,
    "runtime-smoke": runtime_smoke,
    "coverage": coverage_report,
    "coverage-combine": combine_coverage,
    "integration-stop": integration_stop,
    "fast": fast,
    "full": full,
}


def integration_selection(arguments: Sequence[str]) -> list[str]:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Select integration files/node IDs, optionally filtered with pytest -k/-m."
    )
    parser.add_argument("tests", nargs="*")
    parser.add_argument("-k")
    parser.add_argument("-m")
    args: argparse.Namespace = parser.parse_args(arguments)
    tests: list[str] = args.tests
    boundaries: tuple[Path, ...] = tuple(ROOT / path for path in INTEGRATION_TESTS)
    for test in tests:
        path: Path = (ROOT / test.split("::", 1)[0]).resolve()
        if not any(path.is_relative_to(boundary) for boundary in boundaries):
            parser.error(
                "select tests within backend/tests/integration or backend/tests/infrastructure"
            )
    selection: list[str] = list(tests or INTEGRATION_TESTS)
    if args.k:
        selection.extend(["-k", args.k])
    if args.m:
        selection.extend(["-m", args.m])
    return selection


def selected_command(parser: argparse.ArgumentParser) -> tuple[argparse.Namespace, list[str]]:
    arguments: list[str] = sys.argv[1:]
    separator: int = arguments.index("--") if "--" in arguments else len(arguments)
    args: argparse.Namespace = parser.parse_args(arguments[:separator])
    selection: list[str] = []
    if separator < len(arguments):
        if args.mode != "backend-integration":
            parser.error("test selection requires backend-integration")
        selection = integration_selection(arguments[separator + 1 :])
    return args, selection


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument(
        "--coverage",
        action="store_true",
        help="collect fresh coverage (full combines unit/integration)",
    )
    parser.add_argument(
        "--reuse",
        action="store_true",
        help="retain worktree-owned integration containers",
    )
    parser.add_argument(
        "--workers",
        type=int,
        choices=(0, 2, 4),
        help="integration workers (default 2; 0 is sequential)",
    )
    args: argparse.Namespace
    selection: list[str]
    args, selection = selected_command(parser)
    mode: str = args.mode
    env: dict[str, str] = clean_environment()
    if args.reuse and mode != "backend-integration":
        parser.error("--reuse requires backend-integration")
    if args.workers is not None:
        if mode not in ("backend-integration", "full"):
            parser.error("--workers requires backend-integration or full")
        env["QUALITY_WORKERS"] = str(args.workers)
    if args.reuse:
        env["QUALITY_REUSE"] = "1"
    if args.coverage:
        env["QUALITY_COVERAGE"] = "1"
    try:
        if selection:
            backend_integration(env, selection)
        else:
            MODES[mode](env)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Quality failed: {error}\n")
    print(f"Quality {mode}: passed.", flush=True)


if __name__ == "__main__":
    main()

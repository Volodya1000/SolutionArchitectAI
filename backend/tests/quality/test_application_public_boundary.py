import os
import subprocess  # nosec B404
import sys
from pathlib import Path

import pytest


def write_package(root: Path, module: str, source: str = "") -> None:
    path: Path = root.joinpath(*module.split("."))
    path.mkdir(parents=True, exist_ok=True)
    current: Path
    for current in (path, *path.parents):
        if current == root:
            break
        if current != root / "backend":
            (current / "__init__.py").touch()
    if source or not (path / "probe.py").exists():
        (path / "probe.py").write_text(source, encoding="utf-8")


def check_contract(root: Path, source: str, *, importer: str = "presentation.nested") -> str:
    package: str = "solution_architect_ai"
    layer: str
    for layer in (
        "domain",
        "application",
        "presentation",
        "infrastructure",
        "persistence",
        "di",
        "config",
    ):
        write_package(root, f"{package}.{layer}")
    target: str
    for target in (
        "services",
        "models.inbound",
        "protocols.inbound",
        "errors",
        "internal",
        "new_private",
        "protocols.outbound",
    ):
        write_package(root, f"{package}.application.{target}", "VALUE: int = 1\n")
    write_package(root, "backend.tests")
    write_package(root, "backend.test_helpers")
    write_package(root, f"{package}.{importer}", source)
    config: Path = Path(__file__).parents[2] / ".importlinter"
    result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603
        [
            sys.executable,
            "-P",
            "-c",
            "from importlinter.cli import lint_imports_command; lint_imports_command()",
            str(config),
            "--no-cache",
        ],
        cwd=root,
        env={**os.environ, "PYTHONPATH": os.pathsep.join((str(root), str(config.parents[1])))},
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert "Traceback" not in result.stderr, result.stdout + result.stderr
    return result.stdout


@pytest.mark.parametrize(
    "source",
    [
        "from solution_architect_ai.application.internal.probe import VALUE\n",
        "import solution_architect_ai.application.new_private.probe as hidden\n",
        "from ...application.protocols.outbound.probe import VALUE as port\n",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from solution_architect_ai.application.internal import probe\n",
        "from solution_architect_ai import application\n",
        "from solution_architect_ai.application import new_private\n",
    ],
)
def test_presentation_rejects_every_nonpublic_application_import(
    tmp_path: Path, source: str
) -> None:
    output: str = check_contract(tmp_path, source)
    assert "Presentation uses the Application public interface BROKEN" in output


@pytest.mark.parametrize("package", ["services", "models.inbound", "protocols.inbound", "errors"])
def test_presentation_accepts_public_interface(tmp_path: Path, package: str) -> None:
    output: str = check_contract(
        tmp_path, f"from solution_architect_ai.application.{package}.probe import VALUE\n"
    )
    assert "Presentation uses the Application public interface KEPT" in output


def test_composition_root_can_import_application_internals(tmp_path: Path) -> None:
    output: str = check_contract(
        tmp_path,
        "from solution_architect_ai.application.internal.probe import VALUE\n",
        importer="di.nested",
    )
    assert "Presentation uses the Application public interface KEPT" in output


def test_public_service_can_depend_on_internal_implementation(tmp_path: Path) -> None:
    write_package(
        tmp_path,
        "solution_architect_ai.application.services",
        "from solution_architect_ai.application.internal.probe import VALUE\n",
    )
    output: str = check_contract(
        tmp_path, "from solution_architect_ai.application.services import probe\n"
    )
    assert "Presentation uses the Application public interface KEPT" in output

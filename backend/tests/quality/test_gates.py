import os
import subprocess  # nosec B404
import sys
from pathlib import Path

import pytest

from tools.check_resource_construction import resource_construction_violations


@pytest.mark.parametrize(
    ("module", "arguments", "source", "diagnostic"),
    [
        (
            "ruff",
            ["check", "--select", "SLF001"],
            "def read(value):\n    return value._private\n",
            "SLF001",
        ),
        (
            "ruff",
            ["check", "--config", str(Path(__file__).parents[2] / "pyproject.toml")],
            "import pytest\nwith pytest.raises(ValueError):\n    int('invalid')\n    int('also invalid')\n",
            "PT012",
        ),
        ("ruff", ["check", "--select", "F821"], "missing_name()\n", "F821"),
        ("ruff", ["check", "--select", "F403"], "from public_api import *\n", "F403"),
        (
            "pylint",
            ["--disable=all", "--enable=no-member"],
            "class Item:\n    value = 1\nItem().absent()\n",
            "E1101",
        ),
        (
            "bandit",
            ["-q"],
            "import subprocess\nsubprocess.run('echo bad', shell=True)\n",
            "B602",
        ),
        (
            "flake8",
            ["--select=WPS231", "--max-cognitive-score=12"],
            "def complex_case(a):\n    for b in a:\n        for c in b:\n            for d in c:\n                if d:\n                    if d > 1:\n                        return d\n",
            "WPS231",
        ),
        (
            "ruff",
            ["check", "--config", str(Path(__file__).parents[2] / "pyproject.toml")],
            "def leaf(path: str) -> str:\n    return path.split('/')[-1]\n",
            "PLC0207",
        ),
        (
            "mypy",
            ["--config-file", str(Path(__file__).parents[2] / "pyproject.toml")],
            (
                "from uuid import UUID\nfrom pydantic import BaseModel\n"
                "class SourcePin(BaseModel):\n    version_id: UUID\n"
                "def pin(version: UUID | None) -> SourcePin:\n"
                "    return SourcePin(version_id=version)\n"
            ),
            "[arg-type]",
        ),
    ],
)
def test_tools_reject_the_intended_defect(
    tmp_path: Path, module: str, arguments: list[str], source: str, diagnostic: str
) -> None:
    probe: Path = tmp_path / "probe.py"
    probe.write_text(source, encoding="utf-8")

    result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603
        [sys.executable, "-m", module, *arguments, str(probe)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode != 0
    assert diagnostic in result.stdout + result.stderr


def test_import_contract_rejects_a_domain_to_persistence_dependency(tmp_path: Path) -> None:
    probe_directory: Path
    for probe_directory in (tmp_path / "backend/tests", tmp_path / "backend/test_helpers"):
        probe_directory.mkdir(parents=True)
        (probe_directory / "__init__.py").touch()
    package: Path = tmp_path / "solution_architect_ai"
    package.mkdir()
    (package / "__init__.py").touch()
    name: str
    for name in (
        "domain",
        "domain.documents",
        "application",
        "application.services",
        "application.models",
        "application.models.inbound",
        "application.models.inbound.chat_dto",
        "application.models.dto",
        "application.protocols",
        "application.protocols.inbound",
        "application.errors",
        "persistence",
        "presentation",
        "infrastructure",
        "di",
        "config",
        "di.providers",
        "di.main",
        "di.server",
        "di.container",
        "di.migrate",
        "application.internal",
        "application.internal.architecture",
        "application.internal.architecture.evidence",
        "application.internal.architecture.applicability",
        "application.internal.architecture.design",
        "application.internal.architecture.data",
        "application.internal.architecture.interactions",
        "application.internal.architecture.proposals",
        "application.internal.architecture.publication",
        "application.internal.architecture.review",
        "application.internal.architecture.decisions",
        "application.models.outbound",
    ):
        directory: Path = package.joinpath(*name.split("."))
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "__init__.py").touch()
    (package / "domain/invalid.py").write_text(
        "import solution_architect_ai.persistence\n", encoding="utf-8"
    )
    config: Path = Path(__file__).parents[2] / ".importlinter"

    result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603
        [
            sys.executable,
            "-c",
            "from importlinter.cli import lint_imports_command; lint_imports_command()",
            str(config),
        ],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(config.parents[1]), str(tmp_path)])},
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode != 0
    assert "BROKEN" in result.stdout


def test_resource_construction_stays_in_composition_and_scoped_factories() -> None:
    source: Path = Path(__file__).parents[2] / "src/solution_architect_ai"
    assert not resource_construction_violations(source)

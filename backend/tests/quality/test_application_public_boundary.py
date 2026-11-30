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
        if not root.joinpath(
            *package.split("."), "application", *target.split("."), "probe.py"
        ).exists():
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


def configured_contract(
    root: Path,
    *,
    options: str = "",
) -> subprocess.CompletedProcess[str]:
    contract: str = (
        options
        or """
source_modules =
    example.web
    example.cli
target_modules =
    example.core
    example.catalog
allowed_modules =
    example.core.api
    example.catalog.dto
"""
    )
    config: Path = root / "contract.ini"
    config.write_text(
        "[importlinter]\nroot_package = example\ninclude_external_packages = True\nexclude_type_checking_imports = False\n"
        "contract_types =\n    allowed_imports: tools.allowed_imports_contract.AllowedImportsContract\n"
        "[importlinter:contract:first]\nname = Configurable boundary\ntype = allowed_imports\n"
        + contract,
        encoding="utf-8",
    )
    module: str
    for module in (
        "web",
        "cli",
        "core.api",
        "core.private",
        "core.api_extra",
        "catalog.dto",
        "catalog.private",
    ):
        write_package(root, "example." + module)
    return subprocess.run(  # nosec B603
        [
            sys.executable,
            "-P",
            "-c",
            "from importlinter.cli import lint_imports_command; lint_imports_command()",
            str(config),
            "--no-cache",
        ],
        cwd=root,
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join((str(root), str(Path(__file__).parents[3]))),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


@pytest.mark.parametrize("source", ["web", "cli"])
@pytest.mark.parametrize("target", ["core.api", "catalog.dto"])
def test_generic_contract_accepts_multiple_sources_targets_and_allowances(
    tmp_path: Path, source: str, target: str
) -> None:
    write_package(tmp_path, "example." + source, f"import example.{target}.probe\n")
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Configurable boundary KEPT" in result.stdout


@pytest.mark.parametrize("source", ["web", "cli"])
@pytest.mark.parametrize("target", ["core.private", "core.api_extra", "catalog.private"])
def test_generic_contract_denies_new_private_packages_and_name_prefixes(
    tmp_path: Path, source: str, target: str
) -> None:
    write_package(tmp_path, "example." + source, f"import example.{target}.probe\n")
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Configurable boundary BROKEN" in result.stdout
    assert "example." + target in result.stdout


@pytest.mark.parametrize(
    ("options", "diagnostic"),
    [
        ("target_modules = example.core\nallowed_modules = example.core.api\n", "source_modules"),
        (
            "source_modules = example.web\ntarget_modules = example.core\nallowed_modules =\n",
            "allowed_modules",
        ),
        (
            "source_modules = example.*\ntarget_modules = example.core\n"
            "allowed_modules = example.core.api\n",
            "source_modules",
        ),
        (
            "source_modules = example.web\ntarget_modules = example.core\n"
            "allowed_modules = example.catalog.dto\n",
            "allowed_modules",
        ),
        (
            "source_modules = example.web\ntarget_modules = example.core\n"
            "allowed_modules = example.core.missing\n",
            "example.core.missing",
        ),
        (
            "source_modules = example.core.api\ntarget_modules = example.core\n"
            "allowed_modules = example.core.api\n",
            "source_modules",
        ),
        (
            "source_modules = example.web\ntarget_modules = example.core\n"
            "allowed_modules = example.core.api\nallowed_module = example.core.private\n",
            "allowed_module",
        ),
    ],
)
def test_generic_contract_rejects_invalid_configuration(
    tmp_path: Path, options: str, diagnostic: str
) -> None:
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path, options=options)
    assert result.returncode != 0
    assert diagnostic in result.stdout + result.stderr
    assert "Traceback" not in result.stdout + result.stderr


def test_second_independent_configuration_needs_no_python_changes(tmp_path: Path) -> None:
    write_package(tmp_path, "example.web", "import example.core.api.probe\n")
    write_package(tmp_path, "example.catalog.dto", "import example.core.private.probe\n")
    first: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert first.returncode == 0, first.stdout + first.stderr
    config: Path = tmp_path / "contract.ini"
    config.write_text(
        config.read_text(encoding="utf-8")
        + "\n[importlinter:contract:second]\nname = Independent catalog boundary\n"
        "type = allowed_imports\nsource_modules = example.catalog\n"
        "target_modules = example.core\nallowed_modules = example.core.api\n",
        encoding="utf-8",
    )
    result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603
        [
            sys.executable,
            "-P",
            "-c",
            "from importlinter.cli import lint_imports_command; lint_imports_command()",
            str(config),
            "--no-cache",
        ],
        cwd=tmp_path,
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join((str(tmp_path), str(Path(__file__).parents[3]))),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Configurable boundary KEPT" in result.stdout
    assert "Independent catalog boundary BROKEN" in result.stdout


def write_module(root: Path, module: str, source: str) -> None:
    path: Path = root.joinpath(*module.split(".")).with_suffix(".py")
    write_package(root, module.rsplit(".", 1)[0])
    path.write_text(source, encoding="utf-8")


def check_mypy_exports(
    root: Path, imported_name: str, *, explicit_reexport: bool = False
) -> subprocess.CompletedProcess[str]:
    write_module(root, "boundary_case.private", "class Port:\n    pass\n")
    import_statement: str = "from .private import Port" + (
        " as Port\n" if explicit_reexport else "\n"
    )
    write_module(
        root,
        "boundary_case.public",
        import_statement + "class Service:\n"
        "    def __init__(self, port: Port) -> None:\n"
        "        self.port: Port = port\n",
    )
    write_module(root, "boundary_case.consumer", f"from .public import {imported_name}\n")
    config: Path = Path(__file__).parents[2] / "pyproject.toml"
    return subprocess.run(  # nosec B603
        [
            sys.executable,
            "-m",
            "mypy",
            "--config-file",
            str(config),
            "--no-incremental",
            "--cache-dir",
            str(root / "mypy-cache"),
            "boundary_case/consumer.py",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_mypy_rejects_implicit_reexport_of_an_internal_dependency(tmp_path: Path) -> None:
    result: subprocess.CompletedProcess[str] = check_mypy_exports(tmp_path, "Port")
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'does not explicitly export attribute "Port"' in result.stdout
    assert "[attr-defined]" in result.stdout


def test_mypy_accepts_a_public_class_with_an_internal_constructor_dependency(
    tmp_path: Path,
) -> None:
    result: subprocess.CompletedProcess[str] = check_mypy_exports(tmp_path, "Service")
    assert result.returncode == 0, result.stdout + result.stderr


def test_mypy_accepts_explicit_reexports_so_the_architecture_policy_still_matters(
    tmp_path: Path,
) -> None:
    result: subprocess.CompletedProcess[str] = check_mypy_exports(
        tmp_path, "Port", explicit_reexport=True
    )
    assert result.returncode == 0, result.stdout + result.stderr

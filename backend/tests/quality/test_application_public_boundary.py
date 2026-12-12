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
        "domain.documents",
        "application",
        "presentation",
        "infrastructure",
        "persistence",
        "di",
        "config",
        "di.providers",
        "di.main",
        "di.server",
        "di.container",
        "di.migrate",
    ):
        write_package(root, f"{package}.{layer}")
    target: str
    for target in (
        "services",
        "models.inbound",
        "models.outbound",
        "protocols.inbound",
        "errors",
        "internal",
        "new_private",
        "internal.architecture",
        "internal.architecture.evidence",
        "internal.architecture.applicability",
        "internal.architecture.design",
        "internal.architecture.data",
        "internal.architecture.interactions",
        "internal.architecture.proposals",
        "internal.architecture.publication",
        "internal.architecture.review",
        "internal.architecture.decisions",
        "models.dto",
        "models.inbound.chat_dto",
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


@pytest.mark.parametrize("type_checking", [False, True])
@pytest.mark.parametrize(
    ("importer", "target", "contract"),
    [
        *[
            (
                "di.providers.nested",
                f"di.{entrypoint}",
                "Providers do not depend on entrypoints or Presentation",
            )
            for entrypoint in ("main", "server", "container", "migrate")
        ],
        (
            "di.providers.nested",
            "presentation",
            "Providers do not depend on entrypoints or Presentation",
        ),
        ("config", "application", "Config is independent of business code"),
        ("config", "domain", "Config is independent of business code"),
        *[
            (source, target, "Inbound DTOs and errors do not depend on execution or outbound DTOs")
            for source in ("application.models.inbound", "application.errors")
            for target in (
                "application.services",
                "application.internal",
                "application.protocols",
                "application.models.outbound",
            )
        ],
        ("application.services", "backend.tests", "Product code does not depend on tests or tools"),
        (
            "application.services",
            "tools.allowed_imports_contract",
            "Product code does not depend on tests or tools",
        ),
    ],
)
def test_architecture_contracts_reject_forbidden_imports(
    tmp_path: Path, importer: str, target: str, contract: str, type_checking: bool
) -> None:
    module: str = (
        target if target.startswith(("backend.", "tools.")) else f"solution_architect_ai.{target}"
    )
    source: str = f"import {module}\n"
    if type_checking:
        source = f"from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    {source}"
    output: str = check_contract(tmp_path, source, importer=importer)
    assert f"{contract} BROKEN" in output


@pytest.mark.parametrize("importer", ["domain", "application.services"])
def test_core_layers_reject_direct_adapter_sdks(tmp_path: Path, importer: str) -> None:
    source: str = "import httpx\nimport openai\nimport uvicorn\nimport starlette\nimport alembic\nimport pydantic_settings\n"
    output: str = check_contract(tmp_path, source, importer=importer)
    assert "Domain and Application do not import adapter SDKs BROKEN" in output
    for sdk in ("httpx", "openai", "uvicorn", "starlette", "alembic", "pydantic_settings"):
        assert f"-> {sdk} (l." in output


def test_providers_cannot_import_entrypoints_through_relative_imports(tmp_path: Path) -> None:
    output: str = check_contract(
        tmp_path, "from ...main.probe import VALUE\n", importer="di.providers.nested"
    )
    assert "Providers do not depend on entrypoints or Presentation BROKEN" in output


@pytest.mark.parametrize(
    ("importer", "source"),
    [
        ("di.providers", "import solution_architect_ai.application.internal.probe\n"),
        ("config", "from pydantic import BaseModel\n"),
        ("application.models.inbound", "import solution_architect_ai.domain.probe\n"),
        ("infrastructure", "import httpx\n"),
    ],
)
def test_architecture_contracts_preserve_allowed_dependencies(
    tmp_path: Path, importer: str, source: str
) -> None:
    output: str = check_contract(tmp_path, source, importer=importer)
    assert "0 broken." in output


@pytest.mark.parametrize("cyclic", [False, True])
def test_di_package_cycle_contract_allows_only_one_way_dependencies(
    tmp_path: Path, cyclic: bool
) -> None:
    write_package(
        tmp_path,
        "solution_architect_ai.di.providers.second",
        "from ..first import probe\n" if cyclic else "VALUE = 1\n",
    )
    output: str = check_contract(
        tmp_path, "from ..second import probe\n", importer="di.providers.first"
    )
    assert f"Selected packages are acyclic {'BROKEN' if cyclic else 'KEPT'}" in output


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


@pytest.mark.parametrize("type_checking", [False, True])
def test_shared_evidence_cannot_import_feature_workflows(
    tmp_path: Path, type_checking: bool
) -> None:
    dependency: str = (
        "from solution_architect_ai.application.internal.architecture.design import probe\n"
    )
    source: str = (
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    " + dependency
        if type_checking
        else dependency
    )

    output: str = check_contract(
        tmp_path, source, importer="application.internal.architecture.evidence"
    )

    assert (
        "Candidate evidence and applicability are independent of feature workflows BROKEN" in output
    )


def test_new_architecture_package_cycle_is_rejected(tmp_path: Path) -> None:
    write_package(
        tmp_path,
        "solution_architect_ai.application.internal.architecture.data",
        "from solution_architect_ai.application.internal.architecture.interactions import probe\n",
    )

    output: str = check_contract(
        tmp_path,
        "from solution_architect_ai.application.internal.architecture.data import probe\n",
        importer="application.internal.architecture.interactions",
    )

    assert "Architecture capabilities and features are acyclic BROKEN" in output


def test_presentation_cannot_call_internal_domain_rules(tmp_path: Path) -> None:
    write_package(tmp_path, "solution_architect_ai.domain.architecture", "VALUE: int = 1\n")

    output: str = check_contract(
        tmp_path, "from solution_architect_ai.domain.architecture.probe import VALUE\n"
    )

    assert (
        "Presentation uses only the documented Domain document exchange contract BROKEN" in output
    )

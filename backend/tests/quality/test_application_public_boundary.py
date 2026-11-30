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


def reexport_fixture(root: Path, source: str) -> None:
    modules: dict[str, str] = {
        "core.private.port": "class Port: pass\n",
        "core.api.service": (
            "from ..private.port import Port, Port as Store\n"
            "from ..private import port as internal_module\n"
            "class Service:\n    def __init__(self, store: Port): self.store = store\n"
        ),
        "core.api.facade": (
            "from .service import Store as Hidden, Service\nfrom . import service as module\n"
        ),
        "core.api.__init__": (
            "from ..private.port import Port as Hidden\n"
            "from ...catalog.dto.probe import Value as PublicValue\n"
        ),
        "catalog.dto.probe": "class Value: pass\n",
        "core.api.errors": "class PublicError(Exception): pass\n",
        "web.probe": source,
    }
    module: str
    body: str
    for module, body in modules.items():
        write_module(root, "example." + module, body)


@pytest.mark.parametrize(
    "source",
    [
        "from example.core.api.service import Port\n",
        "from example.core.api.service import Store as Renamed\n",
        "from example.core.api import Hidden\n",
        "from example.core.api.facade import Hidden\n",
        "from example.core.api import service\nstore_type = service.Port\n",
        "from example.core.api import service as chat\nstore_type = chat.Store\n",
        "import example.core.api.service as chat\nstore_type = chat.Port\n",
        "import example.core.api.service\nstore_type = example.core.api.service.Port\n",
        "from example.core.api.facade import module as chat\nstore_type = chat.Port\n",
        "from example.core.api.service import internal_module as ports\nstore_type = ports.Port\n",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from example.core.api.service import Port\n",
        "from ..core.api.service import Store as Context\n",
        "from ..core.api import service as chat\nstore_type = chat.Store\n",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from example.core.api import service as chat\n    store_type = chat.Port\n",
        "from example.core.api import *\n",
        "def use():\n    from example.core.api.service import Port\n    return Port\n",
    ],
)
def test_static_reexports_cannot_expose_private_origins(tmp_path: Path, source: str) -> None:
    reexport_fixture(tmp_path, source)
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Configurable boundary BROKEN" in result.stdout
    assert "origin" in result.stdout or "wildcard" in result.stdout


@pytest.mark.parametrize(
    "source",
    [
        "from example.core.api.service import Service\n",
        "from pydantic import BaseModel\nfrom example.core.api.service import Service\n",
        "from example.core.api.facade import Service\n",
        "from example.core.api import PublicValue\n",
        "from example.core.api.errors import PublicError\n",
        "from example.core.api import service as chat\nservice_type = chat.Service\n",
        "import example.core.api.service as chat\nservice = chat.Service(None)\nstore = service.store\n",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from example.core.api.service import Service\n",
        "from ..core.api.service import Service as ApplicationService\n",
        "def use():\n    import example.core.api.service as chat\n    return chat.Service\n",
        "import example.core.api.service as chat\ndef use(chat):\n    return chat.Port\n",
    ],
)
def test_public_definitions_and_service_dependencies_remain_allowed(
    tmp_path: Path, source: str
) -> None:
    reexport_fixture(tmp_path, source)
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Configurable boundary KEPT" in result.stdout


def test_wildcard_reexport_cannot_hide_a_private_symbol(tmp_path: Path) -> None:
    reexport_fixture(tmp_path, "from example.core.api.facade import Port\n")
    write_module(tmp_path, "example.core.api.facade", "from ..private.port import *\n")
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Configurable boundary BROKEN" in result.stdout


def test_application_modules_are_never_imported_for_origin_analysis(tmp_path: Path) -> None:
    reexport_fixture(tmp_path, "from example.core.api.service import Service\n")
    module: Path = tmp_path / "example/core/api/service.py"
    module.write_text(
        "raise RuntimeError('static analysis executed product code')\n" + module.read_text(),
        encoding="utf-8",
    )
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "source",
    [
        "if CONDITION:\n    from example.core.api import service as chat\nelse:\n    chat = None\nvalue = chat.Port\n",
        "def use():\n    return chat.Port\nfrom example.core.api import service as chat\n",
        "from example.core.api import service as chat\nclass Consumer:\n    chat = None\n    def use(self):\n        return chat.Port\n",
    ],
)
def test_static_origins_follow_python_branch_and_global_scope_rules(
    tmp_path: Path, source: str
) -> None:
    reexport_fixture(tmp_path, source)
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Configurable boundary BROKEN" in result.stdout
    assert "origin example.core.private.port.Port" in " ".join(result.stdout.split())


def test_sequential_alias_rebinding_does_not_invent_a_private_access(tmp_path: Path) -> None:
    reexport_fixture(
        tmp_path,
        "from example.core.api import service as chat\nchat = get_public_value()\nvalue = chat.Port\n",
    )
    result: subprocess.CompletedProcess[str] = configured_contract(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr

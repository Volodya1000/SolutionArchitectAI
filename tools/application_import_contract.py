"""Enforce the public Application surface for every direct Presentation import."""

from dataclasses import dataclass
from typing import Final

from grimp import ImportGraph
from importlinter.application import output
from importlinter.domain.contract import Contract, ContractCheck

APPLICATION: Final[str] = "solution_architect_ai.application"
PRESENTATION: Final[str] = "solution_architect_ai.presentation"
PUBLIC_PACKAGES: Final[tuple[str, ...]] = (
    f"{APPLICATION}.services",
    f"{APPLICATION}.models.inbound",
    f"{APPLICATION}.protocols.inbound",
    f"{APPLICATION}.errors",
)


def within(module: str, package: str) -> bool:
    return module == package or module.startswith(package + ".")


@dataclass(frozen=True)
class PrivateApplicationImport:
    importer: str
    imported: str


class ApplicationPublicInterfaceContract(Contract):
    type_name: Final[str] = "application_public_interface"
    violations: list[PrivateApplicationImport]

    def check(self, graph: ImportGraph, verbose: bool) -> ContractCheck:
        del verbose
        self.violations = [
            PrivateApplicationImport(importer, imported)
            for importer in sorted(graph.modules)
            if within(importer, PRESENTATION)
            for imported in sorted(graph.find_modules_directly_imported_by(importer))
            if within(imported, APPLICATION)
            and not any(within(imported, package) for package in PUBLIC_PACKAGES)
        ]
        return ContractCheck(kept=not self.violations)

    def render_broken_contract(self, check: ContractCheck) -> None:
        del check
        violation: PrivateApplicationImport
        for violation in self.violations:
            output.print(f"{violation.importer} directly imports {violation.imported}")
        output.print("Presentation may import only: " + ", ".join(PUBLIC_PACKAGES))

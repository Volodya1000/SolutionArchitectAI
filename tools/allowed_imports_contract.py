"""Configurable allowlist for direct dependencies on selected package trees."""

from dataclasses import dataclass
from typing import Final, Literal, cast

from grimp import ImportGraph
from importlinter.application import output
from importlinter.domain import fields
from importlinter.domain.contract import Contract, ContractCheck, InvalidContractOptions


def within(module: str, package: str) -> bool:
    return module == package or module.startswith(package + ".")


def within_any(module: str, packages: tuple[str, ...]) -> bool:
    return any(within(module, package) for package in packages)


class ModuleNamesField(fields.Field[tuple[str, ...]]):
    def parse(self, raw_data: str | list[str]) -> tuple[str, ...]:
        names: tuple[str, ...] = tuple(
            value.strip() for value in ([raw_data] if isinstance(raw_data, str) else raw_data)
        )
        if not names or any(
            not name or not all(p.isidentifier() for p in name.split(".")) for name in names
        ):
            raise fields.ValidationError("Provide one or more literal dotted module names.")
        if len(set(names)) != len(names):
            raise fields.ValidationError("Module names must be unique.")
        return names


@dataclass(frozen=True)
class DisallowedImport:
    importer: str
    imported: str


class AllowedImportsContract(Contract):
    type_name: Final[str] = "allowed_imports"
    source_modules: ModuleNamesField = ModuleNamesField()
    target_modules: ModuleNamesField = ModuleNamesField()
    allowed_modules: ModuleNamesField = ModuleNamesField()
    violations: list[DisallowedImport]

    def module_names(
        self, field_name: Literal["source_modules", "target_modules", "allowed_modules"]
    ) -> tuple[str, ...]:
        # Import Linter replaces the descriptors with values validated by ModuleNamesField.parse.
        return tuple(cast(tuple[str, ...], getattr(self, field_name)))

    def validate(self) -> None:
        errors: dict[str, str] = {}
        if any(
            not within_any(name, self.module_names("target_modules"))
            for name in self.module_names("allowed_modules")
        ):
            errors["allowed_modules"] = "Every allowed module must belong to a target module."
        if any(
            within(source, target) or within(target, source)
            for source in self.module_names("source_modules")
            for target in self.module_names("target_modules")
        ):
            errors["source_modules"] = "Source and target package trees must not overlap."
        if errors:
            raise InvalidContractOptions(errors)

    def check(self, graph: ImportGraph, verbose: bool) -> ContractCheck:
        del verbose
        missing: dict[str, str] = {
            field: "Modules not in the import graph: "
            + ", ".join(name for name in names if name not in graph.modules)
            for field, names in (
                ("source_modules", self.module_names("source_modules")),
                ("target_modules", self.module_names("target_modules")),
                ("allowed_modules", self.module_names("allowed_modules")),
            )
            if any(name not in graph.modules for name in names)
        }
        if missing:
            raise InvalidContractOptions(missing)
        self.violations = [
            DisallowedImport(importer, imported)
            for importer in sorted(graph.modules)
            if within_any(importer, self.module_names("source_modules"))
            for imported in sorted(graph.find_modules_directly_imported_by(importer))
            if within_any(imported, self.module_names("target_modules"))
            and not within_any(imported, self.module_names("allowed_modules"))
        ]
        return ContractCheck(kept=not self.violations)

    def render_broken_contract(self, check: ContractCheck) -> None:
        del check
        violation: DisallowedImport
        for violation in self.violations:
            output.print(f"{violation.importer} directly imports {violation.imported}")
        output.print("Allowed modules: " + ", ".join(self.module_names("allowed_modules")))

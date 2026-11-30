"""Bounded static resolution of Python import bindings, without loading inspected code."""

import ast
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path


def dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix: str | None = dotted_name(node.value)
        if prefix is not None:
            return prefix + "." + node.attr
    return None


def absolute_from(node: ast.ImportFrom, module: str, *, is_package: bool) -> str:
    if not node.level:
        return node.module or ""
    package: list[str] = module.split(".") if is_package else module.split(".")[:-1]
    prefix: list[str] = package[: len(package) - node.level + 1]
    return ".".join([*prefix, *([node.module] if node.module else [])])


@dataclass
class Bindings(ast.NodeVisitor):
    module: str
    is_package: bool
    names: dict[str, set[str]] = field(default_factory=dict)
    stars: set[str] = field(default_factory=set)

    def visit_Import(self, node: ast.Import) -> None:
        alias: ast.alias
        for alias in node.names:
            self.names.setdefault(alias.asname or alias.name.split(".")[0], set()).add(
                alias.name if alias.asname else alias.name.split(".")[0]
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module: str = absolute_from(node, self.module, is_package=self.is_package)
        alias: ast.alias
        for alias in node.names:
            if alias.name == "*":
                self.stars.add(module)
            else:
                self.names.setdefault(alias.asname or alias.name, set()).add(
                    module + "." + alias.name
                )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.setdefault(node.name, set()).add("")

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.names.setdefault(node.name, set()).add("")

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Assign(self, node: ast.Assign) -> None:
        reference: str | None = dotted_name(node.value)
        origins: set[str] = self.expand(reference) if reference else {""}
        target: ast.expr
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.names.setdefault(target.id, set()).update(origins)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.target, ast.Name):
            reference: str | None = dotted_name(node.value) if node.value else None
            self.names.setdefault(node.target.id, set()).update(
                self.expand(reference) if reference else {""}
            )

    def expand(self, reference: str) -> set[str]:
        name: str
        dot: str
        suffix: str
        name, dot, suffix = reference.partition(".")
        return {origin + dot + suffix if origin else "" for origin in self.names.get(name, {""})}


@dataclass
class SourceModules:
    modules: set[str]
    paths: dict[str, Path | None] = field(default_factory=dict)
    exports: dict[str, Bindings] = field(default_factory=dict)

    def path(self, module: str) -> Path | None:
        if module not in self.paths:
            self.paths[module] = next(self.candidates(module), None)
        return self.paths[module]

    @staticmethod
    def candidates(module: str) -> Iterator[Path]:
        directory: str
        for directory in dict.fromkeys([str(Path.cwd()), *sys.path]):
            base: Path = Path(directory).joinpath(*module.split("."))
            path: Path
            for path in (base.with_suffix(".py"), base / "__init__.py"):
                if path.is_file():
                    yield path

    def bindings(self, module: str) -> Bindings:
        if module not in self.exports:
            path: Path | None = self.path(module)
            bindings: Bindings = Bindings(module, bool(path and path.name == "__init__.py"))
            if path is not None:
                bindings.visit(ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path)))
            self.exports[module] = bindings
        return self.exports[module]

    def origins(self, reference: str, seen: frozenset[str] = frozenset()) -> set[str]:
        if reference in seen:
            return set()
        if reference in self.modules:
            return {reference}
        components: list[str] = reference.split(".")
        index: int
        for index in range(len(components) - 1, 0, -1):
            module: str = ".".join(components[:index])
            if module in self.modules:
                return self.export_origins(module, components[index:], seen | {reference})
        return {reference}

    def export_origins(self, module: str, attributes: list[str], seen: frozenset[str]) -> set[str]:
        bindings: Bindings = self.bindings(module)
        name: str = attributes[0]
        suffix: str = ".".join(attributes[1:])
        references: set[str] = bindings.names.get(
            name, {star + "." + name for star in bindings.stars}
        )
        if not references:
            return {module + "." + ".".join(attributes)}
        origins: set[str] = set()
        reference: str
        for reference in references:
            if reference:
                origins.update(self.origins(reference + ("." + suffix if suffix else ""), seen))
            else:
                origins.add(module + "." + name)
        return origins


@dataclass(frozen=True)
class OriginAccess:
    line: int
    reference: str
    wildcard: bool = False


@dataclass
class SourceAccesses(ast.NodeVisitor):
    module: str
    is_package: bool
    scopes: list[dict[str, set[str]]] = field(default_factory=lambda: [{}])
    accesses: list[OriginAccess] = field(default_factory=list)
    module_globals: dict[str, set[str]] = field(default_factory=dict)
    scope_kinds: list[str] = field(default_factory=lambda: ["module"])
    collect_only: bool = False

    def visit_Import(self, node: ast.Import) -> None:
        alias: ast.alias
        for alias in node.names:
            self.accesses.append(OriginAccess(node.lineno, alias.name))
            self.scopes[-1][alias.asname or alias.name.split(".")[0]] = {
                alias.name if alias.asname else alias.name.split(".")[0]
            }

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module: str = absolute_from(node, self.module, is_package=self.is_package)
        alias: ast.alias
        for alias in node.names:
            reference: str = module + "." + alias.name
            self.accesses.append(OriginAccess(node.lineno, reference, alias.name == "*"))
            if alias.name != "*":
                self.scopes[-1][alias.asname or alias.name] = {reference}

    def references(self, name: str) -> set[str]:
        first: str
        dot: str
        suffix: str
        first, dot, suffix = name.partition(".")
        scope: dict[str, set[str]]
        for scope in reversed(self.scopes):
            if first in scope:
                return {reference + dot + suffix for reference in scope[first]}
        return set()

    def visit_Attribute(self, node: ast.Attribute) -> None:
        name: str | None = dotted_name(node)
        if name is None:
            self.generic_visit(node)
            return
        self.accesses.extend(OriginAccess(node.lineno, ref) for ref in self.references(name))

    def visit_Assign(self, node: ast.Assign) -> None:
        self.visit(node.value)
        name: str | None = dotted_name(node.value)
        target: ast.expr
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.scopes[-1][target.id] = self.references(name) if name else set()

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.visit(node.annotation)
        if node.value:
            self.visit(node.value)
        if isinstance(node.target, ast.Name):
            name: str | None = dotted_name(node.value) if node.value else None
            self.scopes[-1][node.target.id] = self.references(name) if name else set()

    def visit_If(self, node: ast.If) -> None:
        self.visit(node.test)
        initial: dict[str, set[str]] = self.scopes[-1].copy()
        statement: ast.stmt
        for statement in node.body:
            self.visit(statement)
        positive: dict[str, set[str]] = self.scopes[-1]
        self.scopes[-1] = initial.copy()
        for statement in node.orelse:
            self.visit(statement)
        negative: dict[str, set[str]] = self.scopes[-1]
        self.scopes[-1] = {
            name: positive.get(name, set()) | negative.get(name, set())
            for name in positive.keys() | negative.keys()
        }

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.visit(node.args)
        decorator: ast.expr
        for decorator in node.decorator_list:
            self.visit(decorator)
        if node.returns:
            self.visit(node.returns)
        self.scopes[-1][node.name] = set()
        if self.collect_only:
            return
        locals_: dict[str, set[str]] = {
            argument.arg: set()
            for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
        }
        argument: ast.arg | None
        for argument in (node.args.vararg, node.args.kwarg):
            if argument:
                locals_[argument.arg] = set()
        self.visit_function_body(node.body, locals_)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        base: ast.expr
        for base in (*node.bases, *node.decorator_list):
            self.visit(base)
        self.scopes[-1][node.name] = set()
        if not self.collect_only:
            self.visit_scope(node.body, {}, "class")

    def visit_function_body(self, body: list[ast.stmt], bindings: dict[str, set[str]]) -> None:
        saved_scopes: list[dict[str, set[str]]] = self.scopes
        saved_kinds: list[str] = self.scope_kinds
        self.scopes = [self.module_globals] + [
            scope
            for scope, kind in zip(saved_scopes[1:], saved_kinds[1:], strict=True)
            if kind != "class"
        ]
        self.scope_kinds = ["module"] + ["function"] * (len(self.scopes) - 1)
        self.visit_scope(body, bindings, "function")
        self.scopes = saved_scopes
        self.scope_kinds = saved_kinds

    def visit_scope(self, body: list[ast.stmt], bindings: dict[str, set[str]], kind: str) -> None:
        self.scopes.append(bindings)
        self.scope_kinds.append(kind)
        statement: ast.stmt
        for statement in body:
            self.visit(statement)
        self.scopes.pop()
        self.scope_kinds.pop()


def source_accesses(module: str, path: Path) -> list[OriginAccess]:
    tree: ast.Module = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    global_bindings: SourceAccesses = SourceAccesses(
        module, path.name == "__init__.py", collect_only=True
    )
    global_bindings.visit(tree)
    visitor: SourceAccesses = SourceAccesses(
        module, path.name == "__init__.py", module_globals=global_bindings.scopes[0]
    )
    visitor.visit(tree)
    return visitor.accesses

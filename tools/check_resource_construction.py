"""Keep resource ownership in the Composition Root, including aliased imports."""

import ast
from pathlib import Path
from typing import Final

RESOURCE_OWNERS: Final[frozenset[str]] = frozenset(
    {
        "di/providers/app.py",
        "di/migrate.py",
        "di/providers/documents.py",
        "di/providers/extraction.py",
        "di/providers/clarifications.py",
        "di/providers/discussions.py",
        "di/providers/diagrams.py",
    }
)
CONTAINER_OWNERS: Final[frozenset[str]] = frozenset({"di/main.py", "di/providers/task_scope.py"})
LEGACY_CONSTRUCTORS: Final[frozenset[str]] = frozenset(
    {"AsyncSession", "create_async_engine", "async_sessionmaker", "AsyncClient"}
)
CONSTRUCTORS: Final[dict[str, frozenset[str]]] = {
    "sqlalchemy.ext.asyncio.AsyncSession": RESOURCE_OWNERS,
    "sqlalchemy.ext.asyncio.create_async_engine": RESOURCE_OWNERS,
    "sqlalchemy.ext.asyncio.async_sessionmaker": RESOURCE_OWNERS,
    "sqlalchemy.ext.asyncio.session.AsyncSession": RESOURCE_OWNERS,
    "sqlalchemy.ext.asyncio.session.async_sessionmaker": RESOURCE_OWNERS,
    "sqlalchemy.ext.asyncio.engine.create_async_engine": RESOURCE_OWNERS,
    "httpx.AsyncClient": RESOURCE_OWNERS,
    "httpx.Client": frozenset({"di/providers/app.py"}),
    "httpx._client.AsyncClient": RESOURCE_OWNERS,
    "httpx._client.Client": frozenset({"di/providers/app.py"}),
    "dishka.make_async_container": CONTAINER_OWNERS,
    "dishka.make_container": CONTAINER_OWNERS,
    "dishka.async_container.make_async_container": CONTAINER_OWNERS,
    "dishka.container.make_container": CONTAINER_OWNERS,
    "psycopg_pool.AsyncConnectionPool": frozenset({"di/providers/extraction.py"}),
    "psycopg_pool.ConnectionPool": frozenset({"di/providers/extraction.py"}),
    "psycopg_pool.pool_async.AsyncConnectionPool": frozenset({"di/providers/extraction.py"}),
    "psycopg_pool.pool.ConnectionPool": frozenset({"di/providers/extraction.py"}),
}


def import_bindings(node: ast.Import | ast.ImportFrom) -> dict[str, str]:
    if isinstance(node, ast.Import):
        return {
            alias.asname or alias.name.split(".")[0]: (
                alias.name if alias.asname else alias.name.split(".")[0]
            )
            for alias in node.names
        }
    if node.module and not node.level:
        return {alias.asname or alias.name: f"{node.module}.{alias.name}" for alias in node.names}
    return {}


def imported_names(tree: ast.Module) -> dict[str, str]:
    names: dict[str, str] = {}
    node: ast.AST
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(import_bindings(node))
    return names


def qualified_name(node: ast.expr, names: dict[str, str]) -> str:
    if isinstance(node, ast.Subscript):
        return qualified_name(node.value, names)
    if isinstance(node, ast.Name):
        return names.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return f"{qualified_name(node.value, names)}.{node.attr}"
    return ""


def constructor_owners(constructor: str) -> frozenset[str] | None:
    owners: frozenset[str] | None = CONSTRUCTORS.get(constructor)
    # Preserve the original guard for named constructors forwarded by other modules.
    if owners is None and constructor.rsplit(".", 1)[-1] in LEGACY_CONSTRUCTORS:
        return RESOURCE_OWNERS
    return owners


def forbidden_construction(source: str, relative_path: str) -> list[str]:
    tree: ast.Module = ast.parse(source)
    names: dict[str, str] = imported_names(tree)
    failures: list[str] = []
    node: ast.AST
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        constructor: str = qualified_name(node.func, names)
        owners: frozenset[str] | None = constructor_owners(constructor)
        if owners is not None and relative_path not in owners:
            failures.append(f"{relative_path}:{node.lineno}: {constructor}")
    return failures


def resource_construction_violations(source_root: Path) -> list[str]:
    failures: list[str] = []
    path: Path
    for path in sorted(source_root.rglob("*.py")):
        failures.extend(
            forbidden_construction(
                path.read_text(encoding="utf-8"), path.relative_to(source_root).as_posix()
            )
        )
    return failures


def main() -> None:
    source_root: Path = Path(__file__).resolve().parents[1] / "backend/src/solution_architect_ai"
    failures: list[str] = resource_construction_violations(source_root)
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()

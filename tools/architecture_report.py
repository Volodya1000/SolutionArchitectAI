"""Reproduce static metrics, Pydeps themes and Pyreverse capability diagrams."""

import argparse
import json
import os
import subprocess  # nosec B404
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Final

import grimp
from grimp import ImportGraph

ROOT: Final[str] = "solution_architect_ai"
ARCHITECTURE: Final[str] = f"{ROOT}.application.internal.architecture."
type Edges = dict[str, set[str]]


def reachable(edges: Edges, start: str) -> set[str]:
    visited: set[str] = set()
    pending: list[str] = list(edges.get(start, ()))
    while pending:
        node: str = pending.pop()
        if node not in visited:
            visited.add(node)
            pending.extend(edges.get(node, set()) - visited)
    return visited


def components(edges: Edges) -> list[list[str]]:
    """Strongly connected components, counted once rather than enumerating cycle paths."""
    closure: dict[str, set[str]] = {node: reachable(edges, node) for node in edges}
    remaining: set[str] = set(edges)
    result: list[list[str]] = []
    while remaining:
        node: str = min(remaining)
        component: set[str] = {
            other for other in remaining if other in closure[node] and node in closure[other]
        }
        remaining -= component | {node}
        if component:
            result.append(sorted(component | {node}))
    return result


def grouped(edges: Edges, group: Callable[[str], str]) -> Edges:
    result: Edges = {}
    source: str
    targets: set[str]
    for source, targets in edges.items():
        owner: str = group(source)
        result.setdefault(owner, set())
        target: str
        for target in targets:
            dependency: str = group(target)
            if owner != dependency:
                result[owner].add(dependency)
                result.setdefault(dependency, set())
    return result


def architecture_group(module: str) -> str:
    if module.startswith(ARCHITECTURE):
        return module.removeprefix(ARCHITECTURE).split(".")[0]
    return module


def metrics(edges: Edges) -> dict[str, object]:
    pairs: list[list[str]] = sorted(
        [source, target] for source, targets in edges.items() for target in targets
    )
    return {
        "nodes": len(edges),
        "edges": len(pairs),
        "mutual_pairs": sum(source in edges.get(target, ()) for source, target in pairs) // 2,
        "cyclic_components": components(edges),
        "dependencies": pairs,
    }


def report(*, type_checking: bool) -> dict[str, object]:
    graph: ImportGraph = grimp.build_graph(
        ROOT, cache_dir=None, exclude_type_checking_imports=not type_checking
    )
    edges: Edges = {
        module: graph.find_modules_directly_imported_by(module) for module in graph.modules
    }
    architecture: Edges = {
        source: {target for target in targets if target.startswith(ARCHITECTURE)}
        for source, targets in edges.items()
        if source.startswith(ARCHITECTURE)
    }
    feature_names: set[str] = {
        "analysis",
        "data",
        "design",
        "interactions",
        "proposals",
        "publication",
        "sketches",
        "sources",
        "workspace",
    }
    features: Edges = {
        source: {target for target in targets if architecture_group(target) in feature_names}
        for source, targets in architecture.items()
        if architecture_group(source) in feature_names
    }
    return {
        "modules": metrics(edges),
        "original_architecture_features": metrics(grouped(features, architecture_group)),
        "layers": metrics(grouped(edges, lambda module: ".".join(module.split(".")[:2]))),
        "architecture_packages": metrics(grouped(architecture, architecture_group)),
    }


def run(arguments: list[str], repository: Path, env: dict[str, str]) -> None:
    subprocess.run(arguments, cwd=repository, env=env, check=True)  # nosec B603


def diagrams(repository: Path, output: Path) -> None:
    source: Path = repository / "backend/src"
    env: dict[str, str] = {**os.environ, "PYTHONPATH": str(source)}
    theme: str
    packages: tuple[str, ...]
    for theme, packages in {
        "candidates": (
            "design",
            "data",
            "interactions",
            "evidence",
            "applicability",
            "review",
            "serialization",
        ),
        "decisions": (
            "proposals",
            "publication",
            "decisions",
            "workspace",
            "sources",
            "runtime",
            "review",
        ),
    }.items():
        run(
            [
                sys.executable,
                "-m",
                "pydeps",
                "backend/src/solution_architect_ai",
                "--noshow",
                "--no-config",
                "--max-bacon=0",
                "--noise-level=10000",
                "--max-module-depth=5",
                "--rankdir=LR",
                "--reverse",
                "--rmprefix",
                ARCHITECTURE,
                "--show-dot",
                "--dot-output",
                str(output / f"pydeps-{theme}.dot"),
                "-o",
                str(output / f"pydeps-{theme}.svg"),
                "--only",
                *(ARCHITECTURE + package for package in packages),
            ],
            repository,
            env,
        )
    protocols: str = "backend/src/solution_architect_ai/application/protocols/"
    for theme, modules in {
        "architecture-capabilities": (
            protocols + "outbound/architecture_store_protocols.py",
            protocols + "outbound/architecture_protocols.py",
        ),
        "document-capabilities": (
            protocols + "inbound/document_protocols.py",
            "backend/src/solution_architect_ai/application/services/document_service.py",
            "backend/src/solution_architect_ai/application/services/discussion_service.py",
            "backend/src/solution_architect_ai/application/services/clarification_service.py",
            "backend/src/solution_architect_ai/application/services/requirements_extraction_service.py",
            "backend/src/solution_architect_ai/application/services/brd_addendum_service.py",
            "backend/src/solution_architect_ai/application/internal/architecture/sources/source_pin_service.py",
            "backend/src/solution_architect_ai/application/internal/workflows/extraction/extraction_context_assembler.py",
        ),
    }.items():
        # The baseline predates the narrow document capabilities; the implementation is still shown.
        existing: list[str] = [module for module in modules if (repository / module).exists()]
        run(
            [
                str(Path(sys.executable).parent / "pyreverse"),
                "--only-classnames",
                "--source-roots",
                str(source),
                "-o",
                "dot",
                "-p",
                theme,
                "-d",
                str(output),
                *existing,
            ],
            repository,
            env,
        )
    for package_diagram in output.glob("packages_*.dot"):
        package_diagram.unlink()
    for dot in sorted(output.glob("*.dot")):
        for extension in ("png", "svg"):
            run(
                ["dot", f"-T{extension}", str(dot), "-o", str(dot.with_suffix("." + extension))],
                repository,
                env,
            )


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--diagrams", action="store_true")
    args: argparse.Namespace = parser.parse_args()
    repository: Path = args.repository.resolve()
    output: Path = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(repository / "backend/src"))
    result: dict[str, object] = {
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repository, text=True
        ).strip(),  # nosec B603 B607
        "runtime": report(type_checking=False),
        "including_type_checking": report(type_checking=True),
    }
    (output / "metrics.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if args.diagrams:
        diagrams(repository, output)


if __name__ == "__main__":
    main()

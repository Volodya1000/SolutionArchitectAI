"""Enforce module acyclicity independently of package grouping and layer gates."""

from graphlib import TopologicalSorter

import grimp
from grimp import ImportGraph


def test_all_backend_modules_including_type_checking_imports_are_acyclic() -> None:
    graph: ImportGraph = grimp.build_graph("solution_architect_ai", cache_dir=None)
    dependencies: dict[str, set[str]] = {
        module: graph.find_modules_directly_imported_by(module) for module in graph.modules
    }

    ordered: tuple[str, ...] = tuple(TopologicalSorter(dependencies).static_order())

    assert len(ordered) == len(graph.modules)

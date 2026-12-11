"""Measure the same parser/context production modules at both frozen revisions and HEAD."""

import ast
import json
import subprocess  # nosec B404
from hashlib import sha256
from pathlib import Path
from typing import Final

from mccabe import PathGraphingAstVisitor
from wemake_python_styleguide.logic.complexity.cognitive import cognitive_score

ROOT: Final[Path] = Path(__file__).resolve().parents[2]
SOURCE: Final[str] = "backend/src/solution_architect_ai/"
PREFIXES: Final[tuple[str, ...]] = (
    SOURCE + "infrastructure/parsers/",
    SOURCE + "application/internal/context/extraction/",
)
FILES: Final[tuple[str, ...]] = (
    SOURCE + "application/internal/context/context_models.py",
    SOURCE + "application/internal/context/context_identity.py",
    SOURCE + "application/models/inbound/model_profile.py",
    SOURCE + "infrastructure/context.py",
    SOURCE + "di/model_profiles.py",
    *(
        SOURCE + "di/providers/" + name + ".py"
        for name in ("extraction", "app", "sketches", "proposals", "chat_titles")
    ),
)
REVISIONS: Final[dict[str, str]] = {
    "main": "8d35d7d1e528196c113b389ec0509bf8a10a8338",
    "pr72": "a677394e4c421a4f4a1a5a11f8ef58c4fc4fad5b",
}


def git(*arguments: str) -> str:
    return subprocess.check_output(["git", *arguments], cwd=ROOT, text=True)  # nosec B603


def metrics(sources: dict[str, str]) -> dict[str, object]:
    cyclomatic: list[int] = []
    cognitive: list[int] = []
    for source in sources.values():
        tree: ast.Module = ast.parse(source)
        visitor: PathGraphingAstVisitor = PathGraphingAstVisitor()
        visitor.preorder(tree, visitor)
        cyclomatic.extend(graph.complexity() for graph in visitor.graphs.values())
        cognitive.extend(
            cognitive_score(node)
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        )
    return {
        "files": len(sources),
        "nonempty_noncomment_lines": sum(
            bool(line.strip()) and not line.lstrip().startswith("#")
            for source in sources.values()
            for line in source.splitlines()
        ),
        "cyclomatic_max": max(cyclomatic),
        "cognitive_max": max(cognitive),
        "cyclomatic_sum": sum(cyclomatic),
        "cognitive_sum": sum(cognitive),
        "source_sha256": {
            name: sha256(source.encode()).hexdigest() for name, source in sorted(sources.items())
        },
    }


def main() -> None:
    output: dict[str, object] = {}
    for label, revision in REVISIONS.items():
        names: list[str] = git("ls-tree", "-r", "--name-only", revision, SOURCE).splitlines()
        sources: dict[str, str] = {
            name: git("show", revision + ":" + name)
            for name in names
            if name.endswith(".py") and (name in FILES or name.startswith(PREFIXES))
        }
        output[label] = metrics(sources)
    current: dict[str, str] = {
        str(path.relative_to(ROOT)): path.read_text()
        for path in (ROOT / SOURCE).rglob("*.py")
        if str(path.relative_to(ROOT)) in FILES or str(path.relative_to(ROOT)).startswith(PREFIXES)
    }
    output["candidate"] = metrics(current)
    (ROOT / ".build/document-context/architecture.json").write_text(
        json.dumps(output, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()

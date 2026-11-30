"""Combine required CI suites, refusing incomplete or non-branch coverage inputs."""

from pathlib import Path
from typing import Final

from coverage import Coverage, CoverageData

INPUTS: Final[tuple[str, ...]] = (
    "backend-unit/unit.coverage",
    "backend-integration/integration.coverage",
)


def combine(directory: Path, output: Path) -> None:
    inputs: list[str] = [validated_input(directory / name) for name in INPUTS]
    coverage: Coverage = Coverage(config_file="backend/pyproject.toml", data_file=str(output))
    coverage.combine(data_paths=inputs, strict=True, keep=True)
    coverage.save()


def validated_input(path: Path) -> str:
    if not path.is_file() or not path.stat().st_size:
        raise RuntimeError(f"Missing required coverage input: {path}")
    data: CoverageData = CoverageData(basename=str(path))
    data.read()
    if not data.has_arcs() or not data.measured_files():
        raise RuntimeError(f"Required suite has no branch coverage: {path}")
    return str(path)


if __name__ == "__main__":
    combine(Path(".build/coverage-inputs"), Path(".build/backend.coverage"))

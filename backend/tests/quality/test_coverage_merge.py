from pathlib import Path

import pytest
from coverage import CoverageData

from tools.combine_coverage import combine


def write_data(path: Path, source: str, *, branches: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data: CoverageData = CoverageData(basename=str(path))
    if branches:
        data.add_arcs({source: [(-1, 1), (1, -1)]})
    else:
        data.add_lines({source: {1}})
    data.write()


def test_merge_retains_both_suites_and_branch_data(tmp_path: Path) -> None:
    write_data(tmp_path / "backend-unit/unit.coverage", "backend/src/unit.py")
    write_data(tmp_path / "backend-integration/integration.coverage", "backend/src/sql.py")
    output: Path = tmp_path / "combined.coverage"
    combine(tmp_path, output)
    result: CoverageData = CoverageData(basename=str(output))
    result.read()
    assert result.has_arcs()
    assert result.measured_files() == {"backend/src/unit.py", "backend/src/sql.py"}
    assert result.arcs("backend/src/sql.py") == [(-1, 1), (1, -1)]


@pytest.mark.parametrize(
    "missing", ["backend-unit/unit.coverage", "backend-integration/integration.coverage"]
)
def test_merge_rejects_a_missing_required_suite(tmp_path: Path, missing: str) -> None:
    for name in ("backend-unit/unit.coverage", "backend-integration/integration.coverage"):
        if name != missing:
            write_data(tmp_path / name, "backend/src/example.py")
    with pytest.raises(RuntimeError, match="Missing"):
        combine(tmp_path, tmp_path / "combined.coverage")


def test_merge_rejects_non_branch_input(tmp_path: Path) -> None:
    write_data(tmp_path / "backend-unit/unit.coverage", "backend/src/unit.py")
    write_data(
        tmp_path / "backend-integration/integration.coverage", "backend/src/sql.py", branches=False
    )
    with pytest.raises(RuntimeError, match="branch"):
        combine(tmp_path, tmp_path / "combined.coverage")

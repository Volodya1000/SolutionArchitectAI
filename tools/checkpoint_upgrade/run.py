"""Run genuine old-code PostgreSQL checkpoints through a newer checkout."""

import argparse
import json
import os
import re
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Final

OLD_SHA: Final[str] = "c764ecf44bcffdb587b85058ab0587c2c09ab941"


def git(checkout: Path, *args: str) -> str:
    executable: str | None = shutil.which("git")
    if executable is None:
        raise RuntimeError("Git is required")
    result: str = subprocess.check_output(  # nosec B603
        [executable, "-C", str(checkout), *args], text=True
    )
    return result.strip()


def historical_import(match: re.Match[str], checkout: Path) -> str:
    module: str = match.group(1)
    candidates: tuple[str, ...] = (
        module,
        module.replace(".di.providers.app", ".di.providers"),
        module.replace(".di.providers.", ".di."),
        module.replace(
            "infrastructure.workers.extraction_worker", "application.workflows.extraction_worker"
        ),
        module.replace(".internal", "").replace(".inbound", "").replace(".outbound", ""),
    )
    for candidate in candidates:
        if (checkout / "backend/src" / (candidate.replace(".", "/") + ".py")).exists():
            return "from " + candidate + " import"
    raise ValueError(f"Cannot locate historical import: {module}")


def run_phase(checkout: Path, phase: str, root: Path, source: str) -> None:
    env: dict[str, str] = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("SAA_") or key.startswith("SAA_DATABASE__")
    }
    env["SAA_MODE"] = "test"
    env["PYTHONPATH"] = os.pathsep.join((str(checkout / "backend/src"), str(checkout)))
    # Only the harness imports are translated. Historical product files stay untouched.
    if git(checkout, "rev-parse", "HEAD") == OLD_SHA:
        source = source.replace(
            "from solution_architect_ai.application.internal.workflows.extraction.policy import ExtractionState",
            "from solution_architect_ai.infrastructure.extraction_graph import GraphState as ExtractionState",
        )
    translated: str = re.sub(
        r"from (solution_architect_ai\.[\w.]+) import",
        lambda match: historical_import(match, checkout),
        source,
    )
    script: Path = root / f"{phase}-harness.py"
    script.write_text(translated, encoding="utf-8")
    subprocess.run(  # nosec B603
        [sys.executable, "-m", "solution_architect_ai.di.migrate"],
        cwd=checkout,
        env=env,
        check=True,
    )
    subprocess.run(  # nosec B603
        [sys.executable, str(script), phase, str(root)], cwd=checkout, env=env, check=True
    )


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-checkout", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    options: argparse.Namespace = parser.parse_args()
    if not os.environ.get("SAA_DATABASE__DATABASE", "").endswith("_test"):
        raise ValueError("Set SAA_DATABASE__DATABASE to a disposable _test database")
    checkout: Path = Path(__file__).resolve().parents[2]
    old: Path = options.old_checkout.resolve()
    root: Path = options.evidence_dir.resolve()
    if git(old, "rev-parse", "HEAD") != OLD_SHA or git(
        old, "status", "--porcelain", "--untracked-files=no"
    ):
        raise ValueError("Historical checkout must be clean at the exact supported baseline")
    if root.exists():
        raise ValueError("Evidence directory must be new")
    root.mkdir(parents=True)
    source: str = Path(__file__).with_name("phase.py").read_text(encoding="utf-8")
    tested_sha: str = git(checkout, "rev-parse", "HEAD")
    dirty: bool = bool(git(checkout, "status", "--porcelain"))
    run_phase(old, "seed", root, source)
    run_phase(checkout, "resume", root, source)
    if git(checkout, "rev-parse", "HEAD") != tested_sha:
        raise RuntimeError("Checkout HEAD changed during the upgrade test")
    report: dict[str, object] = {
        "old_sha": OLD_SHA,
        "new_sha": tested_sha,
        "new_dirty": dirty or bool(git(checkout, "status", "--porcelain")),
        "status": "all five scenarios passed",
        "scenarios": json.loads((root / "summary.json").read_text(encoding="utf-8")),
    }
    (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

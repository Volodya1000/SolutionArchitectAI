"""Run the frozen A/B/C inputs sequentially, preserving every terminal result."""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--origin", default="http://127.0.0.1:8010")
    arguments: argparse.Namespace = parser.parse_args()
    script: Path = Path(__file__).with_name("experiment.py")
    cases: tuple[tuple[str, str], ...] = (
        ("A", "docs/technical/evidence/example-live-audit/parts-i-ii.pdf"),
        ("B", "docs/technical/pilot/inputs/rooms.md"),
        ("C", "docs/technical/pilot/inputs/equipment.docx"),
    )
    for case, filename in cases:
        label: str = arguments.label + "-" + case
        subprocess.run([
            sys.executable, str(script), label, filename,
            "--state", str(arguments.state), "--origin", arguments.origin,
        ], check=True)
        result: dict[str, object] = json.loads((arguments.state / (label + ".json")).read_text(encoding="utf-8"))
        assert result["run"]["status"] not in {"queued", "running", "cancelling"}


if __name__ == "__main__":
    main()

"""Snapshot and compare a completed human decision cycle across a server restart; no LLM."""

import argparse
import json
from pathlib import Path

import httpx


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--origin", default="http://127.0.0.1:8010")
    arguments: argparse.Namespace = parser.parse_args()
    if arguments.output.exists():
        raise RuntimeError("Keep previous evidence; choose a new output")
    record: dict[str, object] = json.loads(arguments.record.read_text(encoding="utf-8"))
    api: str = record["task_api"]
    base: str = f"{api}/extractions/{record['run_id']}"
    with httpx.Client(base_url=arguments.origin, trust_env=False, timeout=30) as client:
        def get(path: str) -> dict[str, object]:
            response: httpx.Response = client.get(path)
            response.raise_for_status()
            return response.json()
        result: dict[str, object] = {
            "run": get(base), "clarifications": get(base + "/clarifications"),
            "overview": get(f"{api}/overview?run_id={record['run_id']}"),
            "trace_events": len((arguments.state / "trace.jsonl").read_text(encoding="utf-8").splitlines()),
        }
        arguments.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        view: dict[str, object] = result["clarifications"]
        assert result["run"]["status"] == "completed"
        assert not view["resume_pending"] and view["completed_cycles"]
        assert not any(q["blocking"] and q["status"] == "open" for q in view["questions"])
        for question in view["questions"]:
            if question["mandatory_conflict"]:
                assert question["mandatory_conflict_resolved"] and len(question["sources"]) >= 2
        assert view["decisions"]
        assert all(d["author"] and d["author_id"] and d["created_at"] and d["source_versions"] for d in view["decisions"])
        if arguments.compare:
            before: dict[str, object] = json.loads(arguments.compare.read_text(encoding="utf-8"))
            assert before == result, "Persisted state or real-model call count changed after restart"
        print(json.dumps({"completed": True, "decisions": len(view["decisions"]), "restart_equal": bool(arguments.compare), "llm_calls_added": 0}))


if __name__ == "__main__":
    main()

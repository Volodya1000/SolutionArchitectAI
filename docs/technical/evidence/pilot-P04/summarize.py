"""Report observed real-model cost, retaining failed analyses and missing usage."""

import argparse
import json
from pathlib import Path


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    arguments: argparse.Namespace = parser.parse_args()
    rows: list[dict[str, object]] = []
    for path in arguments.records:
        record: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
        if "run" not in record or "trace" not in record:
            continue
        run: dict[str, object] = record["run"]
        trace: list[dict[str, object]] = record["trace"]
        attributed: list[dict[str, object]] = trace
        note: str | None = None
        if path.name == "candidate-6-B.json":
            # Documented concurrent tail: raw trace remains unchanged in the source record.
            attributed = trace[3:]
            note = "First three raw events belong to C tail; see candidate-6-trace-attribution.json"
        stages: dict[str, dict[str, object]] = {}
        for event in attributed:
            stage: dict[str, object] = stages.setdefault(event["schema"], {
                "calls": 0, "seconds": 0.0, "input_tokens": 0, "output_tokens": 0,
                "usage_unavailable_calls": 0, "errors": 0,
            })
            stage["calls"] += 1
            stage["seconds"] += event["seconds"]
            if event.get("input_tokens") is None or event.get("output_tokens") is None:
                stage["usage_unavailable_calls"] += 1
            stage["input_tokens"] += event.get("input_tokens") or 0
            stage["output_tokens"] += event.get("output_tokens") or 0
            stage["errors"] += int("error_type" in event)
        rows.append({
            "file": str(path), "label": record["label"], "status": run["status"],
            "error_code": run["error_code"], "requirements": len(run["requirements"]),
            "questions": len(record["clarifications"]["questions"]),
            "workflow_requests": run["requests"], "raw_trace_events": len(trace),
            "attributed_model_calls": len(attributed),
            "input_tokens_reported": sum(item["input_tokens"] for item in stages.values()),
            "output_tokens_reported": sum(item["output_tokens"] for item in stages.values()),
            "usage_unavailable_calls": sum(item["usage_unavailable_calls"] for item in stages.values()),
            "wall_seconds": record["seconds"], "stages": stages, "attribution_note": note,
            "sha256": record["sha256"], "profile": record["profile"],
            "pipeline_versions": run["pipeline_versions"],
        })
    arguments.output.write_text(json.dumps({"transport": "real Gemini", "analyses": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps([{key: item[key] for key in ("label", "status", "attributed_model_calls", "wall_seconds")} for item in rows], ensure_ascii=False))


if __name__ == "__main__":
    main()

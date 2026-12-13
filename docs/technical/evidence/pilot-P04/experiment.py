"""Public API live experiment. Each input gets a clean task, with no oracle in model context."""

import argparse
import hashlib
import json
import time
from pathlib import Path
from uuid import uuid4

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("file", type=Path)
    parser.add_argument("--origin", default="http://127.0.0.1:8010")
    parser.add_argument("--state", type=Path, required=True)
    prior = parser.add_mutually_exclusive_group()
    prior.add_argument("--replace-record", type=Path, help="Upload a new version in the recorded task/file")
    prior.add_argument("--reuse-record", type=Path, help="Analyze the same immutable version with existing decision history")
    arguments = parser.parse_args()
    state: Path = arguments.state
    state.mkdir(parents=True, exist_ok=True)
    if (state / f"{arguments.label}.json").exists():
        raise RuntimeError("This experiment label already exists; preserve it and choose a new label")
    filename: Path = arguments.file
    mime: str = {
        ".md": "text/markdown", ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }[filename.suffix]
    with httpx.Client(base_url=arguments.origin, trust_env=False, timeout=30) as client:
        def get(url: str) -> object:
            response = client.get(url)
            response.raise_for_status()
            return response.json()

        def post(url: str, body: dict[str, object]) -> dict[str, object]:
            response = client.post(url, json=body)
            response.raise_for_status()
            return response.json()

        previous_path: Path | None = arguments.replace_record or arguments.reuse_record
        previous_record: dict[str, object] | None = (
            json.loads(previous_path.read_text(encoding="utf-8"))
            if previous_path else None
        )
        if previous_record:
            task = previous_record["task"]
        else:
            projects = get("/api/projects")
            task = post(f"/api/projects/{projects[0]['project_id']}/tasks", {
                "operation_id": str(uuid4()), "title": f"P04 {arguments.label}",
            })
        task_api = f"/api/tasks/{task['task_id']}"
        historical = (
            get(f"{task_api}/extractions/{previous_record['run_id']}") if previous_record else None
        )
        historical_clarifications = (
            get(f"{task_api}/extractions/{previous_record['run_id']}/clarifications")
            if previous_record else None
        )
        data: bytes = filename.read_bytes()
        upload_path: str = (
            f"{task_api}/documents/{previous_record['version']['file_id']}/versions"
            if previous_record else f"{task_api}/documents"
        )
        if arguments.reuse_record:
            assert previous_record["sha256"] == hashlib.sha256(data).hexdigest()
            version = previous_record["version"]
        else:
            upload = client.post(upload_path, params={
                "operation_id": str(uuid4()), "filename": filename.name,
            }, content=data, headers={"content-type": mime})
            upload.raise_for_status()
            version = upload.json()
        parsed = get(f"{task_api}/document-versions/{version['version_id']}/parsed")
        trace_file = state / "trace.jsonl"
        trace_start = len(trace_file.read_text(encoding="utf-8").splitlines()) if trace_file.exists() else 0
        started: float = time.perf_counter()
        run = post(f"{task_api}/extractions", {
            "operation_id": str(uuid4()), "version_ids": [version["version_id"]],
        })
        record: dict[str, object] = {
            "label": arguments.label, "task": task, "task_api": task_api,
            "file": str(filename), "sha256": hashlib.sha256(data).hexdigest(),
            "version": version, "parsed": parsed, "run_id": run["id"],
            "profile": get("/api/model/connection"),
        }
        result_file = state / f"{arguments.label}.json"
        result_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"label": arguments.label, "run_id": run["id"], "task_api": task_api}), flush=True)
        previous: str = ""
        while run["status"] in {"queued", "running", "cancelling"}:
            if time.perf_counter() - started > 1830:
                raise RuntimeError("Workflow deadline exceeded; inspect same run, do not resubmit")
            time.sleep(1)
            run = get(f"{task_api}/extractions/{run['id']}")
            progress = json.dumps({key: run[key] for key in ("status", "requests", "progress", "error_code")})
            if progress != previous:
                print(progress, flush=True)
                previous = progress
        record.update({
            "seconds": time.perf_counter() - started, "run": run,
            "clarifications": get(f"{task_api}/extractions/{run['id']}/clarifications"),
            "trace": [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines()[trace_start:]],
        })
        # Persist a terminal failure before checking cross-version invariants.
        result_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        if previous_record:
            after = get(f"{task_api}/extractions/{previous_record['run_id']}")
            after_clarifications = get(f"{task_api}/extractions/{previous_record['run_id']}/clarifications")
            record.update({"historical_before": historical, "historical_after": after,
                           "historical_clarifications_before": historical_clarifications,
                           "historical_clarifications_after": after_clarifications})
            result_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            assert historical == after, "Historical analysis changed after a new document version"
            assert historical_clarifications == after_clarifications, "Historical decisions changed"
            assert all(
                source["version_id"] == version["version_id"] and source["sha256"] == record["sha256"]
                for item in run["requirements"] for source in item["sources"]
            ), "New analysis mixed document versions"
            record.update({"previous_run_id": previous_record["run_id"], "historical_unchanged": True,
                           "versions": get(f"{task_api}/documents/{version['file_id']}/versions")})
        result_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"label": arguments.label, "status": run["status"], "requirements": len(run["requirements"]), "seconds": record["seconds"]}), flush=True)


if __name__ == "__main__":
    main()

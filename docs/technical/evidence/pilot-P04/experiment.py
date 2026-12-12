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

        projects = get("/api/projects")
        task = post(f"/api/projects/{projects[0]['project_id']}/tasks", {
            "operation_id": str(uuid4()), "title": f"P04 {arguments.label}",
        })
        task_api = f"/api/tasks/{task['task_id']}"
        data: bytes = filename.read_bytes()
        upload = client.post(f"{task_api}/documents", params={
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
        result_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"label": arguments.label, "status": run["status"], "requirements": len(run["requirements"]), "seconds": record["seconds"]}), flush=True)


if __name__ == "__main__":
    main()

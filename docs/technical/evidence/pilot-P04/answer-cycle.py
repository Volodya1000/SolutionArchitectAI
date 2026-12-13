"""Replay a reviewed human answer through public APIs; never supply it before a question."""

import argparse
import json
import time
from pathlib import Path
from uuid import uuid4

import httpx


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("question_id")
    parser.add_argument("answer")
    parser.add_argument("--basis", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--origin", default="http://127.0.0.1:8010")
    parser.add_argument("--resume", action="store_true")
    arguments: argparse.Namespace = parser.parse_args()
    if arguments.output.exists():
        raise RuntimeError("Preserve the previous result; choose a new output")
    record: dict[str, object] = json.loads(arguments.record.read_text(encoding="utf-8"))
    base: str = f"{record['task_api']}/extractions/{record['run_id']}"
    with httpx.Client(base_url=arguments.origin, trust_env=False, timeout=30) as client:
        def get(path: str) -> dict[str, object]:
            response: httpx.Response = client.get(path)
            response.raise_for_status()
            return response.json()

        before: dict[str, object] = get(f"{base}/clarifications")
        question: dict[str, object] = next(
            item for item in before["questions"] if item["id"] == arguments.question_id
        )
        if question["status"] != "open":
            raise RuntimeError("The question is not open; no new answer submitted")
        versions: list[dict[str, str]] = [
            {"version_id": record["version"]["version_id"], "sha256": record["sha256"]}
        ]
        body: dict[str, object] = {
            "operation_id": str(uuid4()),
            "expected_question_revision": question["revision"],
            "source_versions": versions,
            "kind": "answer", "text": arguments.answer, "basis": arguments.basis,
        }
        output: dict[str, object] = {"before": before, "command": body}

        def save() -> None:
            arguments.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

        save()
        answer_path: str = f"{base}/questions/{arguments.question_id}/answers"
        response: httpx.Response = client.post(answer_path, json=body)
        response.raise_for_status()
        decision: dict[str, object] = response.json()
        assert decision["author"] and decision["author_id"] and decision["created_at"]
        assert decision["text"] == arguments.answer
        assert decision["source_versions"] == versions
        replay: httpx.Response = client.post(answer_path, json=body)
        replay.raise_for_status()
        assert replay.json() == decision
        output.update({"decision": decision, "idempotent_replay_equal": True})
        current: dict[str, object] = get(f"{base}/clarifications")
        output["after_answer"] = current
        save()
        if arguments.resume:
            started: float = time.perf_counter()
            while any(item["status"] == "answered" and item.get("mandatory_conflict")
                      and not item.get("mandatory_conflict_resolved") for item in current["questions"]):
                if any(item["status"] == "open" and item["blocking"] for item in current["questions"]):
                    break
                if time.perf_counter() - started > 1830:
                    raise RuntimeError("Mandatory answer review did not complete; inspect the saved continuation")
                time.sleep(1)
                current = get(f"{base}/clarifications")
                output["answer_review"] = current
                save()
            command: dict[str, object] = {
                "operation_id": str(uuid4()), "source_versions": versions,
                "question_revisions": {item["id"]: item["revision"] for item in current["questions"]},
            }
            resumed: httpx.Response = client.post(f"{base}/resume", json=command)
            output.update({"resume_command": command, "resume_status": resumed.status_code,
                           "resume_response": resumed.json()})
            save()
            resumed.raise_for_status()
            started = time.perf_counter()
            while True:
                run: dict[str, object] = get(base)
                current = get(f"{base}/clarifications")
                if run["status"] not in {"queued", "running", "cancelling"} and not current["resume_pending"]:
                    break
                if time.perf_counter() - started > 1830:
                    raise RuntimeError("Existing workflow deadline exceeded; do not resubmit")
                time.sleep(1)
            output.update({"run": run, "after_resume": current,
                           "seconds": time.perf_counter() - started})
            save()
        output["overview"] = get(f"{record['task_api']}/overview?run_id={record['run_id']}")
        save()
        print(json.dumps({"decision_id": decision["decision_id"], "output": str(arguments.output)}))


if __name__ == "__main__":
    main()

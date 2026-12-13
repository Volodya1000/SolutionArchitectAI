import hashlib
import json
import sys
from pathlib import Path

import httpx

p = Path(sys.argv[1])
out = p / (sys.argv[2] + ".json")
snap = {"calls": len((p / "trace.jsonl").read_text().splitlines()), "documents": {}}
with httpx.Client(base_url="http://127.0.0.1:8010", trust_env=False) as c:
    for label in [
        "primary-A",
        "primary-B",
        "primary-C",
        "repeat-A",
        "repeat-B",
        "repeat-C",
        "B3",
        "same-C",
    ]:
        r = json.loads((p / (label + ".json")).read_text())
        task = r["task_api"]
        ver = r["version"]
        run = task + "/extractions/" + r["run_id"]
        checks = {}
        for k, url in [
            ("run", run),
            ("clarifications", run + "/clarifications"),
            ("overview", task + "/overview?run_id=" + r["run_id"]),
            ("parsed", task + "/document-versions/" + ver["version_id"] + "/parsed"),
            ("versions", task + "/documents/" + ver["file_id"] + "/versions"),
            ("content", task + "/document-versions/" + ver["version_id"] + "/content"),
        ]:
            res = c.get(url)
            res.raise_for_status()
            data = (
                res.content
                if k == "content"
                else json.dumps(res.json(), sort_keys=True).encode()
            )
            checks[k] = hashlib.sha256(data).hexdigest()
        assert checks["content"] == r["sha256"]
        snap["documents"][label] = checks
if sys.argv[2] == "restart-after":
    assert snap == json.loads((p / "restart-before.json").read_text())
out.write_text(json.dumps(snap, indent=2) + "\n")
print(sys.argv[2], snap["calls"], len(snap["documents"]))

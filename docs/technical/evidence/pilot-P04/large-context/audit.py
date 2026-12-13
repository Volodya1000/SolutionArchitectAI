"""Verify saved pins and summarize observed provider usage from a single stand."""

import gzip
import json
import sys
from collections import Counter
from pathlib import Path

directory = Path(__file__).resolve().parent
state = Path(sys.argv[1]) if len(sys.argv) > 1 else None
archive = (
    {}
    if state
    else json.loads(gzip.decompress((directory / "analyses.json.gz").read_bytes()))
)


def read(label):
    if state:
        return json.loads((state / (label + ".json")).read_text())
    return archive["final/" + label]


fresh = [f"{series}-{case}" for series in ("primary", "repeat") for case in "ABC"]
labels = fresh + ["B3", "same-C"]
if state:
    traces = [
        json.loads(line) for line in (state / "trace.jsonl").read_text().splitlines()
    ]
else:
    traces = [t for label in labels for t in read(label)["trace"]]
    traces.extend(json.loads((directory / "answer-reviews.json").read_text()))


def usage(events):
    return dict(
        calls=len(events),
        input=sum(t.get("input_tokens") or 0 for t in events),
        output=sum(t.get("output_tokens") or 0 for t in events),
        missing_usage=sum(
            t.get("input_tokens") is None or t.get("output_tokens") is None
            for t in events
        ),
        corrections=sum(len(t["messages"]) > 2 for t in events),
        seconds_provider=round(sum(t["seconds"] for t in events), 2),
    )


def verify_sources(rec):
    doc = rec["parsed"]
    fragments = {i["fragment_id"]: i for i in doc["fragments"]}
    for row in rec["run"]["requirements"]:
        assert (
            row["original_text"]
            == row["normalized_text"]
            == "\n".join(source["quote"] for source in row["sources"])
        )
    pins = 0
    for item in rec["run"]["requirements"] + rec["clarifications"]["questions"]:
        for source in item["sources"]:
            fragment = fragments[source["fragment_id"]]
            assert (
                source["status"] == "verified"
                and source["quote"]
                and source["quote"] in fragment["text"]
            )
            assert source["locator"] == fragment["locator"]
            assert all(
                source[key] == doc[key] for key in ["version_id", "file_id", "sha256"]
            )
            pins += 1
    return pins


records = {}
other = {t["at"]: t for t in traces}
for label in labels:
    r = read(label)
    run = r["run"]
    for t in r["trace"]:
        assert other.pop(t["at"]) == t
    assert len(r["trace"]) == run["requests"]
    records[label] = dict(
        run_id=run["id"],
        status=run["status"],
        coverage=run["coverage"],
        parts=run["progress"]["total_parts"],
        rows=len(run["requirements"]),
        verified=verify_sources(r),
        history_equal=r.get("historical_unchanged"),
        questions=[
            dict(
                id=q["id"],
                status=q["status"],
                blocking=q["blocking"],
                targets=[
                    n
                    for n, x in enumerate(run["requirements"], 1)
                    if x["id"] in q["requirement_ids"]
                ],
            )
            for q in r["clarifications"]["questions"]
        ],
        wall=round(r["seconds"], 2),
        **usage(r["trace"]),
        stages=Counter(t["schema"] for t in r["trace"]),
    )

for series in ("primary", "repeat"):
    done = read(series + "-deadline")
    assert done["run"]["status"] == "completed"
    view = done["after_resume"]
    assert len(view["decisions"]) == 2 and len(view["questions"]) == 2
    for key in ("issue", "deadline"):
        receipt = read(series + "-" + key)
        answer = receipt["decision"]
        assert receipt["idempotent_replay_equal"] and answer in view["decisions"]
        q = next(
            item for item in view["questions"] if item["id"] == answer["question_id"]
        )
        assert q["status"] == "answered" and q["mandatory_conflict_resolved"] == (
            key == "deadline"
        )
        assert set(answer["requirement_ids"]) == set(q["requirement_ids"])
again = read("same-C")
assert again["version"] == read("primary-C")["version"]
assert again["historical_unchanged"] and read("B3")["historical_unchanged"]
assert (
    again["clarifications"]["decisions"]
    == read("primary-deadline")["after_resume"]["decisions"]
)
assert all(
    item["status"] == "answered" for item in again["clarifications"]["questions"]
)
assert len(traces) == len({t["at"] for t in traces})
result = dict(
    profile=read("version"),
    runs=records,
    series=usage([t for l in fresh if l in records for t in read(l)["trace"]]),
    other=usage(list(other.values())),
    total=usage(traces),
    stages={
        stage: usage([t for t in traces if t["schema"] == stage])
        for stage in sorted({t["schema"] for t in traces})
    },
)
print(json.dumps(result, indent=2, ensure_ascii=False))

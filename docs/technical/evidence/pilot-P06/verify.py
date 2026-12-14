"""Offline integrity checks for the archived P06 run. No API or model access."""

import gzip
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).parent
REPORT = json.loads((ROOT / "results.json").read_bytes())


def load(name):
    raw = (ROOT / name).read_bytes()
    assert sha256(raw).hexdigest() == REPORT["sha256"][name]
    return json.loads(gzip.decompress(raw))


def check_attempts():
    calls = load("gemini.json.gz")
    assert len(calls) == REPORT["totals"]["calls"] == 16
    for token in ("input_tokens", "output_tokens"):
        assert sum(call["result"][token] for call in calls) == REPORT["totals"][token]
    n = 0
    for attempt in REPORT["attempts"]:
        tag = attempt["id"]
        assert n + 1 == attempt["first_call"]
        assert workflow[tag + "-basis"]["same"]
        for _ in range(attempt["calls"]):
            call = calls[n]
            assert call["profile"] == REPORT["profile"]
            assert call["sha"] == attempt["sha"]
            assert call["schema_version"] == attempt["schema"]
            prompt = json.loads(call["messages"][1])
            assert prompt["request"] == workflow[tag + "-start-command"]["request_text"]
            n += 1
    assert n == len(calls)
    explanation = workflow["explain-reviewed"]
    assert not explanation["diff"] and not explanation["candidate_digest"]
    assert "ARCH-02" in explanation["rationale"]
    assert any("ARCH-02" in e["quote"] for e in explanation["evidence"])
    for tag, retry in (("reject", "two"), ("refuse", "path"), ("decline", "redo")):
        decision = workflow[tag + "-decision"]
        assert (
            decision["status"] == "rejected"
            and workflow[tag + "-decision-command"]["reason"]
        )
        assert (
            workflow[retry + "-start-command"]["parent_proposal_id"]
            == decision["proposal_id"]
        )


def check_projection(snapshot, draft):
    digest = sha256(draft["canonical_json"].encode()).hexdigest()
    canonical = json.loads(draft["canonical_json"])
    assert canonical.pop("format_id") and canonical.pop("schema_version")
    assert canonical == draft["model"]
    src = {"kind": "draft", "version": draft["version"], "digest": digest}
    assert snapshot["source"] == src
    nodes = []
    for name, rows, kind in (
        ("data", "flows", "data_flow"),
        ("interactions", "interactions", "interaction"),
    ):
        matrix, view = snapshot[name]["matrix"], snapshot[name]["view"]
        assert matrix["source"] == view["source"] == src
        assert matrix["model_digest"] == view["model_digest"] == digest
        nodes.append({node["entity_id"] for node in view["projection"]["nodes"]})
        edges = view["projection"]["edges"]
        assert {e["kind"] for e in edges} == {kind}
        assert {e["entity_id"] for e in edges} == {r["id"] for r in matrix[rows]}
    assert nodes[0] & nodes[1] == set(snapshot["common"]) != set()
    return digest


def check_case(key, meta):
    sample = snapshots[key]
    before, after = sample["before"], sample["after"]
    for field in ("snapshot", "git", "catalogue", "receipt", "task"):
        assert before[field] == after[field]
    for capture in (before, after):
        assert capture["oldEqualsInput"] and capture["receiptEqual"] and capture["noV4"]
        assert capture["amendedCommand"] == 409 and capture["otherTask"] == 404
    old, new = sample["input"]["draft"], sample["accepted"]
    assert old["version"] == 2 and new["version"] == 3
    for v in ("2", "3"):
        for p in ("data", "interactions"):
            a, b = before["versions"][v][p], after["versions"][v][p]
            assert a["matrix"] == b["matrix"]
            assert a["view"]["projection"] == b["view"]["projection"]
    basis = check_projection(after["versions"]["2"], old)
    digest = check_projection(after["versions"]["3"], new)
    receipt = workflow[meta["receipt"]]
    reviewed = workflow[meta["child"] + "-reviewed"]
    assert (
        reviewed["parent_proposal_id"]
        == workflow[meta["parent"] + "-reviewed"]["proposal_id"]
    )
    assert reviewed["candidate_digest"] == receipt["accepted_digest"] == digest
    assert receipt["base_digest"] == basis and receipt["accepted_version"] == 3
    assert (
        receipt["observed_head"] == sample["input"]["task"]["head_sha"] == after["git"]
    )
    assert (
        reviewed["review_digest"]
        == workflow[meta["receipt"] + "-command"]["expected_review_digest"]
    )
    assert reviewed["diff"] == receipt["diff"] == after["receipt"]["diff"]
    assert receipt["decision_actor_id"] and receipt["decided_at"]
    for group in ("objects", "relationships"):
        initial = {r["id"]: r for r in old["model"][group]}
        final = {r["id"]: r for r in new["model"][group]}
        assert initial.keys() <= final.keys()
        changed = {k for k, r in final.items() if r != initial.get(k)}
        assert changed == {
            row["path"].split("/")[1].split(".")[0]
            for row in receipt["diff"]
            if row["path"].startswith(group + "/")
        }
        assert final.keys() - changed == set(after["catalogue"][group]["unchanged"])
    return {r["name"]: r for r in new["model"]["relationships"]}


def paired(edges, call, response):
    request, flow = edges[call], edges[response]
    assert flow["semantics"]["interaction_id"] == request["id"]
    assert flow["source_id"] == request["target_id"]
    assert flow["target_id"] == request["source_id"]


def check_repairs():
    report = json.loads((ROOT / "repair.json").read_bytes())
    models = json.loads(gzip.decompress((ROOT / "repair-v3.json.gz").read_bytes()))
    for key, manual, ai in (
        ("A5", ("Данные о продажах", "Чтение справочника"), "Чтение данных для сводки"),
        ("C4", ("Сообщение о резерве", "Вызов резервирования"), "Складская система"),
    ):
        case = report[key]
        assert case["start"]["status"] == "ready"
        assert (
            case["start"] == case["stored"] == case["replay"] == case["after_restart"]
        )
        assert (
            sha256(models[key].encode()).hexdigest() == case["candidate"] == case["v3"]
        )
        model = json.loads(models[key])
        items = {i["name"]: i for i in model["objects"] + model["relationships"]}
        adjustment = workflow[key[0].lower() + "Edit-start-command"]["adjustment"]
        (decision,) = (
            d
            for d in model["decisions"]
            if d["proposal"].startswith(adjustment["rationale"])
        )
        assert decision["alternative"].startswith(adjustment["alternative"])
        assert case["editor"] != case["accepted_by"]
        for item in (decision, *(items[name] for name in manual)):
            origin = item["provenance"]
            assert (origin["kind"], origin["author"]) == ("manual", case["editor"])
        original = items[ai]["provenance"]
        assert (original["kind"], original["author"]) == (
            "ai",
            "ArchitectureDesignAgent",
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    workflow = load("workflow.json.gz")
    snapshots = load("snapshots.json.gz")
    check_attempts()
    check_repairs()
    a = check_case("A5", REPORT["accepted"]["A5"])
    c = check_case("C4", REPORT["accepted"]["C4"])
    paired(a, "Запрос справочника", "Чтение справочника")
    paired(a, "Запрос отчётности", "Чтение данных для сводки")
    paired(c, "Запрос остатков", "Чтение остатков")
    paired(c, "Вызов выдачи", "Возврат результата выдачи")
    b = snapshots["B2"]["data"]
    directory = "Корпоративный справочник"
    assert [
        f["access_mode"] for f in b["flows"] if f["source"]["name"] == directory
    ] == ["read"]
    assert all(f["target"]["name"] != directory for f in b["flows"])
    booking = next(d for d in b["data_sets"] if d["name"] == "Запись о бронировании")
    assert booking["storage"]["name"] == "Хранилище броней"
    assert any(
        f["target"]["id"] == booking["storage"]["id"]
        and f["access_mode"] == "write"
        and booking["id"] in {d["id"] for d in f["data_sets"]}
        for f in b["flows"]
    )
    a_objects = {r["name"]: r for r in snapshots["A5"]["accepted"]["model"]["objects"]}
    message, rows = a_objects["Данные о продажах"], a_objects["Рабочие продажи"]
    assert message["storage_id"] == a_objects["Корпоративный брокер"]["id"]
    assert message["owner_id"] == a_objects["Система продаж"]["id"]
    assert rows["storage_id"] == a_objects["Хранилище данных"]["id"]
    assert rows["owner_id"] == a_objects["Компонент загрузки"]["id"]
    assert a["Публикация продаж"]["source_id"] == message["owner_id"]
    assert a["Публикация продаж"]["target_id"] == message["storage_id"]
    assert message["id"] in a["Чтение продаж"]["semantics"]["data_ids"]
    for name in ("Запись в БД", "Чтение данных для сводки"):
        payload = a[name]["semantics"]["data_ids"]
        assert rows["id"] in payload and message["id"] not in payload
    assert (
        c["Возврат результата выдачи"]["semantics"]["data_ids"]
        != c["Фиксация выдачи"]["semantics"]["data_ids"]
    )
    assert (
        c["Передача сообщения о резерве"]["semantics"]["interaction_id"]
        == c["Отправка сообщения о резерве"]["id"]
    )
    print("P06 OK")

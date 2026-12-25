"""Local fake LLM for the P08 API scenario, only on a disposable runtime."""

import gzip
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Final

from tools.fake_llm import server
from tools.fake_llm.design import dialogue_answer, request_manifest

ARCHIVE: Final[Path] = (
    Path(__file__).parents[1] / "pilot-P04/large-context/analyses.json.gz"
)
with gzip.open(ARCHIVE) as stream:
    trace: list[dict[str, object]] = json.load(stream)["final/primary-A"]["trace"]
    expected: list[dict[str, str]] = json.loads(list(trace[0]["messages"])[-1])[
        "fragments"
    ]


def initial(deadline: str, reading: str) -> dict[str, object]:
    def item(key: str, name: str, purpose: str, ref: str) -> dict[str, object]:
        return {"key": key, "name": name, "purpose": purpose, "refs": [ref]}

    def component(key: str, name: str, purpose: str, ref: str) -> dict[str, object]:
        return {
            **item(key, name, purpose, ref),
            "kind": "component",
            "origin": "proposed_new",
            "existence_quote": None,
        }

    return {
        "tag": "propose_initial_architecture",
        "system": item(
            "system",
            "Отчётность по продажам",
            "Подготовка сводок по подразделениям.",
            reading,
        ),
        "exclusions": "Пилотный срез загрузки и чтения.",
        "rationale": "Разделяем загрузку справочника и чтение данных отчётности.",
        "alternative": {
            "compliant_mechanism": "Единый обработчик.",
            "tradeoff_and_switch_condition": (
                "Подходит, если загрузка не мешает чтению отчётности."
            ),
        },
        "consequences": "При едином обработчике загрузка может задержать чтение.",
        "constraints": [
            {
                "rule": "Доступность выгрузки к 05:45 не гарантирует готовность справочника.",
                "observable_effect": "Срок готовности проверяется отдельно от старта загрузки.",
            }
        ],
        "unknowns": ["Нужен замер времени ответа."],
        "participants": [
            component(
                "catalog",
                "Адаптер справочника",
                "Получает выгрузку подразделений.",
                deadline,
            ),
            component(
                "loader",
                "Загрузчик",
                "Начинает загрузку ежедневно в 06:00 UTC.",
                deadline,
            ),
            component(
                "store",
                "Хранилище отчётности",
                "Хранит продажи по подразделениям.",
                reading,
            ),
            component(
                "report", "Сервис отчётности", "Формирует сводку за день.", reading
            ),
        ],
        "datasets": [
            {
                **item("directory", "Справочник", "Подразделения.", deadline),
                "owner": "catalog",
                "storage": "catalog",
                "specified_fields": [],
            },
            {
                **item(
                    "sales",
                    "Данные отчётности",
                    "Продажи и суммы по подразделениям.",
                    reading,
                ),
                "owner": "store",
                "storage": "store",
                "specified_fields": [],
            },
        ],
        "routes": [
            {
                **item(
                    "delivery",
                    "Передача справочника",
                    "Ежедневная загрузка в 06:00 UTC.",
                    deadline,
                ),
                "call_path": ["loader", "catalog"],
                "data": ["directory"],
                "operation": "read",
                "query_inputs": [],
                "invocation": item(
                    "fetch", "Запрос справочника", "Загрузка в 06:00 UTC.", deadline
                ),
            },
            {
                **item("summary", "Чтение продаж", "Продажи за день.", reading),
                "call_path": ["report", "store"],
                "data": ["sales"],
                "operation": "read",
                "query_inputs": [],
                "invocation": item("query", "Запрос продаж", "Чтение для сводки.", reading),
            },
        ],
        "assumptions": [],
    }


def answer(body: object) -> str:
    payload: dict[str, object] | None = request_manifest(body)
    if payload is None:
        if server.clarification_payload(body) is not None:
            return '{"questions":[]}'
        fragments: list[dict[str, str]] = server.document_fragments(body)
        if fragments != [
            {"fragment_id": v["fragment_id"], "text": v["text"]} for v in expected
        ]:
            raise ValueError(
                f"Expected complete A input, got {len(fragments)} fragments"
            )
        return str(trace[1]["response"])
    facts: object = payload["requirements"]
    if not isinstance(facts, dict):
        raise ValueError("Missing facts")
    deadline: str = next(k for k, v in facts.items() if "06:15" in str(v))
    reading: str = next(k for k, v in facts.items() if "R-04" in str(v))
    if payload["contract"] == "initial-design/v1":
        return json.dumps({"result": initial(deadline, reading)}, ensure_ascii=False)
    result: dict[str, object] = dialogue_answer(payload)
    result.update(
        calls=[],
        rationale="Указать предельный срок, сохранив старт в 06:00 UTC.",
        unknowns=["Готовность перед обработкой продаж требует отдельной проверки."],
    )
    flows: object = result["flows"]
    if isinstance(flows, list):
        flows[0].update(
            readiness="06:15 UTC",
            purpose="Ежедневная загрузка в 06:00 UTC.",
            refs=[deadline],
        )
    return json.dumps({"result": result}, ensure_ascii=False)


if __name__ == "__main__":
    server.structured_answer = answer
    ThreadingHTTPServer(("127.0.0.1", 58001), server.Handler).serve_forever()

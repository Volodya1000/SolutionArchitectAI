"""Minimal synthetic sketch responses for the local Compose simulator."""

import json
from typing import TypedDict

from tools.fake_llm.design import Citation


class Participant(TypedDict):
    id: str
    label: str
    kind: str
    description: str
    evidence: list[Citation]


def first_citation(sources: object) -> Citation | None:
    if not isinstance(sources, list) or not sources:
        return None
    source: object = sources[0]
    if not isinstance(source, dict):
        return None
    reference: object = source.get("ref")
    text: object = source.get("text")
    if not isinstance(reference, str) or not isinstance(text, str) or not text.strip():
        return None
    return {"ref": reference, "quote": text.strip()[:120]}


def sketch_answer(payload: dict[str, object]) -> str | None:
    operation: object = payload.get("operation")
    kind: object = payload.get("kind")
    if operation not in ("create_sketch", "revise_sketch") or kind not in (
        "data_flow",
        "intersystem",
    ):
        return None
    citation: Citation | None = first_citation(payload.get("sources"))
    if citation is None:
        return None
    evidence: list[Citation] = [citation]
    nodes: list[Participant] = [
        Participant(id=key, label=label, kind="system", description=label, evidence=evidence)
        for key, label in (
            ("upstream", "Демонстрационный источник"),
            ("consumer", "Демонстрационный потребитель"),
        )
    ]
    flow: bool = kind == "data_flow"
    label: str = "Передача данных" if flow else "Запрос данных"
    instruction: object = payload.get("architect_instruction")
    condition: str = ""
    if operation == "revise_sketch" and isinstance(instruction, str):
        condition = instruction.strip()[:300]
    return json.dumps(
        {
            "kind": kind,
            "title": "Пример потока данных" if flow else "Пример вызова системы",
            "nodes": nodes,
            "edges": [
                {
                    "id": "exchange",
                    "kind": "flow" if flow else "call",
                    "source": "upstream" if flow else "consumer",
                    "target": "consumer" if flow else "upstream",
                    "label": label,
                    "condition": condition,
                    "evidence": evidence,
                }
            ],
            "notes": ["Демонстрационный ответ локального симулятора fake-chat."],
        },
        ensure_ascii=False,
    )

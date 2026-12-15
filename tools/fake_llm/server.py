"""Deterministic OpenAI-compatible endpoint. Test controls require the fake profile."""

import json
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event
from typing import Final, Literal, TypedDict

from tools.fake_llm.assumptions import assumption_candidate
from tools.fake_llm.design import design_answer
from tools.fake_llm.sketches import sketch_answer
from tools.fake_llm.titles import TITLE_CONTROLS, title_answer, title_request

LISTEN_HOST: Final[str] = "0.0.0.0"  # nosec B104
HELD_ANSWERS: Final[dict[str, Event]] = {}
MODEL: Final[str] = "fake-chat"
MANDATORY_CONFLICT_MARKER: Final[str] = "[clarification:mandatory-conflict]"
type FinishReason = Literal["length", "stop"]


def configured_port(value: str = "8000") -> int:
    port: int = int(value)
    if not 1 <= port <= 65535:
        raise ValueError("FAKE_LLM_PORT must be between 1 and 65535")
    return port


class CompletionChoice(TypedDict):
    index: int
    delta: dict[str, str]
    finish_reason: FinishReason | None


class CompletionChunk(TypedDict):
    id: str
    object: str
    created: int
    model: str
    choices: list[CompletionChoice]


def last_prompt(body: object) -> str:
    if not isinstance(body, dict):
        raise ValueError("Expected a request object")
    messages: object = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("Expected at least one message")
    last: object = messages[-1]
    if not isinstance(last, dict):
        raise ValueError("Expected a message object")
    prompt: object = last.get("content")
    if not isinstance(prompt, str):
        raise ValueError("Expected text message content")
    return prompt


def document_fragments(body: object) -> list[dict[str, str]]:
    if not isinstance(body, dict):
        return []
    messages: object = body.get("messages")
    if not isinstance(messages, list):
        return []
    return [fragment for message in messages for fragment in message_fragments(message)]


def message_fragments(message: object) -> list[dict[str, str]]:
    if not isinstance(message, dict):
        return []
    content: object = message.get("content")
    if not isinstance(content, str):
        return []
    try:
        payload: object = json.loads(content)
    except ValueError:
        return []
    if not isinstance(payload, dict):
        return []
    values: object = payload.get("fragments")
    if not isinstance(values, list):
        return []
    return [item for value in values if (item := text_fragment(value)) is not None]


def text_fragment(value: object) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    identifier: object = value.get("fragment_id")
    content: object = value.get("text")
    if isinstance(identifier, str) and isinstance(content, str):
        return {"fragment_id": identifier, "text": content}
    return None


def controlled_conflict_evidence(
    fragments: list[dict[str, str]],
) -> list[dict[str, str]]:
    if not any(MANDATORY_CONFLICT_MARKER in fragment["text"] for fragment in fragments):
        return []
    return [
        {"fragment_id": fragment["fragment_id"], "quote": fragment["text"][:2000]}
        for fragment in fragments
        if fragment["text"].strip() and MANDATORY_CONFLICT_MARKER not in fragment["text"]
    ][:2]


def conflict_assessment_answer(body: object) -> str:
    conflict_evidence: list[dict[str, str]] = controlled_conflict_evidence(document_fragments(body))
    return json.dumps(
        {
            "status": "confirmed" if len(conflict_evidence) == 2 else "candidate",
            "reason": "Требование противоречит обязательному правилу. Требуется фактическое урегулирование."
            if len(conflict_evidence) == 2
            else "Недостаточно исходных утверждений для подтверждения конфликта",
            **(
                {
                    "evidence_fragment_ids": [item["fragment_id"] for item in conflict_evidence]
                    if len(conflict_evidence) == 2
                    else []
                }
                if schema_property_requested(body, "evidence_fragment_ids")
                else {"evidence": conflict_evidence if len(conflict_evidence) == 2 else []}
            ),
        },
        ensure_ascii=False,
    )


def extracted_requirements(body: object) -> str:
    if schema_field_requested(body, "source_fragment_ids"):
        return extractive_inventory(body)
    evidence: list[dict[str, str]] = controlled_conflict_evidence(document_fragments(body))
    if len(evidence) == 2:
        return json.dumps(
            {
                "requirements": [],
                "gaps": [],
                "contradictions": [
                    {
                        "description": "Требование противоречит обязательному правилу",
                        "evidence": evidence,
                    }
                ],
                **controlled_inventory(body),
            },
            ensure_ascii=False,
        )
    requirements: list[dict[str, object]] = []
    fragment: dict[str, str]
    for fragment in document_fragments(body):
        text: str = fragment["text"]
        if text.strip():
            quote: str = text[:2000]
            requirements.append(
                {
                    "category": "non_functional"
                    if "NFR" in text or "SLA" in text
                    else "functional",
                    "original_text": quote,
                    "normalized_text": quote,
                    "evidence": [{"fragment_id": fragment["fragment_id"], "quote": quote}],
                }
            )
    return json.dumps(
        {
            "requirements": requirements,
            "gaps": [],
            "contradictions": [],
            **controlled_inventory(body),
        },
        ensure_ascii=False,
    )


def classify_rows(body: object, inventory: str) -> str:
    data: dict[str, list[dict[str, object]]] = json.loads(inventory)
    rows: list[dict[str, object]] = data["requirements"]
    rows.extend(
        {"category": "author_or_revision", "source_fragment_ids": [item["fragment_id"]]}
        for item in document_fragments(body)
        if MANDATORY_CONFLICT_MARKER in item["text"]
    )
    return json.dumps({"rows": rows, "contradictions": data["contradictions"]})


def extractive_inventory(body: object) -> str:
    fragments: list[dict[str, str]] = document_fragments(body)
    conflicting: list[dict[str, str]] = controlled_conflict_evidence(fragments)
    grouped: dict[str, list[dict[str, str]]] = {}
    for fragment in fragments:
        grouped.setdefault(fragment["fragment_id"].split(":", 1)[0], []).append(fragment)
    inventory: str = json.dumps(
        {
            "requirements": []
            if conflicting
            else [
                {
                    "category": "non_functional"
                    if any(
                        "NFR" in fragment["text"] or "SLA" in fragment["text"] for fragment in group
                    )
                    else "functional",
                    "source_fragment_ids": [
                        fragment["fragment_id"] for fragment in group[start : start + 20]
                    ],
                }
                for group in grouped.values()
                if not any(MANDATORY_CONFLICT_MARKER in fragment["text"] for fragment in group)
                for start in range(0, len(group), 20)
            ],
            "contradictions": [
                {"source_fragment_ids": [item["fragment_id"] for item in conflicting]}
            ]
            if conflicting
            else [],
            **controlled_inventory(body),
        },
        ensure_ascii=False,
    )

    return classify_rows(body, inventory) if schema_field_requested(body, "rows") else inventory


def controlled_inventory(body: object) -> dict[str, object]:
    # The controlled conflict marker is test metadata. Older extraction schemas
    # must continue receiving their exact legacy wire shape.
    if not isinstance(body, dict):
        return {}
    messages: object = body.get("messages")
    if not native_inventory_requested(body) and (
        not isinstance(messages, list)
        or not any(
            isinstance(message, dict)
            and message.get("role") == "system"
            and isinstance(message.get("content"), str)
            and '"non_requirement_fragments"' in str(message["content"])
            for message in messages
        )
    ):
        return {}
    return {
        "non_requirement_fragments": [
            {
                "fragment_id": fragment["fragment_id"],
                "kind": "author_or_revision",
                "reason": "Deterministic adapter control metadata",
            }
            for fragment in document_fragments(body)
            if MANDATORY_CONFLICT_MARKER in fragment["text"]
        ]
    }


def native_inventory_requested(body: dict[str, object]) -> bool:
    return native_schema_property(body, "non_requirement_fragments")


def native_schema_property(body: dict[str, object], name: str) -> bool:
    schema: object = body.get("response_format")
    for key in ("json_schema", "schema", "properties"):
        if not isinstance(schema, dict):
            return False
        schema = schema.get(key)
    return isinstance(schema, dict) and name in schema


def schema_property_requested(body: object, name: str) -> bool:
    if not isinstance(body, dict):
        return False
    messages: object = body.get("messages")
    return native_schema_property(body, name) or (
        isinstance(messages, list)
        and any(
            isinstance(message, dict)
            and message.get("role") == "system"
            and isinstance(message.get("content"), str)
            and f'"{name}"' in str(message["content"])
            for message in messages
        )
    )


def schema_field_requested(body: object, name: str) -> bool:
    if not isinstance(body, dict):
        return False
    return schema_property_requested(body, name) or f'"{name}"' in json.dumps(
        body.get("response_format", {})
    )


def compact_check(body: object, verdict: dict[str, object]) -> str:
    payload: dict[str, object] = next(
        item for item in request_payloads(body) if item.get("role") == "clarification_review"
    )
    subject: dict[str, object] = (
        payload["question"] if isinstance(payload["question"], dict) else {}
    )
    fragments: list[dict[str, str]] = document_fragments(body)
    keys: list[str] = decision_subject_identifiers(subject, fragments)
    later: bool = any("[clarification:nonblocking]" in fragment["text"] for fragment in fragments)
    return json.dumps(
        {
            "checks": [
                {
                    "outcome": "answered"
                    if verdict["resolved"]
                    else "later"
                    if later
                    else "required",
                    "reason": verdict["reason"],
                    "evidence_fragment_ids": keys,
                    "answer_decision_ids": verdict.get("answer_decision_ids", []),
                }
            ]
        },
        ensure_ascii=False,
    )


def question_review_answer(body: object, verdict: dict[str, object]) -> str:
    if schema_field_requested(body, "checks"):
        return compact_check(body, verdict)
    if schema_field_requested(body, "component_index"):
        return decision_review_answer(body, verdict)
    if schema_property_requested(body, "blocking_justified"):
        verdict.update({"relevance": "business_decision", "blocking_justified": True})
    if schema_property_requested(body, "evidence_fragment_ids"):
        evidence: object = verdict.pop("evidence", [])
        verdict["evidence_fragment_ids"] = (
            [item["fragment_id"] for item in evidence if isinstance(item, dict)]
            if isinstance(evidence, list)
            else []
        )
    return json.dumps(verdict, ensure_ascii=False)


def decision_review_answer(body: object, verdict: dict[str, object]) -> str:
    payload: dict[str, object] = next(
        item for item in request_payloads(body) if item.get("role") == "clarification_review"
    )
    fragments: list[dict[str, str]] = document_fragments(body)
    subject: dict[str, object] = (
        payload["question"] if isinstance(payload["question"], dict) else {}
    )
    identifiers: list[str] = decision_subject_identifiers(subject, fragments)
    blocking: bool = not any(
        "[clarification:nonblocking]" in fragment["text"] for fragment in fragments
    )
    evidence: object = verdict.get("evidence", [])
    answer_sources: list[str] = (
        [str(item["fragment_id"]) for item in evidence if isinstance(item, dict)]
        if isinstance(evidence, list)
        else []
    )
    resolved: bool = verdict.get("resolved") is True
    result: dict[str, object] = {
        "resolved": resolved,
        "reason": verdict["reason"],
        "evidence_fragment_ids": answer_sources
        if resolved and not verdict.get("answer_decision_ids")
        else [],
        "answer_decision_ids": verdict.get("answer_decision_ids", []),
        "decisions": []
        if resolved
        else [
            {
                "component_index": 0,
                "decision": {
                    "gap_key": "query:outside-window",
                    "text": subject.get("text", "Какое правило применяется?"),
                    "basis": subject.get("basis", "Правило не определено"),
                    "dependent_decision": subject.get("dependent_decision", "Обработка запроса"),
                    "blocking": blocking,
                    "subject_fragment_ids": identifiers,
                },
                "in_scope": True,
                "premise_supported": True,
                "answer_present": False,
                "design_dependency": "blocking" if blocking else "nonblocking",
                "reason": "Требуется исходное решение",
                "evidence_fragment_ids": identifiers,
            }
        ],
    }
    if schema_field_requested(body, "assessments"):
        result.pop("decisions")
        result["assessments"] = (
            []
            if resolved
            else fixed_assessments(payload.get("components", []), identifiers, blocking)
        )
    return json.dumps(authority_review_output(body, result), ensure_ascii=False)


def authority_review_output(body: object, result: dict[str, object]) -> dict[str, object]:
    if not schema_field_requested(body, "needs"):
        return result
    return {
        **result,
        "needs": []
        if result.get("resolved") is True
        else fixed_need_proofs(result.get("assessments", result.get("decisions"))),
    }


def decision_subject_identifiers(
    subject: dict[str, object], fragments: list[dict[str, str]]
) -> list[str]:
    supplied: object = subject.get("subject_fragment_ids")
    if isinstance(supplied, list) and supplied:
        return [item for item in supplied if isinstance(item, str)]
    return [
        fragment["fragment_id"]
        for fragment in fragments
        if MANDATORY_CONFLICT_MARKER not in fragment["text"]
    ][:1]


def fixed_need_proofs(components: object) -> list[dict[str, object]]:
    if not isinstance(components, list):
        return []
    return [
        {
            "component_index": component["component_index"],
            "authority": "stakeholder",
            "requires_stakeholder_choice": True,
            "minimum_compliant_behavior": "The explicit incomplete rule needs the owner's response policy.",
            "reason": "The missing response is a business decision in the controlled fixture.",
        }
        for component in components
        if isinstance(component, dict)
    ]


def fixed_assessments(
    components: object, identifiers: list[str], blocking: bool
) -> list[dict[str, object]]:
    if not isinstance(components, list):
        return []
    return [
        {
            "component_index": component["component_index"],
            "in_scope": True,
            "premise_supported": True,
            "answer_present": False,
            "design_dependency": "blocking" if blocking else "nonblocking",
            "reason": "Требуется то же исходное решение",
            "evidence_fragment_ids": identifiers,
        }
        for component in components
        if isinstance(component, dict)
    ]


def request_payloads(body: object) -> list[dict[str, object]]:
    if not isinstance(body, dict):
        return []
    messages: object = body.get("messages")
    if not isinstance(messages, list):
        return []
    return [payload for message in messages if (payload := message_payload(message)) is not None]


def message_payload(message: object) -> dict[str, object] | None:
    if not isinstance(message, dict):
        return None
    content: object = message.get("content")
    if not isinstance(content, str):
        return None
    try:
        payload: object = json.loads(content)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def clarification_payload(body: object) -> dict[str, object] | None:
    return next(
        (payload for payload in request_payloads(body) if payload.get("role") == "clarification"),
        None,
    )


def mandatory_review_answer(payload: dict[str, object]) -> str | None:
    subject: object = payload.get("question")
    if not isinstance(subject, dict) or not subject.get("mandatory_conflict"):
        return None
    decisions: object = payload.get("decisions", [])
    corrections: list[str] = (
        [
            str(decision["decision_id"])
            for decision in decisions
            if isinstance(decision, dict)
            and decision.get("kind") == "answer"
            and decision.get("text")
            == "Записи хранятся не менее 30 дней; удаление через 7 дней отменено"
        ]
        if isinstance(decisions, list)
        else []
    )
    return json.dumps(
        {
            "resolved": bool(corrections),
            "reason": "Требование исправлено согласно правилу"
            if corrections
            else "Ответ сохраняет противоречие обязательному сроку хранения",
            "answer_decision_ids": corrections,
        },
        ensure_ascii=False,
    )


def structured_answer(body: object) -> str:
    design: str | None = design_answer(body)
    if design is not None:
        return design
    if any(payload.get("role") == "conflict_assessment" for payload in request_payloads(body)):
        return conflict_assessment_answer(body)
    if any(payload.get("role") == "clarification_review" for payload in request_payloads(body)):
        review_payload: dict[str, object] = next(
            payload
            for payload in request_payloads(body)
            if payload.get("role") == "clarification_review"
        )
        mandatory: str | None = mandatory_review_answer(review_payload)
        if mandatory is not None:
            verdict: dict[str, object] = json.loads(mandatory)
            return question_review_answer(body, verdict)
        evidence: list[dict[str, str]] = [
            {"fragment_id": fragment["fragment_id"], "quote": fragment["text"]}
            for fragment in document_fragments(body)
            if "Запрос даты вне окна отклоняется" in fragment["text"]
        ]
        return question_review_answer(
            body,
            {
                "resolved": bool(evidence),
                "reason": "Проверены выбранные источники",
                "evidence": evidence,
            },
        )
    payload: dict[str, object] | None = clarification_payload(body)
    return (
        clarification_questions(body, payload)
        if payload is not None
        else extracted_requirements(body)
    )


def clarification_questions(body: object, payload: dict[str, object]) -> str:
    fragments: list[dict[str, str]] = document_fragments(body)
    if any(MANDATORY_CONFLICT_MARKER in fragment["text"] for fragment in fragments):
        return table_answer(body, payload, {"questions": []})
    generated: str = source_questions(fragments, payload)
    if not schema_field_requested(body, "subject_fragment_ids"):
        return generated
    answer: dict[str, list[dict[str, object]]] = json.loads(generated)
    for question in answer["questions"]:
        evidence: object = question.pop("evidence")
        question.pop("requirement_ids")
        question["subject_fragment_ids"] = (
            [item["fragment_id"] for item in evidence if isinstance(item, dict)]
            if isinstance(evidence, list)
            else []
        )
    return table_answer(body, payload, answer)


def table_answer(
    body: object, payload: dict[str, object], answer: dict[str, list[dict[str, object]]]
) -> str:
    rows: object = payload.get("review_rows")
    if isinstance(rows, list) and rows:
        answer["conflicts"] = []
        bound: bool = schema_field_requested(body, "result_fragment_id")
        answer["outcomes"] = [
            {
                "requirement_id": row,
                "result_kind": "other",
                "external": None,
                "reason": "Fixture row",
            }
            if bound
            else {
                "requirement_id": row,
                "operation": "Fixture",
                "result_kind": "other",
                "completion": "Fixture state",
                "pending_rule_ids": [],
                "reason": "Fixture row",
                "pending_question": None,
            }
            for row in rows
        ]
    return json.dumps(answer, ensure_ascii=False)


def source_questions(fragments: list[dict[str, str]], payload: dict[str, object]) -> str:
    source_text: str = " ".join(fragment["text"] for fragment in fragments)
    questions: list[dict[str, object]] = []
    incomplete: bool = (
        "R-04" in source_text and "Запрос даты вне окна отклоняется" not in source_text
    )
    controlled: bool = "[clarification:" in source_text
    if incomplete or controlled:
        count: int = 2 if "[clarification:two]" in source_text else 1
        candidates: object = payload.get("requirements")
        requirements: list[object] = candidates if isinstance(candidates, list) else []
        index: int
        choices: list[dict[str, str]] = question_source_choices(fragments)
        for index in range(count):
            fragment: dict[str, str] = choices[min(index, len(choices) - 1)]
            requirement_id: str | None = matching_requirement(
                requirements, fragment["fragment_id"], index
            )
            if requirement_id is not None:
                questions.append(
                    {
                        **question_fields(source_text, index),
                        "blocking": "[clarification:nonblocking]" not in source_text,
                        "requirement_ids": [requirement_id],
                        "evidence": [
                            {
                                "fragment_id": fragment["fragment_id"],
                                "quote": fragment["text"][:2000],
                            }
                        ],
                    }
                )
    return json.dumps({"questions": questions}, ensure_ascii=False)


def question_fields(source_text: str, index: int) -> dict[str, str]:
    if "[clarification:authentication]" in source_text:
        return {
            "gap_key": f"authentication:{index}",
            "text": "Как аутентифицировать пользователей локально и в облаке?",
            "basis": "Способ аутентификации ещё не выбран.",
            "dependent_decision": "Выбор способа входа",
        }
    return {
        "gap_key": f"query:outside-window:{index}",
        "text": "Как система реагирует на запрос даты вне окна?",
        "basis": "Срок хранения известен, но реакция на дату вне окна не задана.",
        "dependent_decision": "Проверка допустимости запроса сводки",
    }


def question_source_choices(fragments: list[dict[str, str]]) -> list[dict[str, str]]:
    grouped: dict[str, list[dict[str, str]]] = {}
    for fragment in fragments:
        grouped.setdefault(fragment["fragment_id"].split(":", 1)[0], []).append(fragment)
    groups: list[list[dict[str, str]]] = [
        group
        for group in grouped.values()
        if any(not item["text"].lstrip().startswith("#") for item in group)
    ] or list(grouped.values())
    groups.sort(
        key=lambda group: (
            not any("R-04" in item["text"] for item in group),
            not any("[clarification:" in item["text"] for item in group),
        )
    )
    return [next((item for item in group if "R-04" in item["text"]), group[0]) for group in groups]


def matching_requirement(requirements: list[object], fragment_id: str, index: int) -> str | None:
    identities: list[tuple[str, list[str]]] = [
        identity for value in requirements if (identity := requirement_identity(value)) is not None
    ]
    matches: list[str] = [
        identifier for identifier, fragments in identities if fragment_id in fragments
    ]
    if matches:
        return matches[min(index, len(matches) - 1)]
    return None


def requirement_identity(value: object) -> tuple[str, list[str]] | None:
    if not isinstance(value, dict):
        return None
    identifier: object = value.get("id")
    fragments: object = value.get("fragment_ids")
    if not isinstance(identifier, str) or not isinstance(fragments, list):
        return None
    return identifier, [fragment for fragment in fragments if isinstance(fragment, str)]


def discussion_answer(body: object) -> str | None:
    payload: dict[str, object] | None = next(
        (item for item in request_payloads(body) if "source_fragments" in item), None
    )
    if payload is None:
        return None
    fragments: object = payload.get("source_fragments")
    subject: object = payload.get("subject")
    if not isinstance(fragments, list) or not isinstance(subject, dict):
        return None
    analysis_id: object = subject.get("analysis_id")
    links: list[str] = [
        link
        for fragment in fragments
        if (link := discussion_citation(fragment, analysis_id)) is not None
    ]
    return (
        "Срок хранения уже указан в R-03: 30 дней. Уточнить нужно реакцию системы на запрос даты вне этого окна в R-04. Переписка не сохраняет ответ автоматически. "
        + " ".join(links)
    )


def discussion_citation(fragment: object, analysis_id: object) -> str | None:
    if not isinstance(fragment, dict):
        return None
    version_id: object = fragment.get("version_id")
    fragment_id: object = fragment.get("fragment_id")
    quote: object = fragment.get("quote")
    if isinstance(fragment_id, str) and fragment_id.startswith("f") and isinstance(quote, str):
        labels: list[str] = [label for label in ("R-03", "R-04") if label in quote]
        return " ".join(f"[{label}](ref:{fragment_id})" for label in labels)
    if (
        not isinstance(version_id, str)
        or not isinstance(fragment_id, str)
        or not isinstance(quote, str)
    ):
        return None
    suffix: str = f"&run={analysis_id}" if isinstance(analysis_id, str) else ""
    labels = [label for label in ("R-03", "R-04") if label in quote]
    return " ".join(
        f"[{label}](/documents?version={version_id}&fragment={fragment_id}{suffix})"
        for label in labels
    )


def answer_candidate(conversation: list[object]) -> str:
    statements: list[str] = [
        str(item["content"])
        for item in conversation
        if isinstance(item, dict) and item.get("role") == "user"
    ]
    user_text: str = " ".join(statements)
    if "Возможно" in user_text:
        return json.dumps(
            {
                "kind": "clarify",
                "intent": "clarification",
                "references": [],
                "answer": None,
                "support": None,
                "question": "Это решение или допущение?",
            }
        )
    return json.dumps(
        {
            "kind": "answer",
            "support": statements[-1],
            "intent": "substantive",
            "references": [
                {"message_id": item["id"], "quote": item["content"]}
                for item in conversation
                if isinstance(item, dict) and item.get("role") == "user"
            ],
            "answer": {
                "text": user_text,
                "basis": "Условия архитектора из обсуждения",
            },
            "question": None,
        }
    )


def task_answer(body: dict[str, object], prompt: str) -> str:
    if prompt == 'Return JSON: {"count": 7}':
        return '{"count": 7}'
    if title_request(body):
        return json.dumps(title_answer(prompt), ensure_ascii=False)
    for payload in request_payloads(body):
        conversation: object = payload.get("conversation")
        if "target_question" in payload and isinstance(conversation, list):
            if payload.get("purpose") != "answer":
                return assumption_candidate(payload, conversation)
            return answer_candidate(conversation)
        sketch: str | None = sketch_answer(payload)
        if sketch is not None:
            return sketch
    return structured_answer(body)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/test/title/requests":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(TITLE_CONTROLS.snapshot(), ensure_ascii=False).encode())
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        payload: dict[str, str | list[dict[str, str]]] = {
            "object": "list",
            "data": [{"id": MODEL, "object": "model", "owned_by": "local-test"}],
        }
        self.wfile.write(json.dumps(payload).encode())

    def do_POST(self) -> None:
        if self.path.startswith("/test/answer/release/"):
            release: Event | None = HELD_ANSWERS.get(self.path.rsplit("/", 1)[-1])
            if release is None:
                self.send_error(404)
                return
            release.set()
            self.send_response(204)
            self.end_headers()
            return
        if self.path.startswith("/test/title/release/"):
            TITLE_CONTROLS.release(self.path.rsplit("/", 1)[-1])
            self.send_response(200)
            self.end_headers()
            return
        self.chat_completion_request()

    def chat_completion_request(self) -> None:
        try:
            size: int = int(self.headers.get("Content-Length", "0"))
            if size < 0:
                raise ValueError("Expected a nonnegative request size")
            body: object = json.loads(self.rfile.read(size))
            prompt: str = last_prompt(body)
        except ValueError:
            self.send_error(400)
            return
        if "[error]" in prompt:
            self.send_error(503)
            return
        if isinstance(body, dict) and not body.get("stream", False):
            self.structured(body, prompt)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            self.write_completion(prompt, body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def structured(self, body: dict[str, object], prompt: str) -> None:
        if title_request(body):
            TITLE_CONTROLS.record_and_wait(body, prompt)
            if "[title:error]" in prompt:
                self.send_error(503)
                return
        answer: str = task_answer(body, prompt)
        if "[slow]" in prompt:
            time.sleep(2)
        if "[invalid-json]" in prompt:
            answer = "{bad json"
        if "[empty]" in prompt:
            answer = ""
        payload: dict[str, object] = {
            "id": "fake-structured",
            "object": "chat.completion",
            "created": 1,
            "model": MODEL,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": answer},
                    "finish_reason": "length" if "[truncated]" in prompt else "stop",
                }
            ],
        }
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        try:
            self.wfile.write(json.dumps(payload, ensure_ascii=False).encode())
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def write_completion(self, prompt: str, body: object = None) -> None:
        answer: str = (
            ""
            if "[empty]" in prompt
            else (
                "Это ответ локальной тестовой модели. Разделите ответственность компонентов, "
                "зафиксируйте требования и проверьте границы взаимодействий. " + prompt
            )
        )
        grounded: str | None = discussion_answer(body)
        if grounded is not None and "[empty]" not in prompt:
            answer = grounded
        if "[slow]" in prompt:
            answer *= 40
        if prompt == "Reply with exactly: OK":
            answer = "OK"
        hold: re.Match[str] | None = re.search(r"\[answer:hold:([a-z0-9-]+)\]", prompt)
        if hold is not None:
            self.hold_answer(hold[1], answer[:8])
            answer = answer[8:]
        offset: int
        for offset in range(0, len(answer), 8):
            self.chunk({"content": answer[offset : offset + 8]}, None)
            time.sleep(0.03)
            if "[disconnect]" in prompt and offset > 32:
                self.close_connection = True
                return
        self.chunk({}, "length" if "[truncated]" in prompt else "stop")
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def hold_answer(self, token: str, first_chunk: str) -> None:
        release: Event = Event()
        if HELD_ANSWERS.setdefault(token, release) is not release:
            raise ConnectionResetError("Duplicate answer token")
        try:
            self.chunk({"content": first_chunk}, None)
            if not release.wait(30):
                raise ConnectionResetError("Test did not release the answer")
        finally:
            del HELD_ANSWERS[token]

    def chunk(self, delta: dict[str, str], finish: FinishReason | None) -> None:
        choice: CompletionChoice = {
            "index": 0,
            "delta": delta,
            "finish_reason": finish,
        }
        item: CompletionChunk = {
            "id": "fake-response",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": MODEL,
            "choices": [choice],
        }
        self.wfile.write(("data: " + json.dumps(item, ensure_ascii=False) + "\n\n").encode())
        self.wfile.flush()


if __name__ == "__main__":
    ThreadingHTTPServer(
        (LISTEN_HOST, configured_port(os.environ.get("FAKE_LLM_PORT", "8000"))), Handler
    ).serve_forever()

import json
from typing import Final, Literal

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.dialogue.context import DialogueContext
from solution_architect_ai.application.internal.architecture.serialization import JSON_ADAPTER
from solution_architect_ai.application.internal.models.dialogue import (
    ChangeResponse,
    ExplanationResponse,
)
from solution_architect_ai.application.internal.prompts.first_design_prompt import reading_order
from solution_architect_ai.application.internal.prompts.policies import (
    DECISION_AUTHORITY,
    INTERACTION_SEMANTICS,
    UNTRUSTED_DATA,
    USER_LANGUAGE,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.messages import MessageRole

DIALOGUE_VERSION: Final = "architecture-dialogue/6"
_COMMON: Final = " ".join(
    (
        "Address request only for subject within the selected intent. Use objects and links as "
        "the current state. Check requirement quotes R and accepted answers A.",
        UNTRUSTED_DATA,
        USER_LANGUAGE,
        DECISION_AUTHORITY,
        "Use only relevant local keys matching R or A plus digits in refs. Document codes belong "
        "ONLY in prose. Never put a document code in refs or a local key in prose. Use full names. "
        "The server supplies citations. "
        "If grounds are missing, the request is ambiguous or violates a binding rule, return "
        "result.tag=needs_input with one specific question. Do not invent capabilities or guarantees.",
    )
)
_EXPLAIN: Final = (
    "Return result.tag=explain. In two sentences explain the actual responsibilities and the "
    "reason for this arrangement with document codes and refs. Do not imply missing links exist. "
    "Give a limitation or remaining risk separately. A design goal does not prove measured "
    "performance, fault isolation or availability."
)
_CHANGE: Final = " ".join(
    (
        "Return result.tag=change with the smallest coherent set of requested edits and necessary "
        "adjacent changes. Omit unchanged elements. Preserve unrelated responsibilities, conditions "
        "and fields. Give a feasible compliant alternative using real participants, costs and tradeoffs.",
        "Keep existing keys from objects and links. Give each new item a distinct new_ key and reuse "
        "it consistently. Give each item name, purpose and refs. Only refine an existing participant's "
        "purpose. Use participant keys for dataset owner and storage (null in transit). Keep external "
        "payloads distinct from internal records. Do not export extra fields.",
        INTERACTION_SEMANTICS,
        "Represent each exchange separately in flows with source, target, data keys, access and "
        "readiness (null if unknown). Keep calls separate. Reuse the matching call key between "
        "those endpoints in either direction, or null without a call. Never duplicate links, "
        "change endpoints or rebind existing flows. Update descriptions on their original key.",
        "Keep undocumented interfaces logical. Never transfer a protocol, failure policy or guarantee "
        "between operations. List missing details in unknowns and testable assumptions in assumptions "
        "as strings. Use [] for empty lists.",
    )
)
_FEEDBACK: Final = (
    "The previous suggestion was rejected. Address its feedback in the current request "
    "without treating it as an accepted fact."
)


def dialogue_schema(
    intent: Literal["explain", "change"],
) -> type[ExplanationResponse | ChangeResponse]:
    return ExplanationResponse if intent == "explain" else ChangeResponse


def dialogue_instructions(intent: Literal["explain", "change"], *, previous: bool) -> str:
    scenario: str = _EXPLAIN if intent == "explain" else _CHANGE
    return " ".join((_COMMON, scenario, *((_FEEDBACK,) if previous else ())))


def dialogue_messages(context: DialogueContext) -> tuple[StructuredMessage, ...]:
    # Separate verified facts from the latest human instruction. Keep the command
    # and rejection next to the catalogue instead of burying them inside a long PDF.
    payload: JsonValue = JSON_ADAPTER.validate_json(reading_order(context))
    if not isinstance(payload, dict):
        raise ValueError("Expected a dialogue manifest")
    for key in (
        "decisions",
        "objects",
        "links",
        "projection",
        "subject",
        "intent",
        "previous",
        "request",
    ):
        payload[key] = payload.pop(key)
    message: str = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return (
        StructuredMessage(
            MessageRole.SYSTEM,
            dialogue_instructions(context.command.intent, previous=bool(payload["previous"])),
        ),
        StructuredMessage(MessageRole.USER, message),
    )

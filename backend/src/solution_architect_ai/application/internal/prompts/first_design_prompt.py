import json
import re
from typing import Final

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    active_requirements,
    ordered_pins,
)
from solution_architect_ai.application.internal.architecture.serialization import JSON_ADAPTER
from solution_architect_ai.application.internal.prompts.policies import (
    DECISION_AUTHORITY,
    INTERACTION_SEMANTICS,
    UNTRUSTED_DATA,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.documents import SourceLocator
from solution_architect_ai.domain.messages import MessageRole

FIRST_PROMPT_VERSION: Final = "initial-design/7"
INSTRUCTIONS: Final = " ".join(
    (
        "Design a first logical draft from the accepted analysis. Return one result. "
        "If no safe design is possible even with explicit assumptions, return needs_input and a precise question.",
        UNTRUSTED_DATA,
        "Write names and all descriptive prose in the language of requirements.*.quotes from the "
        "primary document. Use the established project language if explicitly specified. JSON keys "
        "and examples do not determine that language. Keep identifiers and quotations unchanged.",
        DECISION_AUTHORITY,
        "Read all quotes of every R in order, including wrapped rows, exceptions and security boundaries. "
        "Check applicability against the project profile. A more capable catalog entry alone does not "
        "establish suitability. No ready-made catalog is implied. Show how each applicable rule is met "
        "in element purposes. Retain numbers and conditions. Include every distinct scheduling, protection, "
        "failure and recovery obligation in constraints with R refs. Separate service availability, "
        "data readiness and backup deadlines.",
        "Use distinct lowercase ASCII keys with digits and underscores. Give each element a meaningful "
        "name, purpose, rationale and direct R/A refs. Cite every effective A on the affected exchanges "
        "and invocations, including accepted assumptions. Do not propose those assumptions again.",
        "system is only a boundary. Use participant keys for endpoints, owner and storage. First define "
        "proposed_new internal components sufficient for separation of duties, processing and persistence. "
        "Use external and actor for outside participants. Only documented_existing requires existence_quote, "
        "an exact short substring of ONE quote from its cited R proving existence. Otherwise use null. "
        "When unsure use unconfirmed_external. Describe external roles without implementation detail.",
        "Trace complete end-to-end paths, including external-to-external delivery, mandatory intermediaries "
        "and every boundary crossing. Connect each external system through an exchange, ownership or storage.",
        INTERACTION_SEMANTICS,
        "exchanges use distinct participants and source to target DATA direction. Put separate reads and "
        "writes in separate exchanges. Reference dataset keys in data. Set invocation=null without a call. "
        "At least one exchange must have an invocation with its own unique key, name, purpose, refs and "
        "initiator equal to source if sending or target if requesting returned data.",
        "Distinguish inputs, commands, computed outputs, returned results and stored records. Separate "
        "datasets by field set. Send only authorized fields. Give each an owner and storage participant "
        "(null for transit). Preserve shared access, ordering and write restrictions.",
        "Leave APIs, methods, protocols, ports and serialization to server citations. Check each operation "
        "independently. List missing transport, contracts, fields, acknowledgements and failure handling "
        "in unknowns. Never infer retries, compensation, deadlines, assets or performance guarantees, "
        "even as assumptions. For necessary design assumptions give risks, verification and depends_on "
        "using design keys only. Otherwise return []. Justify the minimal boundary and compare a feasible "
        "alternative with concrete consequences and conditions for choosing it.",
    )
)


def document_position(item: Requirement) -> tuple[str, int, int]:
    pin: SourcePin = ordered_pins(item)[0]
    location: SourceLocator | None = pin.locator
    if not location:
        return str(pin.version_id), 0, 0
    suffix: str = location.path.rsplit("/", 1)[-1]
    return (
        str(pin.version_id),
        location.start,
        int(suffix) if re.fullmatch(r"[0-9]{1,10}", suffix) else 0,
    )


def reading_order(context: FirstDesignContext) -> str:
    # Canonical JSON sorts aliases lexicographically (R1, R10, ...).
    # Render the same verified evidence in document order without renumbering.
    payload: JsonValue = JSON_ADAPTER.validate_json(context.manifest_json)
    if not isinstance(payload, dict):
        raise ValueError("Expected a requirement manifest")
    requirements: JsonValue = payload["requirements"]
    if not isinstance(requirements, dict):
        raise ValueError("Expected a requirement map")
    items: tuple[Requirement, ...] = active_requirements(context.model)
    ordered: list[int] = sorted(range(len(items)), key=lambda i: document_position(items[i]))
    payload["requirements"] = {f"R{i + 1}": requirements[f"R{i + 1}"] for i in ordered}
    return json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def first_messages(context: FirstDesignContext) -> tuple[StructuredMessage, ...]:
    return (
        StructuredMessage(MessageRole.SYSTEM, INSTRUCTIONS),
        StructuredMessage(MessageRole.USER, reading_order(context)),
    )

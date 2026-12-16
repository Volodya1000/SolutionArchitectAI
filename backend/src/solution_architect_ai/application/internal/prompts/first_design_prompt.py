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
    UNTRUSTED_DATA,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.documents import SourceLocator
from solution_architect_ai.domain.messages import MessageRole

FIRST_PROMPT_VERSION: Final = "initial-design/12"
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
        "Audit every clause against the COMPLETE draft, including consequences and unknowns. "
        "A reference or a copied quote is not a design. Preserve weekdays, local time, separate start "
        "and end limits, inclusive bounds, duration increments AND range, exceptions and adjacency. "
        "State concurrent winners and losers' visible results, cancellation rights, field visibility "
        "by role and what stops and what survives each outage. State performance as a target to "
        "verify, including workload, operation, percentile, comparator and units. Never claim it was achieved.",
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
        "First separate operations by the result each provider actually supplies. A prerequisite "
        "is not a relay. Where sign-in is required, show a separate read of the identity result by the service, "
        "never as a path for unrelated business data. A read-only reference source returns only its "
        "own fields. Keep local records separate. Show a path for the user's change and an explicit "
        "write of the changed record to its own storage, not just an owner or a constraint. Show "
        "how users view state and who may undo whose changes when specified. Do not assume credentials.",
        "Use one route per end-to-end operation. call_path ALWAYS lists participant keys in CALL "
        "order, including every intermediary exactly once. For a read by X via B from Y return "
        'operation=read, call_path=["X","B","Y"], data=[result key]. The server generates X calling '
        "B and B calling Y and returns that result Y → B → X. Do not emit separate return routes. "
        "query_inputs contains only separate documented query argument dataset keys, otherwise []. "
        "For write, read_write or push, start at sender and end at receiver, including intermediaries. "
        "Use a distinct invocation key, name, purpose and refs for each route. Only a call-free push "
        "uses null. Include at least one invocation. Use short keys. Server expands all hops. "
        "Each read shares a governing R/A with each returned dataset. A logical identity result "
        "contains no credentials or token unless specified. Keep unknown mechanisms open.",
        "Distinguish inputs, commands, computed outputs, returned results and stored records. Separate "
        "datasets by field set. specified_fields must be [] unless the cited R explicitly names "
        "fields. Copy every such field as an EXACT source substring in its original language, "
        "including wrapped lines. Never invent a record layout. Send only authorized fields. "
        "Give each an owner and storage participant "
        "(null for transit). Preserve shared access, ordering and write restrictions.",
        "Leave APIs, methods, protocols, ports and serialization to server citations. Check each operation "
        "independently. List missing transport, contracts, fields, acknowledgements and failure handling "
        "in unknowns. Never infer retries, compensation, deadlines, assets or performance guarantees, "
        "even as assumptions. For necessary design assumptions give risks, verification and depends_on "
        "using original design keys only. A route covers its flows and calls, an invocation its calls. Otherwise return []. Justify the minimal boundary and compare a feasible "
        "alternative differing in a substantive decision, with tradeoffs and conditions for choosing it. "
        "Check it against every hard constraint too. If none is justified, say why in alternative. "
        "On correction preserve valid parts and recheck ALL conditions, paths and data independently.",
        "REQUIRED CONTENT of constraints: walk R1, R2, ... in order. For EACH obligation write a "
        "separate complete rule with its R number, exact applicability, trigger, enforcing element "
        "and observable_effect. Include ALL visible results for each affected party, including refreshed state "
        "after contention. Separate every exception from the general case with its own trigger "
        "and effect. A deferral leaves the action pending. Never add cancellation or fallback.  "
        "Do not summarize. Example: 'Weekdays, local 08-12, multiples of 5, adjacent runs allowed' "
        "requires all four checks, including explicit permission for adjacency. A rejection must "
        "state what the other user sees. Distinguish who can undo their own action. Keep every "
        "quantifier of each performance target. Include surviving state as well as suspended actions. "
        "REQUIRED CONTENT of alternative: compare two COMPLIANT mechanisms for the same obligation "
        "(e.g. serialize by key vs atomic conditional update). Explain how both meet the rule and "
        "when to switch. Preserve the same mandatory path in both. Never list a forbidden or unworkable design even to reject it. If no "
        "second compliant option is justified, write that explicitly. Never suggest writes to "
        "a read-only system. Perform this check again when repairing an unrelated field.",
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

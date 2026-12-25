import json
import re
from typing import Final

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.initial.connection_evidence import (
    DirectedCall,
    directed_calls,
    endpoint_identity,
    paired_call_refs,
)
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

FIRST_PROMPT_VERSION: Final = "initial-design/26"
INSTRUCTIONS: Final = " ".join(
    (
        "Design a first logical draft from the accepted analysis. Return one result. "
        "If no safe design is possible even with explicit assumptions, return needs_input and a precise question.",
        UNTRUSTED_DATA,
        "When previous_design is present it is a non-authoritative comparison baseline. "
        "Re-evaluate the COMPLETE design against ONLY current requirements and effective decisions. "
        "Address the architect's instruction in the rationale, retain compatible names, roles and paths, "
        "and identify what changed. Never use a superseded requirement as evidence. "
        "If the requested change conflicts with an obligation, state the conflict and return needs_input.",
        "Write names and all descriptive prose in the language of requirements.*.quotes from the "
        "primary document. Use the established project language if explicitly specified. JSON keys "
        "and examples do not determine that language. Keep identifiers and quotations unchanged.",
        DECISION_AUTHORITY,
        "Read all quotes of every R in order, including wrapped rows, exceptions and security boundaries. "
        "Check applicability against the project profile. A more capable catalog entry alone does not "
        "establish suitability. No ready-made catalog is implied. Show how each applicable rule is met "
        "in element purposes. Retain numbers and conditions. Include every distinct scheduling, protection, "
        "failure and recovery obligation in constraints. Keep reference aliases in refs only, out of prose. Separate service availability, "
        "data readiness and backup deadlines.",
        "Audit every clause against the COMPLETE draft, including consequences and unknowns. "
        "A reference or a copied quote is not a design. Preserve weekdays, local time, separate start "
        "and end limits, inclusive bounds, duration increments AND range, exceptions and adjacency. "
        "State concurrent winners and losers' visible results, cancellation rights, field visibility "
        "by role and what stops and what survives each outage. State performance as a target to "
        "verify, including workload, operation, percentile, comparator and units. Never claim it was achieved.",
        "Use the manifest keys themselves in refs, never numbers copied from inside quotes. "
        "The document may be shown in a different order from the aliases. Use each ref once per list. "
        "Use globally distinct short lowercase ASCII keys with digits and underscores. "
        "Names must also be unique within each of participants, datasets, routes and invocations. "
        "Give each element a meaningful name, purpose and direct R/A refs. Put rationale on the packet only. "
        "Cite every effective A on the affected exchanges "
        "and invocations, including accepted assumptions. Do not propose those assumptions again.",
        "system is only a boundary. Use participant keys for endpoints, owner and storage. First define "
        "proposed_new internal components sufficient for separation of duties, processing and persistence. "
        "Preserve named internal services and their documented duties as separate components under "
        "their original names. For every component use origin=proposed_new and existence_quote=null "
        "even when mapping an existing service to the proposed logical design. "
        "Use nominative names. In an explicit API contract 'Caller → Receiver: METHOD /path', "
        "participant names must match both endpoints verbatim, including case endings. Give these "
        "contracts priority over names in a previous draft. Cite the contract in invocation.refs. "
        "If a screen initiates a technical request on a click, the click is a "
        "trigger and the user is not an extra network hop. Keep the actor in the description of the "
        "trigger unless a separate actor exchange is specified. "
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
        "Every route MUST have a nonempty data list of existing dataset keys, including pushes. "
        "A read carries the returned dataset in data even when query_inputs is empty. "
        "When no data moves, do not invent a dataset or an empty route. "
        "Default to one route per end-to-end operation. call_path ALWAYS lists participant keys in CALL "
        "order, including every intermediary exactly once. For a read by X via B from Y return "
        'operation=read, call_path=["X","B","Y"], data=[result key]. The server generates X calling '
        "B and B calling Y and returns that result Y → B → X. Do not emit separate return routes. "
        "Name invocation for what the caller REQUESTS and route for what the provider RETURNS. "
        "When separate names are requested for each return, replace that multi-hop read with "
        "two single-hop reads X → B and B → Y of the same data. Keep CALL order on each hop. "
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
        "Do not normalize quoted field names to dictionary forms. Keep case endings even in lists. "
        "For instance a field in the accusative must stay in the accusative. Cite the specific R "
        "containing that field directly on its dataset. Use [] for inferred or uncertain fields. "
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
        "Before returning, check that the top-level object contains only result. In a proposal put "
        "tag=propose_initial_architecture inside result. Each invocation is null or a full object with "
        "exactly key, name, purpose and refs. Do not emit calls or flows. Use [] for absent query_inputs, "
        "specified_fields and assumptions. Check every alias in decisions occurs in at least one refs list. "
        "REQUIRED CONTENT of constraints: walk R1, R2, ... in order. For EACH obligation write a "
        "separate complete rule with exact applicability, trigger, enforcing element "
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
        "CITATION CHECK: for each documented_existing participant, copy the shortest phrase that "
        "clearly names that actor or system exactly as spelled in a single requirements[R].quotes entry. "
        "Match case, grammar, punctuation and spacing. Cite that exact R in participant.refs. "
        "Do not recase or paraphrase a quote. This restriction applies to existence_quote ONLY; "
        "participant.name must use a natural title in the nominative. Audit all "
        "participants again when repairing. Keep an inflected quote in existence_quote separate "
        "from the participant name in nominative case. If existence is not documented, use unconfirmed_external "
        "and null. Do not change the origin of a documented system just to bypass the check.",
        "CHECK CONNECTIVITY before returning the complete proposal: enumerate every participant key "
        "except actors. Each must literally occur in at least one routes[].call_path, datasets[].owner "
        "or datasets[].storage. Prose, refs and system membership do not connect participants. "
        "Show independent operations separately. For example if required, model backups as a distinct "
        "stored dataset with its own owner, storage and retention decision, independent of the active "
        "records. Use only supported roles. Remove unnecessary speculative participants.",
        "DATA MINIMIZATION. A route carries the SAME fields through ALL hops. One service making "
        "several independent calls is a fan-out, NEVER concatenate these calls in call_path. "
        "For a reporting application with sign-in, internal records, a read-only upstream and a "
        "directory, use separate READ operations, each with its own invocation and result. "
        "Example independent pairs: user calls reporting for the final summary only, reporting calls "
        "identity for the role result only, reporting calls records for authorized business data, "
        "reporting calls directory for names, records calls upstream to fetch raw entries. Adapt to "
        "documented roles and preserve any actual relays. A read-only source never initiates a write. "
        "Never send records to an identity provider or raw records and auth results to an end user "
        "who should receive aggregates. If backups are required, explicitly allocate responsibility "
        "for the copies and their lifetime; keep unspecified transport unknown.",
        "READ CHECK. For EACH route where operation=read look up each data key and intersect "
        "its dataset.refs with the outer route.refs. If empty, correct the payload or cite a shared "
        "governing R on both. invocation.refs is a separate object and does not count. "
        "Do not mix the source records, sign-in result and final report in one result dataset.",
        "FINAL COVERAGE CHECK for a proposal: required_decision_refs lists mandatory identifiers, "
        "including pending working assumptions. Pending means unverified, not optional. For each ID, "
        "use decisions_by_requirement to find related R items. Read its decision, locate the affected participant, dataset or route, and include the ID "
        "literally in the refs array of that element alongside the supporting R identifiers. For example, "
        'if A2 governs R4 on a dataset use "refs":["R4","A2"]. Never copy this example blindly. '
        "The decision's own refs only identify related requirements. Citing those R IDs alone fails. "
        "Check that the union of element refs covers every required_decision_refs ID. "
        "Mentions in constraints or prose do not count. Do not attach unrelated IDs to pass this check. "
        "If no grounded design is possible return needs_input.",
        "Plan from the decisions first. A retention decision imposed on a backup provider "
        "belongs on the copy dataset and its responsible participant. Keep its A and R in their "
        "refs even when copying is outside the system. Preserve the documented backup participant "
        "as the storage role for the copies when supported. Keep working data distinct. "
        "Each read returns one result kind: choose the correct result, give route and dataset a "
        "common basis. Keep authorization, directory lookups and end-user results separate. "
        "When copying an existence_quote, take only the participant's exact name as spelled in "
        "the cited text including inflection. Do not rewrite it. Keep all these checks on every repair.",
        "For directed_calls, start with call_bindings.participants. Copy their key and name "
        "literally, overriding previous_design names. Supply their remaining fields. Include each "
        "hops[].call_path as an adjacent pair in route.call_path with its invocation.refs. "
        "Combine successive hops of one read. Each paired_call_refs entry governs EXACTLY TWO "
        "hops. Cite it in invocation.refs on both. A response never adds a reverse invocation.",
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


def _call_bindings(calls: tuple[DirectedCall, ...]) -> JsonValue:
    # Local keys avoid making the model reconcile display names in a superseded
    # design with current BRD literals. Keep distinct calls distinct even when
    # the path, method and payload are the same. Never infer a reverse request.
    endpoints: dict[str, str] = {}
    participants: list[JsonValue] = []
    hops: list[JsonValue] = []
    for call in calls:
        path: list[JsonValue] = []
        for name in (call.caller, call.receiver):
            identity: str = endpoint_identity(name)
            if identity not in endpoints:
                endpoints[identity] = f"api_{len(endpoints) + 1}"
                participants.append({"key": endpoints[identity], "name": name})
            path.append(endpoints[identity])
        hops.append({"call_path": path, "invocation": {"refs": [call.ref]}})
    return {"participants": participants, "hops": hops}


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
    payload["required_decision_refs"] = [
        alias for alias, ground in context.grounds.items() if ground.evidence.kind == "answer"
    ]
    by_requirement: dict[str, JsonValue] = {}
    for index, item in enumerate(items, 1):
        linked: list[JsonValue] = [
            alias
            for alias, ground in context.grounds.items()
            if ground.evidence.kind == "answer"
            and any(ref.id == item.id for ref in ground.requirements)
        ]
        if linked:
            by_requirement[f"R{index}"] = linked
    payload["decisions_by_requirement"] = by_requirement
    if calls := directed_calls(context):
        payload["directed_calls"] = [
            {"ref": call.ref, "caller": call.caller, "receiver": call.receiver} for call in calls
        ]
        payload["call_bindings"] = _call_bindings(calls)
    if pairs := paired_call_refs(context):
        payload["paired_call_refs"] = list(pairs)
    return json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def first_messages(context: FirstDesignContext) -> tuple[StructuredMessage, ...]:
    return (
        StructuredMessage(MessageRole.SYSTEM, INSTRUCTIONS),
        StructuredMessage(MessageRole.USER, reading_order(context)),
    )

import json
from typing import Final

from solution_architect_ai.application.internal.prompts.policies import (
    ARTIFACT_LANGUAGE,
    EXACT_QUOTES,
    INTERACTION_SEMANTICS,
    UNTRUSTED_DATA,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchGraph,
    SketchKind,
    SketchSource,
)
from solution_architect_ai.application.models.outbound.sketch_models import SketchGenerationContext
from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.messages import MessageRole

PROMPT_VERSION: Final = "discussion-sketch-8"
_COMMON: Final = " ".join(
    (
        "Produce a preliminary editable sketch of the requested kind. architect_instruction defines "
        "only the desired scope. No diagram code, model edits or tools.",
        UNTRUSTED_DATA,
        ARTIFACT_LANGUAGE,
        "Ground every node and edge in supplied source refs. Keep S1-style references only in evidence. Never repeat them in notes or labels.",
        EXACT_QUOTES,
        "Use short snake_case ids and readable labels without UUIDs, hashes or keys. Reuse only catalog "
        "objects of matching kind with an object-source citation. Otherwise set existing_object_id=null. "
        "Propose new internal components by responsibility and explain uncertainty in notes. Never infer "
        "processing, data consumption or endpoints from hosting capability.",
        "Cover relevant end-to-end paths, including external sources, validation, transformations, "
        "stores, recipients and returned results. Avoid duplicate participants. Preserve mandatory "
        "intermediaries, access checks, protection boundaries and exceptions. Label edges by purpose. "
        "Include data, protocol with its port, and security properties only when documented. "
        "Distinguish source readiness from delivery and processing schedules. Only actual transfer "
        "or processing schedules belong in frequency. Show prerequisites, readiness and exceptions "
        "on the dependent edge.condition. Leave unknown metadata empty and explain gaps in notes.",
        "Check edge kinds against NODE kinds. An API request between participants (system, "
        "component, platform, actor, interface) is call. Its reply is flow in the opposite direction. "
        "Between participants never use read or write, even for a GET or search. Use read only "
        "when the SOURCE node has kind=data and write only when the TARGET node has kind=data. "
        "Do not add a storage node for an API reply.",
    )
)
_DATA: Final = (
    "For data_flow show data movement. Use flow from source to recipient, write from producer "
    "to stored data and read from stored data to consumer. A pull never reverses a flow. No call edges."
)
_INTERSYSTEM: Final = (
    "For intersystem identify the interface owner, requesting software and initiator. "
    + INTERACTION_SEMANTICS
    + " Separate calls from returned flows. An exposed interface or data sender alone cannot prove "
    "push or callback initiation. If the consumer software is unknown, propose a logical role "
    "and mark the assumption. Do not substitute its host."
)
_REVISE: Final = (
    "Revise only as requested. Preserve unrelated meaningful paths and stable node and edge ids. "
    "Explain consequences or conflicts in notes. Previous suggestions are unverified. Revalidate "
    "citations using previous_source_refs and cite only current refs. Null means unavailable."
)


def sketch_instructions(kind: SketchKind, *, revise: bool) -> str:
    scenario: str = _DATA if kind == SketchKind.DATA_FLOW else _INTERSYSTEM
    return " ".join((_COMMON, scenario, *((_REVISE,) if revise else ())))


def sketch_messages(
    context: SketchGenerationContext,
    kind: SketchKind,
    instruction: str,
    sources: tuple[SketchSource, ...],
    previous_graph: SketchGraph | None,
) -> tuple[StructuredMessage, ...]:
    payload: dict[str, object] = {
        "operation": "revise_sketch" if previous_graph is not None else "create_sketch",
        "kind": kind.value,
        "architect_instruction": instruction,
        "model_name": context.model.name,
        "revision_label": context.revision_label,
        "sources": [
            {
                "ref": source.ref,
                "text": source.text,
                "subject": str(source.subject) if source.subject else None,
            }
            for source in sources
        ],
        "previous_graph": (
            previous_graph.model_dump(mode="json", exclude={"sources"}) if previous_graph else None
        ),
        "previous_source_refs": (
            {source.ref: _current_source_ref(source, sources) for source in previous_graph.sources}
            if previous_graph
            else {}
        ),
    }
    return (
        StructuredMessage(
            MessageRole.SYSTEM, sketch_instructions(kind, revise=previous_graph is not None)
        ),
        StructuredMessage(MessageRole.USER, json.dumps(payload, ensure_ascii=False)),
    )


def _current_source_ref(previous: SketchSource, sources: tuple[SketchSource, ...]) -> str | None:
    # Alias and pin UUID alone do not prove a document version, parse or locator.
    matches: list[str] = [
        source.ref
        for source in sources
        if (source.text, source.pin, source.subject)
        == (previous.text, previous.pin, previous.subject)
    ]
    return matches[0] if len(matches) == 1 else None

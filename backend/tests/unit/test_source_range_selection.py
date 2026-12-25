import json
from dataclasses import replace
from typing import Final
from uuid import uuid4

import pytest
from pydantic import TypeAdapter

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    bind_question_selection,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    QuestionCandidate,
    QuestionSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    RequirementEvidenceContext,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsInventory,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ExtractiveInventory,
    SelectedRequirement,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.validation.extractive_inventory import (
    bind_inventory,
)
from solution_architect_ai.application.internal.validation.source_selection import (
    bind_source_selection,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
    SourceInventoryValidationFailure,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory

FIRST: Final[str] = "Responses take no more than 3 seconds. "
SECOND: Final[str] = "If the directory fails, preserve confirmed bookings."


def range_context() -> ClarificationContext:
    source: ParsedDocument = document(uuid4(), FIRST + SECOND)
    performance: RequirementView = referenced_requirement(source, source.fragments[0])
    performance.original_text = performance.normalized_text = FIRST
    performance.sources[0].quote = FIRST
    outage: RequirementView = referenced_requirement(source, source.fragments[0])
    outage.original_text = outage.normalized_text = SECOND
    outage.sources[0].quote = SECOND
    return ClarificationContextBuilder().build(
        (source,),
        [performance, outage],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16384, 2048),
    )


def test_adjacent_norms_in_one_physical_fragment_have_distinct_selectable_ranges() -> None:
    context: ClarificationContext = range_context()
    part: ContextPart = context.part
    aliases: list[str] = list(source_selection_bindings(part))
    assert aliases == [f"f0:0:{len(FIRST)}", f"f0:{len(FIRST)}:{len(FIRST + SECOND)}"]
    candidate: QuestionSelection = QuestionSelection(
        gap_key="outage",
        text="What happens on failure?",
        basis="Directory failure",
        dependent_decision="Continuation policy",
        blocking=True,
        subject_fragment_ids=[aliases[1]],
    )

    bound: QuestionCandidate = bind_question_selection(candidate, context)
    assert bound.requirement_ids == [str(context.requirements[1].id)]
    assert [item.quote for item in bound.evidence] == [SECOND]
    assert (
        len(
            {
                item.fragment_id
                for item in context.requirements[0].sources + context.requirements[1].sources
            }
        )
        == 1
    )


def test_review_selects_the_governed_clause_without_binding_the_neighboring_performance_rule() -> (
    None
):
    context: ClarificationContext = replace(
        range_context(), pipeline_versions=current_extraction_pipeline_versions()
    )
    bindings: dict[str, ContextFragment] = review_source_bindings(context)
    assert [fragment.text for fragment in bindings.values()] == [FIRST, SECOND]
    candidate: QuestionSelection = QuestionSelection(
        gap_key="outage",
        text="What happens on failure?",
        basis="Required directory access",
        dependent_decision="Failure continuation",
        blocking=True,
        subject_fragment_ids=[list(bindings)[1]],
    )
    mapped: QuestionCandidate = bind_question_selection(candidate, context, bindings=bindings)
    assert mapped.requirement_ids == [str(context.requirements[1].id)]
    assert [source.quote for source in mapped.evidence] == [SECOND]
    with pytest.raises(EvidenceValidationFailure, match="unavailable source selection"):
        bind_question_selection(
            candidate.model_copy(update={"subject_fragment_ids": ["f0"]}),
            context,
            bindings=bindings,
        )


@pytest.mark.parametrize("forged", ["f0", "f0:1:37", "f0:0:999999", "f999:0:37"])
def test_non_offered_or_modified_range_is_rejected(forged: str) -> None:
    with pytest.raises(EvidenceValidationFailure, match="unavailable source selection"):
        bind_source_selection([forged], range_context().part)


def test_partial_physical_fragment_does_not_count_as_complete_inventory() -> None:
    context: ClarificationContext = range_context()
    selected: ExtractiveInventory = ExtractiveInventory(
        requirements=[
            SelectedRequirement(
                category=RequirementCategory.CONSTRAINT, source_fragment_ids=[f"f0:0:{len(FIRST)}"]
            )
        ],
        contradictions=[],
        non_requirement_fragments=[],
    )
    with pytest.raises(SourceInventoryValidationFailure, match="uncited primary ranges"):
        bind_inventory(selected, context.part)


def test_reordered_duplicate_selections_keep_each_authentic_range_once_in_source_order() -> None:
    context: ClarificationContext = range_context()
    aliases: list[str] = list(source_selection_bindings(context.part))
    assert [
        item.quote
        for item in bind_source_selection([aliases[1], aliases[0], aliases[1]], context.part)
    ] == [FIRST, SECOND]


def test_extractive_row_uses_one_authentic_contiguous_span_within_one_physical_fragment() -> None:
    context: ClarificationContext = range_context()
    selected: ExtractiveInventory = ExtractiveInventory(
        requirements=[
            SelectedRequirement(
                category=RequirementCategory.CONSTRAINT,
                source_fragment_ids=list(source_selection_bindings(context.part)),
            )
        ],
        contradictions=[],
        non_requirement_fragments=[],
    )
    bound: RequirementsInventory = bind_inventory(selected, context.part)
    assert [item.quote for item in bound.requirements[0].evidence] == [FIRST + SECOND]
    assert bound.requirements[0].normalized_text == FIRST + SECOND


def test_coalesced_requirement_pin_remains_verified_and_selectable_in_question_context() -> None:
    source: ParsedDocument = document(uuid4(), FIRST + SECOND)
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    legacy: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16384, 2048),
    )
    current: ClarificationContext = ClarificationContextBuilder().build_fragments(
        legacy.part.fragments,
        [requirement],
        [],
        [],
        legacy.profile,
        pipeline_versions=current_extraction_pipeline_versions(),
    )
    evidence: list[RequirementEvidenceContext] = current.payload.requirements[0].evidence
    assert [item.fragment_id for item in evidence] == list(current.source_aliases)
    assert [item.candidate_quote for item in evidence] == [FIRST, SECOND]
    assert all(item.status == "verified" and item.source_available for item in evidence)
    assert current.payload.requirements[0].fragment_ids == list(current.source_aliases)
    assert len(legacy.payload.requirements[0].evidence) == 1
    assert legacy.payload.requirements[0].evidence[0].candidate_quote == FIRST + SECOND


@pytest.mark.parametrize("change", ["none", "version", "quote"])
def test_projection_keeps_exact_partial_bounds_and_never_repairs_an_invalid_source_pin(
    change: str,
) -> None:
    source: ParsedDocument = document(uuid4(), FIRST + SECOND)
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    requirement.sources[0].quote = FIRST[10:] + SECOND[:-7]
    if change == "version":
        requirement.sources[0].version_id = uuid4()
    elif change == "quote":
        requirement.sources[0].quote += "invented"
    legacy: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16384, 2048),
    )
    current: ClarificationContext = ClarificationContextBuilder().build_fragments(
        legacy.part.fragments,
        [requirement],
        [],
        [],
        legacy.profile,
        pipeline_versions=current_extraction_pipeline_versions(),
    )
    if change == "none":
        assert [item.candidate_quote for item in current.payload.requirements[0].evidence] == [
            FIRST[10:],
            SECOND[:-7],
        ]
        assert all(item.status == "verified" for item in current.payload.requirements[0].evidence)
    else:
        assert all(item.status == "unverified" for item in current.payload.requirements[0].evidence)
        assert not current.payload.requirements[0].fragment_ids


@pytest.mark.parametrize("changed", ["offset", "version", "sha", "locator", "text"])
@pytest.mark.parametrize("coalesce_adjacent", [False, True])
def test_bound_source_range_revalidates_identity_bounds_and_text(
    changed: str, coalesce_adjacent: bool
) -> None:
    context: ClarificationContext = range_context()
    bindings: dict[str, ContextFragment] = source_selection_bindings(context.part)
    alias: str = next(iter(bindings))
    selected: ContextFragment = bindings[alias]
    match changed:
        case "offset":
            selected = replace(selected, offset=selected.offset + 1)
        case "version":
            selected = replace(selected, version_id=uuid4())
        case "sha":
            selected = replace(selected, sha256="b" * 64)
        case "locator":
            selected = replace(selected, locator=replace(selected.locator, start=99))
        case "text":
            selected = replace(selected, text="A different authentic-looking clause.")
    with pytest.raises(EvidenceValidationFailure, match="identity, bounds or text"):
        bind_source_selection(
            [alias], context.part, bindings={alias: selected}, coalesce_adjacent=coalesce_adjacent
        )


@pytest.mark.parametrize("change", ["none", "rewrite", "unverified", "partial"])
def test_only_server_verbatim_verified_norms_omit_redundant_evidence_metadata(change: str) -> None:
    source: ParsedDocument = document(uuid4(), FIRST + SECOND)
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    if change == "rewrite":
        requirement.normalized_text = "A different model interpretation."
    elif change == "unverified":
        requirement.sources[0].status = EvidenceStatus.UNVERIFIED
    legacy: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16384, 2048),
    )
    fragments: tuple[ContextFragment, ...] = (
        (replace(legacy.part.fragments[0], text=FIRST),)
        if change == "partial"
        else legacy.part.fragments
    )
    context: ClarificationContext = ClarificationContextBuilder().build_fragments(
        fragments,
        [requirement],
        [],
        [],
        legacy.profile,
        pipeline_versions=current_extraction_pipeline_versions(),
    )
    payload: dict[str, object] = json.loads(context.part.messages[-1].content)
    rows: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        payload["requirements"]
    )
    assert context.payload.requirements[0].normalized_text == requirement.normalized_text
    assert context.payload.requirements[0].evidence
    if change == "none":
        assert "normalized_text" not in rows[0]
        offered: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
            payload["fragments"]
        )
        assert "".join(str(item["text"]) for item in offered) == requirement.normalized_text
        assert rows[0]["verbatim_sources"] is True
        assert "evidence" not in rows[0]
        assert rows[0]["fragment_ids"] == list(context.source_aliases)
    else:
        assert rows[0]["normalized_text"] == requirement.normalized_text
        assert not rows[0].get("verbatim_sources", False)
        assert rows[0]["evidence"]

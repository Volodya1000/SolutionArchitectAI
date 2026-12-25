import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import TypeAdapter

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.agents.extraction_result_mapper import verify_result
from solution_architect_ai.application.internal.context.context_models import (
    ContextPack,
    ContextPart,
    ContextPolicy,
)
from solution_architect_ai.application.internal.context.context_payload import (
    InventoryContextPayload,
    PromptFragment,
)
from solution_architect_ai.application.internal.context.extraction.extraction_context_builder import (
    ExtractionContextBuilder,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    ExtractedGap,
    ExtractedRequirement,
    RequirementsExtraction,
    RequirementsInventory,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ClassifiedInventory,
    ExtractiveInventory,
)
from solution_architect_ai.application.internal.validation.extractive_inventory import (
    bind_inventory,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    SourceInventoryValidationFailure,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_context_assembler import (
    ExtractionContextAssembler,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)
from solution_architect_ai.domain.requirements import RequirementCategory

HASH: Final[str] = "b" * 64


class CharacterCounter:
    def count(self, messages: list[MessageView]) -> int:
        return sum(len(message.content) for message in messages) + 12 * len(messages)


class ExpensiveNeighborCounter(CharacterCounter):
    def count(self, messages: list[MessageView]) -> int:
        return super().count(messages) + sum(
            message.content.count('"context_only": true') * 20000 for message in messages
        )


def document(lines: tuple[str, ...]) -> ParsedDocument:
    return ParsedDocument(
        uuid4(),
        uuid4(),
        HASH,
        "boundary-test",
        "\n".join(lines),
        tuple(
            DocumentFragment(
                UUID(int=index + 100),
                text,
                SourceLocator(LocatorKind.PAGE, 1, 1, path=f"page/1/line/{index + 1}"),
            )
            for index, text in enumerate(lines)
        ),
    )


def builder() -> ExtractionContextBuilder:
    return ExtractionContextBuilder(CharacterCounter(), ContextPolicy(20000, 416, 64))


def primary_ids(part: ContextPart) -> frozenset[str]:
    assert part.primary_fragment_ids is not None
    return part.primary_fragment_ids


def boundary_document() -> ParsedDocument:
    return document(
        (
            "First independent requirement. Keep the existing record.",
            "Second independent requirement. Keep the existing value.",
            "The connection uses the following documented method:",
            "OPEN, with an encrypted channel for each operation.",
            "The missing retry limit is explicitly unresolved here.",
            "Another independent requirement. Retain the audit record.",
        )
    )


def test_wrapped_boundary_has_authentic_neighbor_context_with_unique_primary_coverage() -> None:
    source: ParsedDocument = boundary_document()
    before: ParsedDocument = deepcopy(source)
    context_builder: ExtractionContextBuilder = builder()
    pack: ContextPack = context_builder.build((source,), "")
    prefix_id: str = str(source.fragments[2].fragment_id)
    owner: ContextPart = next(part for part in pack.parts if prefix_id in primary_ids(part))

    assert source.fragments[3].text in [fragment.text for fragment in owner.fragments]
    assert source == before
    expected_ids: list[str] = [str(fragment.fragment_id) for fragment in source.fragments]
    owned: list[str] = [
        str(fragment.fragment_id)
        for part in pack.parts
        for fragment in part.fragments
        if str(fragment.fragment_id) in primary_ids(part)
    ]
    assert owned == expected_ids
    assert Counter(owned) == Counter(expected_ids)
    assert pack.total_fragments == len(expected_ids)
    assert any(len(part.fragments) > len(primary_ids(part)) for part in pack.parts)
    assert all(context_builder.fits(part.fragments, "", primary_ids(part)) for part in pack.parts)
    assert all(
        context_builder.response_estimate(part.fragments) + 64 <= 1700 for part in pack.parts
    )
    assert all(part.token_estimate + 700 + 64 <= 20000 for part in pack.parts)
    for part in pack.parts:
        indices: list[int] = [expected_ids.index(str(item.fragment_id)) for item in part.fragments]
        assert indices == sorted(indices)
        payload: InventoryContextPayload = TypeAdapter(InventoryContextPayload).validate_json(
            part.messages[-1].content
        )
        assert payload.primary_fragment_ids == [
            row.fragment_id for row in payload.fragments if not row.context_only
        ]
        assert len({row.fragment_id for row in payload.fragments}) == len(payload.fragments)
        for index, item in enumerate(part.fragments):
            offered: list[PromptFragment] = [
                row for row in payload.fragments if row.fragment_id.split(":")[0] == f"f{index}"
            ]
            assert "".join(row.text for row in offered) == item.text
            assert all(row.section == "" and row.path == item.locator.path for row in offered)
            assert all(
                row.context_only == (str(item.fragment_id) not in primary_ids(part))
                for row in offered
            )
            assert all(
                part.resolve_source_label(row.fragment_id) == str(item.fragment_id)
                for row in offered
            )


def test_mapping_keeps_mixed_citations_and_real_gap_but_excludes_neighbor_only_claims() -> None:
    source: ParsedDocument = boundary_document()
    pack: ContextPack = builder().build((source,), "")
    unresolved_id: str = str(source.fragments[4].fragment_id)
    part: ContextPart = next(item for item in pack.parts if unresolved_id in primary_ids(item))
    primary_index: int = next(
        index for index, item in enumerate(part.fragments) if str(item.fragment_id) == unresolved_id
    )
    neighbor_index: int = next(
        index
        for index, item in enumerate(part.fragments)
        if str(item.fragment_id) not in primary_ids(part)
    )
    primary: Evidence = Evidence(
        fragment_id=f"f{primary_index}", quote=part.fragments[primary_index].text
    )
    neighbor: Evidence = Evidence(
        fragment_id=f"f{neighbor_index}", quote=part.fragments[neighbor_index].text
    )
    response: RequirementsExtraction = RequirementsExtraction(
        requirements=[
            ExtractedRequirement(
                category=RequirementCategory.FUNCTIONAL,
                original_text="Owned statement with its authentic continuation",
                normalized_text="Owned statement with its authentic continuation",
                evidence=[primary, neighbor],
            ),
            ExtractedRequirement(
                category=RequirementCategory.FUNCTIONAL,
                original_text="Neighbor belongs to another window",
                normalized_text="Neighbor belongs to another window",
                evidence=[neighbor],
            ),
        ],
        gaps=[
            ExtractedGap(description="The retry limit remains unspecified", evidence=[primary]),
            ExtractedGap(description="A neighbor-only claim", evidence=[neighbor]),
        ],
        contradictions=[],
    )

    mapped: PartResult = verify_result(response, part)

    assert [(item.category, item.normalized_text) for item in mapped.requirements] == [
        (RequirementCategory.FUNCTIONAL, "Owned statement with its authentic continuation"),
        (RequirementCategory.GAP, "The retry limit remains unspecified"),
    ]
    assert [item.quote for item in mapped.requirements[0].sources] == [
        primary.quote,
        neighbor.quote,
    ]
    assert all(item.status == "verified" for item in mapped.requirements[0].sources)
    assert set(mapped.fragment_ids) == primary_ids(part)
    all_results: list[PartResult] = [
        verify_result(RequirementsExtraction(requirements=[], gaps=[], contradictions=[]), item)
        for item in pack.parts
    ]
    assert Counter(
        identifier for item in all_results for identifier in item.fragment_ids
    ) == Counter(str(item.fragment_id) for item in source.fragments)


def test_neighbors_never_cross_document_versions() -> None:
    first: ParsedDocument = document(("First document statement.",) * 5)
    second: ParsedDocument = document(("Second document statement.",) * 5)
    pack: ContextPack = builder().build((first, second), "")

    assert {item.version_id for part in pack.parts for item in part.fragments} == {
        first.version_id,
        second.version_id,
    }
    assert all(len({item.version_id for item in part.fragments}) == 1 for part in pack.parts)


def test_single_fragment_budget_fallback_preserves_every_owned_source() -> None:
    source: ParsedDocument = document(("a" * 200, "b" * 200, "c" * 200))
    context_builder: ExtractionContextBuilder = ExtractionContextBuilder(
        CharacterCounter(), ContextPolicy(20000, 200, 64)
    )
    pack: ContextPack = context_builder.build((source,), "")

    assert len(pack.parts) == 3
    assert [item.text for part in pack.parts for item in part.fragments] == [
        item.text for item in source.fragments
    ]
    assert all(len(primary_ids(part)) == 1 for part in pack.parts)
    assert all(context_builder.fits(part.fragments, "") for part in pack.parts)


def test_neighbor_flags_are_measured_in_the_actual_input_budget() -> None:
    source: ParsedDocument = boundary_document()
    context_builder: ExtractionContextBuilder = ExtractionContextBuilder(
        ExpensiveNeighborCounter(), ContextPolicy(20000, 416, 64)
    )
    pack: ContextPack = context_builder.build((source,), "")

    assert all(len(part.fragments) == len(primary_ids(part)) for part in pack.parts)
    assert all(
        part.token_estimate == context_builder.estimate(part.fragments, "", primary_ids(part))
        for part in pack.parts
    )
    assert all(part.token_estimate + 700 + 64 <= 20000 for part in pack.parts)


def test_historical_context_identity_is_rejected_before_reusing_owned_ranges() -> None:
    fragment: DocumentFragment = DocumentFragment(
        UUID(int=102),
        "The service retains source records.",
        SourceLocator(LocatorKind.PAGE, 1, 1, path="page/1/line/1"),
    )
    source: ParsedDocument = ParsedDocument(
        UUID(int=100), UUID(int=101), HASH, "boundary-test", fragment.text, (fragment,)
    )
    pack: ContextPack = builder().build((source,), "")
    # Captured with the same fixture/profile from 54329df, before context ownership.
    previous_digest: str = "7372a8912158d51ba1b4b3ae6f2a4de2dc701dae54ac633c4973b16225b4829c"
    previous_part_id: str = "d527c7593907e1a69495e02d11a6f02b8fb4b807ac95108bd3aacafd10ddee13"
    saved: PartResult = PartResult(
        part_id=previous_part_id, requirements=[], fragment_ids=[str(fragment.fragment_id)]
    )
    original: str = saved.model_dump_json()

    with pytest.raises(Conflict, match="context_changed"):
        ExtractionContextAssembler.validate_context_digest(pack, previous_digest)

    assert pack.parts[0].id != previous_part_id
    assert saved.model_dump_json() == original


def test_unknown_citation_remains_unverified_for_human_review() -> None:
    pack: ContextPack = builder().build((boundary_document(),), "")
    part: ContextPart = pack.parts[0]
    response: RequirementsExtraction = RequirementsExtraction(
        requirements=[
            ExtractedRequirement(
                category=RequirementCategory.FUNCTIONAL,
                original_text="An unsupported model candidate",
                normalized_text="An unsupported model candidate",
                evidence=[Evidence(fragment_id="unknown", quote="Invented source")],
            )
        ],
        gaps=[],
        contradictions=[],
    )

    mapped: PartResult = verify_result(response, part)

    assert len(mapped.requirements) == 1
    assert mapped.requirements[0].sources[0].status == "unverified"
    assert mapped.requirements[0].sources[0].reason == "fragment_not_in_context"
    assert set(mapped.fragment_ids) == primary_ids(part)


@pytest.mark.parametrize(
    "previous_digest",
    [
        "6bd3526dfc5ee275c80ff0b9bf62a0fbc3e0df0259222bc8e6dd28c2d809390b",
        "e8734813791da624fdb1074ec322c37519554d4a26669d9d818b50f7769847d9",
    ],
)
def test_previous_analysis_plan_identity_is_rejected_even_with_unchanged_primary_parts(
    previous_digest: str,
) -> None:
    fragment: DocumentFragment = DocumentFragment(
        UUID(int=102),
        "The service retains source records.",
        SourceLocator(LocatorKind.PAGE, 1, 1, path="page/1/line/1"),
    )
    source: ParsedDocument = ParsedDocument(
        UUID(int=100), UUID(int=101), HASH, "boundary-test", fragment.text, (fragment,)
    )
    pack: ContextPack = builder().build((source,), "")
    # Captured at e6684e6 (pre-closure) and 7f412be (pre-normalization contract),
    # using this exact fixture/profile; source ownership is unchanged.
    saved: PartResult = PartResult(
        part_id="b0547b4f846839440e9f75db6507df7652e13dbaec0aa0da6509fa5ea2ea9546",
        requirements=[],
        fragment_ids=[str(fragment.fragment_id)],
    )
    snapshot: str = saved.model_dump_json()
    assert pack.parts[0].id == saved.part_id
    with pytest.raises(Conflict, match="context_changed"):
        ExtractionContextAssembler.validate_context_digest(pack, previous_digest)
    assert saved.model_dump_json() == snapshot


def test_full_inventory_budget_depends_on_selected_ranges_and_reports_binding_limit() -> None:
    source: ParsedDocument = document(("One long rule " * 360 + ".", "Another obligation."))
    plan: ExtractionContextBuilder = ExtractionContextBuilder(
        CharacterCounter(), ContextPolicy(30000, 1024, 64, input_limit=20000, shared_context=False)
    )
    pack: ContextPack = plan.build((source,), "")
    assert len(pack.parts) == 1
    part: ContextPart = pack.parts[0]
    assert [item.text for item in part.fragments] == [item.text for item in source.fragments]
    available: int = plan.response_estimate(part.fragments) + 64
    for input_limit, output_limit, expected in (
        (part.token_estimate + 64, available, None),
        (part.token_estimate + 63, available, "input"),
        (part.token_estimate + 64, available - 1, "output"),
    ):
        measured: ExtractionContextBuilder = ExtractionContextBuilder(
            CharacterCounter(),
            ContextPolicy(30000, output_limit, 64, input_limit=input_limit, shared_context=False),
        )
        assert measured.split_reason(part.fragments, "") == expected


def test_every_row_requires_its_own_wrapped_condition() -> None:
    source: ParsedDocument = document(
        ("When publishing finishes, release the lease only after", "all replicas acknowledge.")
    )
    part: ContextPart = builder().build((source,), "").parts[0]
    broken: ExtractiveInventory = ExtractiveInventory.model_validate(
        {
            "requirements": [
                {"category": "functional", "source_fragment_ids": ["f0", "f1"]},
                {"category": "constraint", "source_fragment_ids": ["f0"]},
            ],
            "non_requirement_fragments": [],
            "contradictions": [],
        }
    )
    with pytest.raises(SourceInventoryValidationFailure, match="wrapped"):
        bind_inventory(broken, part)


def test_ordered_inventory_keeps_all_data_and_only_discards_document_labels() -> None:
    source: ParsedDocument = document(
        ("Edition 1.5. Customer specification.", "Each export includes a signed manifest.")
    )
    part: ContextPart = builder().build((source,), "").parts[0]
    rows: ClassifiedInventory = ClassifiedInventory.model_validate(
        {
            "rows": [
                {"category": "author_or_revision", "source_fragment_ids": ["f0:0:13", "f0:13:36"]},
                {"category": "data", "source_fragment_ids": ["f1"]},
            ],
            "contradictions": [],
        }
    )
    result: RequirementsInventory = bind_inventory(rows.inventory(), part)
    assert [item.normalized_text for item in result.requirements] == [
        "Each export includes a signed manifest."
    ]
    assert len(result.non_requirement_fragments) == 2


def test_markdown_retains_line_groups_and_distinct_selectable_ranges() -> None:
    source: ParsedDocument = document(
        (
            "Revision 2.0. Service charter.",
            "If competing clients request a ticket,",
            "one wins. The others receive a notice.",
        )
    )
    source = replace(
        source,
        fragments=tuple(
            replace(item, locator=SourceLocator(LocatorKind.LINES, index, index))
            for index, item in enumerate(source.fragments, 1)
        ),
    )
    plan: ExtractionContextBuilder = ExtractionContextBuilder(
        CharacterCounter(), ContextPolicy(20000, 4096, 64)
    )
    part: ContextPart = plan.build((source,), "").parts[0]
    groups: list[list[str]] = json.loads(part.messages[1].content)["line_groups"]
    assert groups == [["f0:0:14", "f0:14:30"], ["f1", "f2:0:10", "f2:10:38"]]
    older: ContextPart = plan.for_prompt_version("extract-17").build((source,), "").parts[0]
    assert "line_groups" not in json.loads(older.messages[1].content)

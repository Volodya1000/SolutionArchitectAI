import json
from typing import Final

import pytest

from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSelection,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ExtractiveInventory,
)
from tools.fake_llm.server import structured_answer

RULE: Final[str] = "R-04 Просматривать сводку за выбранный день."


@pytest.mark.parametrize(
    ("matching_source", "registry_present"), [(False, True), (True, True), (False, False)]
)
def test_fake_gap_does_not_substitute_an_unrelated_requirement_for_neighbor_evidence(
    matching_source: bool,
    registry_present: bool,
) -> None:
    payload: dict[str, object] = {
        "role": "clarification",
        "fragments": [
            {"fragment_id": "f0", "text": "Сохранять исходные записи.", "context_only": False},
            {"fragment_id": "f1", "text": RULE, "context_only": True},
        ],
        "requirements": [{"id": "r0", "fragment_ids": ["f1" if matching_source else "f0"]}]
        if registry_present
        else [],
    }
    response: object = json.loads(
        structured_answer({"messages": [{"role": "user", "content": json.dumps(payload)}]})
    )
    assert isinstance(response, dict)
    questions: object = response["questions"]
    assert isinstance(questions, list)
    if not matching_source:
        assert not questions
        return
    assert len(questions) == 1
    candidate: object = questions[0]
    assert isinstance(candidate, dict)
    assert candidate["requirement_ids"] == ["r0"]
    assert candidate["evidence"] == [{"fragment_id": "f1", "quote": RULE}]


def test_fake_extraction_keeps_long_physical_sources_within_the_selection_cap() -> None:
    aliases: list[str] = [f"f0:{index * 10}:{(index + 1) * 10}" for index in range(41)]
    payload: dict[str, object] = {
        "fragments": [
            {"fragment_id": alias, "text": "An explicit processing requirement. "}
            for alias in aliases
        ],
        "primary_fragment_ids": aliases,
    }
    answer: ExtractiveInventory = ExtractiveInventory.model_validate_json(
        structured_answer(
            {
                "messages": [
                    {
                        "role": "system",
                        "content": json.dumps(ExtractiveInventory.model_json_schema()),
                    },
                    {"role": "user", "content": json.dumps(payload)},
                ]
            }
        )
    )
    selected: list[str] = [
        alias for item in answer.requirements for alias in item.source_fragment_ids
    ]
    assert selected == aliases
    assert len(selected) == len(set(selected))
    assert max(len(item.source_fragment_ids) for item in answer.requirements) <= 20


def test_fake_two_questions_keep_distinct_physical_norms_after_range_selection() -> None:
    payload: dict[str, object] = {
        "role": "clarification",
        "fragments": [
            {"fragment_id": "f0:0:16", "text": "Первое условие. "},
            {"fragment_id": "f0:16:35", "text": "[clarification:two]"},
            {"fragment_id": "f1", "text": "Второе условие."},
        ],
        "requirements": [
            {"id": "r0", "fragment_ids": ["f0:0:16", "f0:16:35"]},
            {"id": "r1", "fragment_ids": ["f1"]},
        ],
    }
    response: ClarificationSelection = ClarificationSelection.model_validate_json(
        structured_answer(
            {
                "messages": [
                    {
                        "role": "system",
                        "content": json.dumps(ClarificationSelection.model_json_schema()),
                    },
                    {"role": "user", "content": json.dumps(payload)},
                ]
            }
        )
    )
    assert len(response.questions) == 2
    assert response.questions[0].subject_fragment_ids == ["f0:0:16"]
    assert response.questions[1].subject_fragment_ids == ["f1"]

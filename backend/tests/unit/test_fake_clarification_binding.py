import json
from typing import Final

import pytest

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

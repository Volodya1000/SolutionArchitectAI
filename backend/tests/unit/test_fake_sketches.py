import json

import pytest

from solution_architect_ai.application.internal.models.sketch_agent_models import SketchResponse
from solution_architect_ai.application.models.inbound.sketch_graph_models import SketchEvidence
from tools.fake_llm.server import task_answer


@pytest.mark.parametrize(
    ("kind", "operation", "expected"),
    [
        ("data_flow", "create_sketch", ("upstream", "consumer", "flow", "Передача данных")),
        ("intersystem", "revise_sketch", ("consumer", "upstream", "call", "Запрос данных")),
    ],
)
def test_local_simulator_returns_a_labelled_sketch_through_chat_completions(
    kind: str, operation: str, expected: tuple[str, str, str, str]
) -> None:
    prompt: str = json.dumps(
        {
            "operation": operation,
            "kind": kind,
            "sources": [{"ref": "S7", "text": "Датчик передаёт температуру."}],
            "architect_instruction": "Запрос после проверки",
        }
    )
    response: SketchResponse = SketchResponse.model_validate_json(
        task_answer({"messages": [{"role": "user", "content": prompt}]}, prompt)
    )
    (edge,) = response.edges
    assert response.kind == kind
    assert (edge.source, edge.target, edge.kind, edge.label) == expected
    assert edge.condition == ("Запрос после проверки" if operation == "revise_sketch" else "")
    assert edge.evidence == (SketchEvidence(ref="S7", quote="Датчик передаёт температуру."),)
    assert response.notes == ("Демонстрационный ответ локального симулятора fake-chat.",)

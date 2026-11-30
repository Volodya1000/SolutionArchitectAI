import json
from pathlib import Path
from typing import Final

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.models.inbound.architecture_dto import EditDraft
from solution_architect_ai.presentation.api import create_http_app

FIXTURE: Final[Path] = Path(__file__).parents[1] / "fixtures/pr4a/reporting-draft.json"


def test_nested_nonfinite_command_is_rejected_at_http_boundary() -> None:
    view: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))["views"][0]
    view["scale"] = "Infinity"
    with pytest.raises(ValidationError):
        EditDraft.model_validate(
            {"expected_version": 1, "commands": [{"kind": "put_view", "view": view}]}
        )


def test_openapi_does_not_emit_redundant_integer_number_unions() -> None:
    schema: dict[str, object] = create_http_app().openapi()
    encoded: str = json.dumps(schema)
    assert '"type": "integer"}, {"type": "number"}' not in encoded

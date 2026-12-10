import json
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID

from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.codec import decode_model

LOADER: Final[UUID] = UUID("755c8bdc-9f7f-56e2-8336-c56286d476a6")
DATA_VIEW: Final[UUID] = UUID("a52a3729-c766-5cdb-b6fe-b550dca6b807")
CALL_VIEW: Final[UUID] = UUID("d111fe51-36c5-53b9-8ad1-06adbe3566ce")
DATA_NODE: Final[UUID] = UUID("0f6f8d58-9983-529a-9d10-c40dc273588c")
CALL_NODE: Final[UUID] = UUID("77e36d54-ee08-5653-84a3-6764bda14b6d")


def reporting_workspace(workspace_id: UUID, task_id: UUID) -> ArchitectureModel:
    path: Path = Path(__file__).parents[1] / "tests/fixtures/pr4b/reference-mapping.json"
    document: dict[str, object] = json.loads(path.read_bytes())
    decoded: DecodedModel = decode_model(json.dumps(document["runtime_document"]))
    assert decoded.validation.valid, decoded.validation.issues
    assert decoded.model is not None
    model: ArchitectureModel = decoded.model
    assert model.scope is not None
    return replace(model, workspace_id=workspace_id, scope=replace(model.scope, task_id=task_id))

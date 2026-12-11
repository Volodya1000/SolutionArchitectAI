import json
from datetime import UTC, datetime
from hashlib import sha256
from typing import Final
from uuid import UUID

import pytest
from langchain_core.messages import BaseMessage
from pydantic import JsonValue, TypeAdapter

from backend.test_helpers.sketches import sketch_graph
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_manifest import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_generation_snapshot import (
    generation_snapshot,
)
from solution_architect_ai.application.internal.architecture.sketches.sketch_proposal_context import (
    attach_sketch,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    ComponentDesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.prompts.design_prompt import (
    CONTRACT_VERSION,
    PROMPT_VERSION,
    design_messages,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    PROMPT_VERSION as STRUCTURED_PROMPT_VERSION,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import SketchKind
from solution_architect_ai.application.models.inbound.sketch_models import SketchView
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel, View, ViewFolder
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.infrastructure.llm.structured_model import messages_for

JSON_OBJECT: Final[TypeAdapter[dict[str, JsonValue]]] = TypeAdapter(dict[str, JsonValue])
SAFE_PROFILE: Final[str] = '{"endpoint_kind":"local","model":"test-model","temperature":0}'


def context_fixture() -> DesignContext:
    requirement: Requirement = Requirement(
        UUID(int=2),
        1,
        "REQ-X",
        RequirementCategory.FUNCTIONAL,
        "Компонент ежедневно загружает продажи и учитывает задержку исходных данных.",
        "Компонент ежедневно загружает продажи и учитывает задержку исходных данных.",
        "needs_review",
    )
    folder: ViewFolder = ViewFolder(UUID(int=3), "Логические виды")
    view: View = View(UUID(int=4), "Обработка отчётов", folder.id, "logical")
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=1),
        "Отчётность",
        requirements=(requirement,),
        folders=(folder,),
        views=(view,),
        tree_order=(folder.id, view.id),
    )
    return build_context(
        model,
        EntityRevision(requirement.id, 1),
        view.id,
        "Назначить ответственность за загрузку продаж.",
    )


@pytest.mark.parametrize("mismatch", [None, "chat", "base"])
def test_sketch_handoff_freezes_exact_untrusted_graph_and_rejects_wrong_basis(
    mismatch: str | None,
) -> None:
    context: DesignContext = context_fixture()
    chat_id: UUID = UUID(int=20)
    sketch: SketchView = SketchView(
        sketch_id=UUID(int=21),
        message_id=UUID(int=21),
        task_id=UUID(int=22),
        chat_id=chat_id,
        parent_sketch_id=None,
        version=1,
        source=DraftDiagramSource(version=2, digest="b" * 64),
        revision_label="Pinned draft",
        model_digest="b" * 64,
        kind=SketchKind.DATA_FLOW,
        instruction="Sketch idea",
        graph=sketch_graph(SketchKind.DATA_FLOW),
        puml="@startuml\n@enduml",
        svg_digest="c" * 64,
        created_at=datetime(2026, 12, 11, tzinfo=UTC),
    )
    if mismatch is not None:
        with pytest.raises(ArchitectureFailure) as failure:
            attach_sketch(
                context,
                sketch,
                UUID(int=999) if mismatch == "chat" else chat_id,
                "f" * 64 if mismatch == "base" else sketch.model_digest,
            )
        assert failure.value.code == "sketch_proposal_base_mismatch"
        return
    attached: DesignContext = attach_sketch(context, sketch, chat_id, sketch.model_digest)
    frozen: DesignContextManifest = MANIFEST_ADAPTER.validate_json(attached.manifest_json)
    assert frozen.source_sketch is not None
    assert frozen.source_sketch.sketch_id == sketch.sketch_id
    assert frozen.source_sketch.graph == sketch.graph
    assert attached.model == context.model
    assert attached.input_digest != context.input_digest
    assert MANIFEST_ADAPTER.validate_json(context.manifest_json).source_sketch is None
    assert design_messages(attached)[-1].content == attached.manifest_json


@pytest.mark.parametrize("mode", list(StructuredMode))
def test_snapshot_preserves_exact_initial_adapter_messages_schema_and_versions(
    mode: StructuredMode,
) -> None:
    context: DesignContext = context_fixture()
    profile: ModelProfile = ModelProfile("test-model", mode, 16000, 2000, 500)
    snapshot: dict[str, JsonValue] = JSON_OBJECT.validate_json(
        generation_snapshot(context, profile, SAFE_PROFILE)
    )
    actual: list[BaseMessage] = messages_for(
        StructuredRequest(design_messages(context), profile), ComponentDesignResponse
    )
    roles: dict[str, str] = {"system": "system", "human": "user", "ai": "assistant"}
    expected_messages: list[dict[str, JsonValue]] = []
    message: BaseMessage
    for message in actual:
        assert isinstance(message.content, str)
        expected_messages.append({"role": roles[message.type], "content": message.content})
    assert snapshot["version"] == "proposal-generation-snapshot-1"
    assert snapshot["prompt_version"] == PROMPT_VERSION
    assert snapshot["contract_version"] == CONTRACT_VERSION
    assert snapshot["structured_prompt_version"] == STRUCTURED_PROMPT_VERSION
    assert snapshot["input_digest"] == context.input_digest
    assert snapshot["mode"] == mode.value
    assert snapshot["messages"] == expected_messages
    assert snapshot["response_schema"] == ComponentDesignResponse.model_json_schema()
    assert expected_messages[-1] == {"role": "user", "content": context.manifest_json}


def test_snapshot_hashes_exact_safe_configuration_and_full_initial_envelope() -> None:
    context: DesignContext = context_fixture()
    profile: ModelProfile = ModelProfile("test-model", StructuredMode.JSON_TEXT, 16000, 2000, 500)
    snapshot_json: str = generation_snapshot(context, profile, SAFE_PROFILE)
    snapshot: dict[str, JsonValue] = JSON_OBJECT.validate_json(snapshot_json)
    expected_profile: dict[str, JsonValue] = {
        "name": "test-model",
        "mode": "json_text",
        "context_window": 16000,
        "output_limit": 2000,
        "service_tokens": 500,
    }
    profile_payload: dict[str, JsonValue] = {
        "model_profile": expected_profile,
        "profile_json": SAFE_PROFILE,
    }
    assert snapshot["model_profile"] == expected_profile
    assert snapshot["profile_json"] == SAFE_PROFILE
    assert (
        snapshot["profile_digest"]
        == sha256(
            json.dumps(
                profile_payload,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
    )
    snapshot_digest: JsonValue = snapshot.pop("snapshot_digest")
    assert (
        snapshot_digest
        == sha256(
            json.dumps(
                snapshot, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
    )
    assert generation_snapshot(context, profile, SAFE_PROFILE) == snapshot_json
    changed: dict[str, JsonValue] = JSON_OBJECT.validate_json(
        generation_snapshot(
            context, profile, SAFE_PROFILE.replace('"temperature":0', '"temperature":0.2')
        )
    )
    assert changed["profile_digest"] != snapshot["profile_digest"]
    assert changed["snapshot_digest"] != snapshot_digest


def test_snapshot_contains_only_supplied_safe_profile_and_no_ambient_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel: str = "synthetic-secret-that-must-never-be-persisted"
    monkeypatch.setenv("OPENAI_API_KEY", sentinel)
    snapshot: str = generation_snapshot(
        context_fixture(),
        ModelProfile("test-model", StructuredMode.NATIVE_JSON_SCHEMA, 16000, 2000),
        SAFE_PROFILE,
    )
    assert sentinel not in snapshot
    assert "OPENAI_API_KEY" not in snapshot
    assert "api_key" not in snapshot
    assert "reasoning_content" not in snapshot

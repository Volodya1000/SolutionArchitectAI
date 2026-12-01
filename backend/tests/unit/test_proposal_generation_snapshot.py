import json
from hashlib import sha256
from typing import Final
from uuid import UUID

import pytest
from langchain_core.messages import BaseMessage
from pydantic import JsonValue, TypeAdapter

from solution_architect_ai.application.internal.architecture.design_context import build_context
from solution_architect_ai.application.internal.architecture.proposal_generation_snapshot import (
    generation_snapshot,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.prompts.design_prompt import (
    CONTRACT_VERSION,
    PROMPT_VERSION,
    design_messages,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel, View, ViewFolder
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.infrastructure.llm.structured_model import messages_for

JSON_OBJECT: Final[TypeAdapter[dict[str, JsonValue]]] = TypeAdapter(dict[str, JsonValue])
SAFE_PROFILE: Final[str] = '{"endpoint_kind":"local","model":"test-model","temperature":0}'
LANGUAGE_GUIDANCE: Final[str] = (
    "Preserve the source language in human-readable fields; do not translate source prose."
)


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
        StructuredRequest(design_messages(context), profile), DesignResponse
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
    assert snapshot["structured_prompt_version"] == "structured-3"
    assert snapshot["input_digest"] == context.input_digest
    assert snapshot["mode"] == mode.value
    assert snapshot["messages"] == expected_messages
    assert snapshot["response_schema"] == DesignResponse.model_json_schema()
    assert expected_messages[-1] == {"role": "user", "content": context.manifest_json}
    assert any(LANGUAGE_GUIDANCE in str(item["content"]) for item in expected_messages)
    schema_messages: list[dict[str, JsonValue]] = [
        item
        for item in expected_messages
        if str(item["content"]).startswith(
            "Return exactly one JSON object matching this JSON Schema."
        )
    ]
    if mode == StructuredMode.JSON_TEXT:
        assert len(schema_messages) == 1
        assert '"title":"DesignResponse"' in str(schema_messages[0]["content"])
    else:
        assert not schema_messages
        assert len(expected_messages) == 3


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

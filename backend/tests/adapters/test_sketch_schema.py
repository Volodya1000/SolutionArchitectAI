import json
from typing import cast

import httpx
import pytest
from backend.test_helpers.model_http_clients import model_http_clients
from backend.test_helpers.sketches import sketch_graph
from langchain_openai import ChatOpenAI

from solution_architect_ai.application.internal.models.sketch_agent_models import (
    ColdStartSketchResponse,
    SketchResponse,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchKind,
    SketchNode,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.infrastructure.llm.response_decoder import decode_response
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel


def mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return cast(dict[str, object], value)


def node_id_schema(request: dict[str, object]) -> dict[str, object]:
    response_format: dict[str, object] = mapping(request["response_format"])
    assert response_format["type"] == "json_schema"
    envelope: dict[str, object] = mapping(response_format["json_schema"])
    assert envelope["strict"] is True
    schema: dict[str, object] = mapping(envelope["schema"])
    nodes: dict[str, object] = mapping(mapping(schema["properties"])["nodes"])
    node: dict[str, object] = mapping(nodes["items"])
    reference: object = node.get("$ref")
    if isinstance(reference, str):
        node = mapping(mapping(schema["$defs"])[reference.rsplit("/", 1)[-1]])
    return mapping(mapping(node["properties"])["existing_object_id"])


@pytest.mark.anyio
@pytest.mark.parametrize("empty_catalog", [True, False])
async def test_native_wire_schema_limits_only_cold_start_object_identity(
    empty_catalog: bool,
) -> None:
    expected: SketchResponse = SketchResponse(
        **sketch_graph(SketchKind.DATA_FLOW).model_dump(exclude={"sources"})
    )
    if empty_catalog:
        nodes: tuple[SketchNode, ...] = tuple(
            SketchNode(**{**node.model_dump(), "existing_object_id": None})
            for node in expected.nodes
        )
        expected = SketchResponse(**{**expected.model_dump(), "nodes": nodes})
    schema: type[SketchResponse] = ColdStartSketchResponse if empty_catalog else SketchResponse
    received: list[dict[str, object]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        received.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "test",
                "object": "chat.completion",
                "created": 1,
                "model": "test",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": expected.model_dump_json()},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    async with model_http_clients(respond) as clients:
        model: ChatOpenAI = ChatOpenAI(
            model="test",
            api_key="local-test",
            base_url="http://local.test/v1",
            http_async_client=clients.asynchronous,
            http_client=clients.synchronous,
            max_retries=0,
            streaming=False,
            stream_usage=False,
            http_socket_options=(),
        )
        response: StructuredResponse[SketchResponse] = await LangChainStructuredModel(model).invoke(
            StructuredRequest(
                (StructuredMessage(MessageRole.USER, "Produce the requested sketch."),),
                ModelProfile("test", StructuredMode.NATIVE_JSON_SCHEMA, 16384, 4096),
            ),
            schema,
        )
    result: SketchResponse = decode_response(response, schema)
    assert isinstance(result, SketchResponse)
    assert isinstance(result, schema)
    assert result.model_dump() == expected.model_dump()
    assert len(received) == 1
    identity_schema: dict[str, object] = node_id_schema(received[0])
    if empty_catalog:
        assert identity_schema["type"] == "null"
        assert "anyOf" not in identity_schema
        assert "format" not in identity_schema
    else:
        assert identity_schema["anyOf"] == [{"format": "uuid", "type": "string"}, {"type": "null"}]

from fastapi import FastAPI
from starlette.types import ASGIApp

from solution_architect_ai.presentation.response_policy import (
    API_RESPONSE_HEADERS,
    ApiResponsePolicy,
)


def document_api_headers(schema: dict[str, object]) -> None:
    paths: object = schema.get("paths")
    if not isinstance(paths, dict):
        return
    for path, operations in paths.items():
        if not str(path).startswith("/api/") or not isinstance(operations, dict):
            continue
        document_operation_headers(operations)


def document_operation_headers(operations: dict[str, object]) -> None:
    for operation in operations.values():
        if isinstance(operation, dict):
            document_response_headers(operation.get("responses"))


def document_response_headers(responses: object) -> None:
    if not isinstance(responses, dict):
        return
    for response in responses.values():
        if isinstance(response, dict):
            headers: object = response.setdefault("headers", {})
            if isinstance(headers, dict):
                headers.update(API_RESPONSE_HEADERS)


def simplify_numeric_unions(value: object) -> object:
    """Integer is a subset of number; keep an equivalent union for TypeScript clients."""
    if isinstance(value, list):
        return [simplify_numeric_unions(item) for item in value]
    if not isinstance(value, dict):
        return value
    result: dict[str, object] = {
        str(key): simplify_numeric_unions(item) for key, item in value.items()
    }
    alternatives: object = result.get("anyOf")
    if isinstance(alternatives, list) and {"type": "number"} in alternatives:
        result["anyOf"] = [item for item in alternatives if item != {"type": "integer"}]
    return result


class HttpApp(FastAPI):
    def build_middleware_stack(self) -> ASGIApp:
        # Wrap ServerErrorMiddleware as well, so unexpected 500 responses cannot
        # escape the common policy. File-specific headers stay in file_responses.
        return ApiResponsePolicy(super().build_middleware_stack())

    def openapi(self) -> dict[str, object]:
        schema: object = simplify_numeric_unions(super().openapi())
        if not isinstance(schema, dict):
            raise TypeError("OpenAPI must be an object")
        document_api_headers(schema)
        return schema

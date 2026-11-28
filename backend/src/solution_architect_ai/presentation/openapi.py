from fastapi import FastAPI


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
    def openapi(self) -> dict[str, object]:
        schema: object = simplify_numeric_unions(super().openapi())
        if not isinstance(schema, dict):
            raise TypeError("OpenAPI must be an object")
        return schema

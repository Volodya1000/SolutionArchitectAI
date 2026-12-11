"""Independent reader of the documented compact interaction prompt transport."""

from pydantic import JsonValue


def restored_table(value: JsonValue) -> list[dict[str, JsonValue]]:
    assert isinstance(value, dict)
    columns: JsonValue = value["columns"]
    rows: JsonValue = value["rows"]
    assert isinstance(columns, list)
    assert isinstance(rows, list)
    names: list[str] = [item for item in columns if isinstance(item, str)]
    return [dict(zip(names, row, strict=True)) for row in rows if isinstance(row, list)]


def restored_text(aliases: dict[str, JsonValue], key: str) -> str:
    value: JsonValue = aliases[key]
    assert isinstance(value, dict)
    text: JsonValue = value.get("text")
    if isinstance(text, str):
        return text
    source: JsonValue = value.get("text_source")
    if isinstance(source, dict):
        ref: JsonValue = source["ref"]
        start: JsonValue = source["start"]
        end: JsonValue = source["end"]
        assert isinstance(ref, str)
        assert isinstance(start, int)
        assert isinstance(end, int)
        return restored_text(aliases, ref)[start:end]
    parts: JsonValue = value["text_parts"]
    assert isinstance(parts, list)
    result: str = ""
    for part in parts:
        assert isinstance(part, dict)
        if "text" in part:
            assert isinstance(part["text"], str)
            result += part["text"]
        else:
            assert isinstance(part["full_source"], str)
            result += restored_text(aliases, part["full_source"])
    return result

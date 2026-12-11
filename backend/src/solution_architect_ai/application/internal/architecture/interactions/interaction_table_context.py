from pydantic import JsonValue


def prompt_tables(payload: dict[str, JsonValue]) -> dict[str, JsonValue]:
    model: JsonValue = payload.get("model")
    if not isinstance(model, dict):
        return payload
    model = dict(model)
    for collection in ("objects", "relationships", "rules", "sources"):
        records: JsonValue = model.get(collection)
        if (
            not isinstance(records, list)
            or not records
            or not all(isinstance(item, dict) for item in records)
        ):
            continue
        dictionaries: list[dict[str, JsonValue]] = [
            item for item in records if isinstance(item, dict)
        ]
        columns: list[str] = sorted({key for item in dictionaries for key in item})
        column_values: list[JsonValue] = list(columns)
        model[collection] = {
            "columns": column_values,
            "rows": [[item.get(key) for key in columns] for item in dictionaries],
        }
    return {**payload, "model": model}

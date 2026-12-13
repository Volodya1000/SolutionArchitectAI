from solution_architect_ai.application.internal.models.clarification_context_models import (
    ContextSource,
)


def compact_source_exclusions(sources: list[ContextSource]) -> dict[int, set[str]]:
    # Keep context_only explicit: final ownership can turn false into true after
    # planning. Repeated location metadata is inherited by ranges of the same source.
    seen: set[tuple[str, str]] = set()
    excluded: dict[int, set[str]] = {}
    for index, source in enumerate(sources):
        fields: set[str] = set() if source.table_header else {"table_header"}
        location: tuple[str, str] = (source.fragment_id.split(":")[0], source.location)
        if location in seen:
            fields.add("location")
        seen.add(location)
        excluded[index] = fields
    return excluded

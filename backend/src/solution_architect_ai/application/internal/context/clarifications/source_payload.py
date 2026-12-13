from solution_architect_ai.application.internal.models.clarification_context_models import (
    ContextSource,
    RequirementContext,
)
from solution_architect_ai.application.internal.models.clarification_review_input import (
    SourceReviewPayload,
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


def requirement_payload_exclusions(requirements: list[RequirementContext]) -> dict[int, set[str]]:
    excluded: dict[int, set[str]] = {}
    for index, requirement in enumerate(requirements):
        fields: set[str] = set()
        if requirement.original_text == requirement.normalized_text:
            fields.add("original_text")
        if requirement.verbatim_sources:
            fields.add("evidence")
        if fields:
            excluded[index] = fields
    return excluded


def source_review_payload_json(
    payload: SourceReviewPayload, *, selections: bool, compact: bool
) -> str:
    if not selections:
        return payload.model_dump_json(exclude={"fragments": {"__all__": {"location"}}})
    if not compact:
        return payload.model_dump_json(
            exclude={"fragments": compact_source_exclusions(payload.fragments)}
        )
    return payload.model_dump_json(
        exclude={
            "fragments": {
                index: fields | {"context_only"}
                for index, fields in compact_source_exclusions(payload.fragments).items()
            },
            "question": {"basis", "dependent_decision"}
            | ({"text"} if payload.components else set()),
            "components": {"__all__": {"basis", "dependent_decision", "mandatory_conflict"}},
        }
    )

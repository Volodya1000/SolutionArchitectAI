from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.context.clarifications.source_labels import (
    source_location,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ContextSource,
    RequirementContext,
)
from solution_architect_ai.application.internal.models.clarification_review_input import (
    SourceReviewPayload,
)


def review_prompt_fragments(
    context: ClarificationContext, *, selectable: bool, locations: bool, dense: bool
) -> list[ContextSource]:
    if selectable:
        return [
            ContextSource(
                fragment_id=alias,
                text=fragment.text,
                location=source_location(fragment.locator, context.pipeline_versions)
                if locations and (not dense or fragment.locator.section)
                else "",
            )
            for alias, fragment in review_source_bindings(context).items()
        ]
    aliases: dict[str, str] = {
        identifier: alias for alias, identifier in context.source_aliases.items()
    }
    return [
        ContextSource(fragment_id=aliases[str(fragment.fragment_id)], text=fragment.text)
        for fragment in context.part.fragments
    ]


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


def complete_ranges(requirement: RequirementContext, texts: dict[str, str] | None) -> bool:
    return texts is not None and all(
        item.candidate_quote == texts.get(item.fragment_id) for item in requirement.evidence
    )


def requirement_payload_exclusions(
    requirements: list[RequirementContext], *, verbatim_texts: dict[str, str] | None = None
) -> dict[int, set[str]]:
    excluded: dict[int, set[str]] = {}
    for index, requirement in enumerate(requirements):
        fields: set[str] = set()
        if requirement.original_text == requirement.normalized_text:
            fields.add("original_text")
        if requirement.verbatim_sources:
            fields.add("evidence")
            if complete_ranges(requirement, verbatim_texts):
                fields.add("normalized_text")
        if fields:
            excluded[index] = fields
    return excluded


def source_review_payload_json(
    payload: SourceReviewPayload,
    *,
    selections: bool,
    compact: bool,
    dense: bool = False,
    include_choice: bool = False,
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
                index: fields | {"context_only"} | ({"table_header"} if dense else set())
                for index, fields in compact_source_exclusions(payload.fragments).items()
            },
            "question": (set() if include_choice else {"basis", "dependent_decision"})
            | ({"text"} if payload.components else set()),
            "components": {"__all__": {"basis", "dependent_decision", "mandatory_conflict"}},
        }
    )

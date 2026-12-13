from dataclasses import replace
from types import MappingProxyType

from solution_architect_ai.application.internal.context.clarifications.citation_context import (
    cited_fragment_span,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_sources import (
    canonical_fragments,
    source_pins_match,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


def with_question_sources(
    context: ClarificationContext,
    question: ClarificationQuestion,
) -> ClarificationContext:
    """Every audit window retains the complete norm whose decision is being judged."""
    sources: list[SourceRef] = [*question.sources]
    if (
        context.pipeline_versions is not None
        and context.pipeline_versions.clarification_review_prompt_version
        in {
            "clarify-review-13",
            "clarify-review-14",
            "clarify-review-15",
            "clarify-review-16",
            "clarify-review-17",
            "clarify-review-18",
        }
    ):
        sources.extend(
            source
            for requirement in context.requirements
            if requirement.id in question.requirement_ids
            for source in requirement.sources
        )
    mandatory: tuple[ContextFragment, ...] = tuple(
        cited_fragment_span(fragment, sources)
        for fragment in context.all_fragments or context.part.fragments
        if any(source_pins_match(source, fragment) for source in sources)
    )
    missing: tuple[ContextFragment, ...] = tuple(
        fragment
        for fragment in mandatory
        if not any(
            existing.fragment_id == fragment.fragment_id and fragment.text in existing.text
            for existing in context.part.fragments
        )
    )
    fragments: tuple[ContextFragment, ...] = tuple(
        dict.fromkeys((*missing, *context.part.fragments))
    )
    if (
        context.pipeline_versions is not None
        and context.pipeline_versions.clarification_review_prompt_version
        in {
            "clarify-review-13",
            "clarify-review-14",
            "clarify-review-15",
            "clarify-review-16",
            "clarify-review-17",
            "clarify-review-18",
        }
    ):
        fragments = canonical_fragments(fragments)
    part: ContextPart = replace(context.part, fragments=fragments)
    return replace(
        context,
        part=part,
        source_aliases=MappingProxyType(
            {
                alias: str(item.fragment_id)
                for alias, item in source_selection_bindings(part).items()
            }
        ),
        requirement_ids=frozenset(str(item.id) for item in context.requirements),
    )

from dataclasses import replace
from types import MappingProxyType

from solution_architect_ai.application.internal.context.clarifications.citation_context import (
    cited_fragment_span,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_sources import (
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


def with_question_sources(
    context: ClarificationContext,
    question: ClarificationQuestion,
) -> ClarificationContext:
    """Every audit window retains the complete norm whose decision is being judged."""
    mandatory: tuple[ContextFragment, ...] = tuple(
        cited_fragment_span(fragment, question.sources)
        for fragment in context.all_fragments or context.part.fragments
        if any(source_pins_match(source, fragment) for source in question.sources)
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

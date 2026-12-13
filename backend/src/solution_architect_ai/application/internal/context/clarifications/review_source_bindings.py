from dataclasses import replace
from typing import Final

from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)

REVIEW_QUOTE_LIMIT: Final[int] = 8000


def review_source_bindings(context: ClarificationContext) -> dict[str, ContextFragment]:
    if (
        context.pipeline_versions is not None
        and context.pipeline_versions.clarification_review_prompt_version
        in {
            "clarify-review-11",
            "clarify-review-15",
            "clarify-review-16",
            "clarify-review-17",
            "clarify-review-18",
        }
    ):
        return source_selection_bindings(context.part)
    bindings: dict[str, ContextFragment] = {}
    index: int
    fragment: ContextFragment
    for index, fragment in enumerate(context.part.fragments):
        offset: int
        for offset in range(0, len(fragment.text), REVIEW_QUOTE_LIMIT):
            alias: str = (
                f"f{index}" if len(fragment.text) <= REVIEW_QUOTE_LIMIT else f"f{index}:{offset}"
            )
            bindings[alias] = replace(
                fragment,
                text=fragment.text[offset : offset + REVIEW_QUOTE_LIMIT],
                offset=fragment.offset + offset,
            )
    return bindings

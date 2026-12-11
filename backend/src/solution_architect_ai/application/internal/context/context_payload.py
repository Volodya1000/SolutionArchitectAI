from dataclasses import dataclass, field

from solution_architect_ai.application.internal.context.context_models import ContextSourceUnit


@dataclass(frozen=True)
class PromptFragment:
    fragment_id: str
    text: str
    section: str
    path: str
    context_only: bool = False


@dataclass(frozen=True)
class ContextPayload:
    analysis_scope: str
    fragments: list[PromptFragment]
    source_units: list[ContextSourceUnit] = field(default_factory=list)

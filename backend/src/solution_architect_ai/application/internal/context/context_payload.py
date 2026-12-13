from dataclasses import dataclass


@dataclass(frozen=True)
class PromptFragment:
    fragment_id: str
    text: str
    section: str
    path: str
    context_only: bool = False


@dataclass(frozen=True)
class InventoryPromptFragment(PromptFragment):
    parser_section_heading: bool | None = None


@dataclass(frozen=True)
class ContextPayload:
    analysis_scope: str
    fragments: list[PromptFragment]


@dataclass(frozen=True)
class InventoryContextPayload(ContextPayload):
    primary_fragment_ids: list[str]

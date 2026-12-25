"""Bounded, untrusted decision evidence shared by all conversations of a task."""

from types import MappingProxyType
from typing import Final
from uuid import UUID, uuid4

from solution_architect_ai.application.internal.context.chat.chat_context_builder import (
    pending_question_index,
)
from solution_architect_ai.application.internal.context.discussion.task_requirements import (
    Candidate,
    RequirementsContext,
    TaskRequirements,
)
from solution_architect_ai.application.internal.prompts.chat_prompts import MEMORY_INSTRUCTIONS
from solution_architect_ai.application.internal.validation.requirement_mentions import (
    requirement_code,
)
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.decision_memory_models import (
    DecisionMemoryEntry,
    DecisionMemoryView,
)
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import TokenCounter
from solution_architect_ai.domain.architecture.checks import Freshness
from solution_architect_ai.domain.architecture.model import DecisionStatus
from solution_architect_ai.domain.messages import MessageRole

MEMORY_CHARACTERS: Final[int] = 24000


class MemoryEvidence(DTO):
    ref: str
    quote: str
    status: str
    location: str


class MemoryDecision(DTO):
    ref: str
    revision: int
    title: str
    proposal: str
    alternative: str
    basis: tuple[str, ...]
    status: DecisionStatus
    freshness: Freshness
    applicable: bool
    requirements: tuple[str, ...]
    rules: tuple[str, ...]
    sources: tuple[MemoryEvidence, ...]
    original_message_ref: str | None
    missing_links: tuple[str, ...]


class MemoryContext(DTO):
    version: int | None
    model_digest: str | None
    decisions: list[MemoryDecision]
    omitted_decisions: int
    requirements: RequirementsContext | None = None


def memory_record(
    entry: DecisionMemoryEntry, version: int, index: int, references: dict[str, str]
) -> MemoryDecision:
    label: str = f"md{index}"
    references[label] = f"/decisions/{entry.decision.id}?version={version}"
    original: str | None = None
    if entry.origin is not None:
        original = f"mm{index}"
        references[original] = f"/chats/{entry.origin.chat_id}#message-{entry.origin.message_id}"
    sources: list[MemoryEvidence] = []
    for offset, source in enumerate(entry.sources):
        source_label: str = f"mf{index}_{offset}"
        if source.fragment_id is not None:
            references[source_label] = (
                f"/documents?version={source.version_id}&fragment={source.fragment_id}"
                f"&decision={entry.decision.id}&decisionVersion={version}"
            )
        else:
            references[source_label] = references[label]
        sources.append(
            MemoryEvidence(
                ref=source_label,
                quote=source.quote or "",
                status=source.evidence_status.value,
                location=source.section or source.path,
            )
        )
    return MemoryDecision(
        ref=label,
        revision=entry.decision.revision,
        title=entry.display_title,
        proposal=entry.decision.proposal,
        alternative=entry.decision.alternative,
        basis=entry.decision.provenance.basis,
        status=entry.decision.status,
        freshness=entry.decision.freshness,
        applicable=entry.applicable,
        requirements=tuple(value.original_text for value in entry.requirements),
        rules=tuple(value.text for value in entry.rules),
        sources=tuple(sources),
        original_message_ref=original,
        missing_links=entry.missing_links,
    )


def decision_context(
    snapshot: DecisionMemoryView, focus: UUID | None, references: dict[str, str]
) -> MemoryContext:
    entries: list[DecisionMemoryEntry] = sorted(
        (entry for entry in snapshot.decisions if entry.applicable or entry.decision.id == focus),
        key=lambda entry: (entry.decision.id != focus, str(entry.decision.id)),
    )
    context: MemoryContext = MemoryContext(
        version=snapshot.version,
        model_digest=snapshot.model_digest,
        decisions=[],
        omitted_decisions=0,
    )
    for index, entry in enumerate(entries):
        candidate_references: dict[str, str] = {}
        record: MemoryDecision = memory_record(entry, snapshot.version, index, candidate_references)
        if len(context.model_dump_json()) + len(record.model_dump_json()) > MEMORY_CHARACTERS:
            context.omitted_decisions += 1
            continue
        context.decisions.append(record)
        references.update(candidate_references)
    return context


def _included_codes(prepared: PreparedDiscussion | None, context: MemoryContext) -> dict[str, str]:
    codes: dict[str, str] = dict(prepared.requirement_codes) if prepared else {}
    if context.requirements is None:
        return codes
    candidate: Candidate
    for candidate in context.requirements.items:
        code: str | None = requirement_code(candidate.text)
        if code:
            codes[candidate.ref] = code
    return codes


def prepare_memory(
    snapshot: DecisionMemoryView | None,
    focus: UUID | None,
    prepared: PreparedDiscussion | None,
    requirements: TaskRequirements | None = None,
) -> PreparedDiscussion | None:
    references: dict[str, str] = dict(prepared.references) if prepared else {}
    context: MemoryContext = (
        decision_context(snapshot, focus, references)
        if snapshot
        else MemoryContext(version=None, model_digest=None, decisions=[], omitted_decisions=0)
    )
    if requirements and prepared is None:
        context.requirements = requirements.context.model_copy(deep=True)
        references.update(requirements.references)
        while context.requirements.items and len(context.model_dump_json()) > MEMORY_CHARACTERS:
            references.pop(context.requirements.items.pop().ref)
            context.requirements.omitted += 1
    if not context.decisions and not context.omitted_decisions and context.requirements is None:
        return prepared
    prefix: list[MessageView] = prepared.messages if prepared else []
    return PreparedDiscussion(
        [
            MessageView(
                id=uuid4(),
                role=MessageRole.SYSTEM,
                content=MEMORY_INSTRUCTIONS,
                position=0,
                incomplete=False,
            ),
            *prefix,
            MessageView(
                id=uuid4(),
                role=MessageRole.USER,
                content=context.model_dump_json(),
                position=0,
                incomplete=False,
            ),
        ],
        MappingProxyType(references),
        optional_memory=True,
        requirement_codes=MappingProxyType(_included_codes(prepared, context)),
    )


def prune_requirements(
    context: MemoryContext,
    references: dict[str, str],
    messages: list[MessageView],
    question: MessageView,
    budget: int,
    tokens: TokenCounter,
) -> None:
    if context.requirements is None:
        return
    while context.requirements.items and tokens.count([*messages, question]) > budget:
        references.pop(context.requirements.items.pop().ref)
        context.requirements.omitted += 1
        messages[-1] = messages[-1].model_copy(update={"content": context.model_dump_json()})
    if not context.requirements.items and tokens.count([*messages, question]) > budget:
        context.requirements = None
        messages[-1] = messages[-1].model_copy(update={"content": context.model_dump_json()})


def fit_memory(
    prepared: PreparedDiscussion, history: list[MessageView], budget: int, tokens: TokenCounter
) -> PreparedDiscussion:
    if not prepared.optional_memory:
        return prepared
    context: MemoryContext = MemoryContext.model_validate_json(prepared.messages[-1].content)
    question: MessageView = history[pending_question_index(history)]
    messages: list[MessageView] = list(prepared.messages)
    references: dict[str, str] = dict(prepared.references)
    prune_requirements(context, references, messages, question, budget, tokens)
    while tokens.count([*messages, question]) > budget and context.decisions:
        removed: MemoryDecision = context.decisions.pop()
        context.omitted_decisions += 1
        for label in (
            removed.ref,
            removed.original_message_ref,
            *(item.ref for item in removed.sources),
        ):
            if label is not None:
                references.pop(label, None)
        messages[-1] = messages[-1].model_copy(update={"content": context.model_dump_json()})
    if tokens.count([*messages, question]) > budget:
        # Optional task memory must not prevent an otherwise valid conversation.
        messages = messages[1:-1]
    active: dict[str, str] = {
        alias: code for alias, code in prepared.requirement_codes.items() if alias in references
    }
    return PreparedDiscussion(
        messages, MappingProxyType(references), requirement_codes=MappingProxyType(active)
    )

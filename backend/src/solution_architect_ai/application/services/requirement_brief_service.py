from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Conflict, Missing
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.internal.policies.requirement_briefs import (
    changed_conditions,
    changed_proposal_words,
    concise_wording,
    protected_terms,
    source_wording,
)
from solution_architect_ai.application.internal.prompts.requirement_brief_prompt import (
    BRIEF_INSTRUCTIONS,
)
from solution_architect_ai.application.internal.workflows.review_generation import ReviewGeneration
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.requirement_briefs import (
    BriefBasis,
    BriefMismatch,
    ChooseBrief,
    ProposedBrief,
    RequirementBrief,
)
from solution_architect_ai.application.models.outbound.requirement_briefs import BriefSelection
from solution_architect_ai.application.protocols.outbound.brief_protocols import (
    RequirementBriefStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


class _BriefInput(DTO):
    source: str
    keep: list[str]


def _eligible(item: RequirementView) -> bool:
    return (
        item.category not in (RequirementCategory.GAP, RequirementCategory.CONTRADICTION)
        and item.original_text == item.normalized_text
        and 0 < len(item.original_text) <= 8000
        and bool(item.sources)
        and all(
            source.version_id and source.sha256 and source.status == EvidenceStatus.VERIFIED
            for source in item.sources
        )
        and item.original_text == "\n".join(source.quote for source in item.sources)
    )


def _project(item: RequirementView, saved: BriefSelection | None) -> RequirementBrief:
    fingerprint: str = sha256(item.model_dump_json().encode()).hexdigest()
    valid: bool = saved is not None and saved.fingerprint == fingerprint
    return RequirementBrief(
        requirement_id=item.id,
        fingerprint=fingerprint,
        revision=saved.revision if saved and valid else 0,
        selected_text=saved.text if saved and valid else None,
        suggestion=concise_wording(source_wording(item.original_text)),
    )


def _mismatch(source: str, text: str, *, generated: bool = False) -> BriefMismatch | None:
    if len(text) >= len(source):
        return BriefMismatch(reason="not_shorter", terms=[])
    changed: list[str] = changed_conditions(source, text)
    if generated and not changed:
        changed = changed_proposal_words(source, text)
    if changed:
        return BriefMismatch(reason="conditions_changed", terms=changed)
    return None


async def _current(
    store: RequirementBriefStore, run_id: UUID, item_id: UUID, *, lock: bool
) -> tuple[str, RequirementBrief]:
    items: list[RequirementView] = await store.requirements(run_id, lock=lock)
    item: RequirementView | None = next((row for row in items if row.id == item_id), None)
    if not item or not _eligible(item):
        raise Missing("verified_requirement")
    choice: BriefSelection | None = (await store.choices(run_id)).get(item_id)
    return source_wording(item.original_text), _project(item, choice)


class RequirementBriefService:
    def __init__(
        self,
        stores: StoreContext[RequirementBriefStore],
        actor: ActorContext,
        generation: ReviewGeneration,
    ) -> None:
        self._stores: StoreContext[RequirementBriefStore] = stores
        self._actor: ActorContext = actor
        self._generation: ReviewGeneration = generation

    async def list_briefs(self, run_id: UUID) -> list[RequirementBrief]:
        store: RequirementBriefStore
        async with self._stores.open() as store:
            items: list[RequirementView] = await store.requirements(run_id, lock=False)
            saved: dict[UUID, BriefSelection] = await store.choices(run_id)
        return [_project(item, saved.get(item.id)) for item in items if _eligible(item)]

    async def suggest(
        self, run_id: UUID, item_id: UUID, basis: BriefBasis
    ) -> ProposedBrief | BriefMismatch:
        ensure_can_write(self._actor)
        store: RequirementBriefStore
        source: str
        current: RequirementBrief
        async with self._stores.open() as store:
            source, current = await _current(store, run_id, item_id, lock=False)
        if current.fingerprint != basis.fingerprint or current.revision != basis.revision:
            raise Conflict("stale_brief")
        request: _BriefInput = _BriefInput(source=source, keep=protected_terms(source))
        proposal: ProposedBrief = await self._generation.generate(
            BRIEF_INSTRUCTIONS, request.model_dump_json(), ProposedBrief
        )
        return _mismatch(source, proposal.text, generated=True) or proposal

    async def choose(
        self, run_id: UUID, item_id: UUID, command: ChooseBrief
    ) -> RequirementBrief | BriefMismatch:
        ensure_can_write(self._actor)
        store: RequirementBriefStore
        source: str
        current: RequirementBrief
        async with self._stores.open() as store:
            source, current = await _current(store, run_id, item_id, lock=True)
            if current.fingerprint != command.fingerprint:
                raise Conflict("stale_brief")
            if current.revision and current.selected_text == command.text:
                return current
            if current.revision != command.revision:
                raise Conflict("stale_brief")
            if command.text is not None:
                mismatch: BriefMismatch | None = _mismatch(source, command.text)
                if mismatch:
                    return mismatch
            revision: int = current.revision + 1
            await store.save(
                run_id,
                BriefSelection(item_id, current.fingerprint, revision, command.text),
            )
            return RequirementBrief(
                requirement_id=item_id,
                revision=revision,
                fingerprint=current.fingerprint,
                suggestion=current.suggestion,
                selected_text=command.text,
            )

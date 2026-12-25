from collections.abc import Callable
from dataclasses import replace
from uuid import UUID

from pydantic import BaseModel

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.clarifications.citation_context import (
    cited_fragment_span,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
    clarification_payload_json,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_sources import (
    neighboring_fragments,
    source_pins_match,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    uses_question_selection,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.source_fingerprints import (
    fragment_fingerprints,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ContextSource,
)
from solution_architect_ai.application.internal.prompts.correction import (
    reserved_corrections,
)
from solution_architect_ai.application.internal.prompts.revisions import (
    QuestionFormat,
    questions_contract,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.domain.messages import MessageRole


class ClarificationContextPlanner:
    def __init__(
        self,
        structured_output_generator: StructuredOutputGenerator,
        correction_retries: int,
        *,
        request_builder: Callable[[ClarificationContext], StructuredRequest] | None = None,
        response_schema: type[BaseModel] = ClarificationSet,
    ) -> None:
        self.structured_output_generator: StructuredOutputGenerator = structured_output_generator
        self.correction_retries: int = correction_retries
        self.request_builder: Callable[[ClarificationContext], StructuredRequest] | None = (
            request_builder
        )
        self.response_schema: type[BaseModel] = response_schema
        self.clarification_context_builder: ClarificationContextBuilder = (
            ClarificationContextBuilder()
        )

    async def fits(self, context: ClarificationContext) -> bool:
        request: StructuredRequest = (
            self.request_builder(context)
            if self.request_builder is not None
            else context.part.request(context.profile)
        )
        corrections: tuple[StructuredMessage, ...] = reserved_corrections(
            request, self.correction_retries
        )
        try:
            await self.structured_output_generator.check_context(
                replace(request, messages=(*request.messages, *corrections)),
                self.response_schema,
            )
            return True
        except StructuredGenerationFailure as error:
            if error.reason != StructuredErrorCode.CONTEXT_TOO_LARGE:
                raise
            return False

    def build(
        self,
        original: ClarificationContext,
        fragments: tuple[ContextFragment, ...],
        requirements: list[RequirementView],
        history: list[ClarificationQuestion],
        *,
        primary_ids: frozenset[str] | None = None,
    ) -> ClarificationContext:
        positions: dict[UUID, int] = {
            fragment.fragment_id: index
            for index, fragment in enumerate(original.all_fragments or original.part.fragments)
        }
        fragments = tuple(
            sorted(
                fragments,
                key=lambda fragment: (
                    positions.get(fragment.fragment_id, len(positions)),
                    fragment.offset,
                ),
            )
        )
        history_ids: set[UUID] = {question.id for question in history}
        context: ClarificationContext = self.clarification_context_builder.build_fragments(
            fragments,
            requirements,
            history,
            [decision for decision in original.decisions if decision.question_id in history_ids],
            original.profile,
            pipeline_versions=original.pipeline_versions,
        )
        history_ids = {question.id for question in context.payload.history}
        source: ContextSource
        for source in context.payload.fragments:
            source.context_only = (
                primary_ids is not None
                and context.source_aliases[source.fragment_id] not in primary_ids
            )
        complete_fingerprints: dict[str, str] = fragment_fingerprints(
            original.all_fragments or original.part.fragments
        )
        selected_fingerprints: dict[str, str] = fragment_fingerprints(fragments)
        context.payload.coverage.omitted_fragment_count = sum(
            1
            for identifier, fingerprint in complete_fingerprints.items()
            if selected_fingerprints.get(identifier) != fingerprint
        )
        context.payload.coverage.omitted_history_records = sum(
            question.id not in history_ids for question in original.history
        )
        return replace(
            context,
            part=replace(
                context.part,
                primary_fragment_ids=primary_ids,
                messages=(
                    context.part.messages[0],
                    StructuredMessage(
                        MessageRole.USER,
                        clarification_payload_json(context.payload, context.pipeline_versions),
                    ),
                ),
            ),
            history=original.history,
            requirements=original.requirements,
            all_fragments=original.all_fragments or original.part.fragments,
        )

    def mandatory_fragments(
        self,
        original: ClarificationContext,
        primary: tuple[ContextFragment, ...],
        requirements: list[RequirementView],
    ) -> tuple[ContextFragment, ...]:
        selected: dict[UUID, ContextFragment] = {item.fragment_id: item for item in primary}
        sources: list[SourceRef] = [
            source for requirement in requirements for source in requirement.sources
        ]
        use_ranges: bool = uses_question_selection(original)
        fragment: ContextFragment
        for fragment in original.all_fragments or original.part.fragments:
            if any(source_pins_match(source, fragment) for source in sources):
                if use_ranges:
                    selected.setdefault(
                        fragment.fragment_id, cited_fragment_span(fragment, sources)
                    )
                else:
                    selected[fragment.fragment_id] = fragment
        return tuple(selected.values())

    @staticmethod
    def requirement_anchor(original: ClarificationContext, requirement: RequirementView) -> str:
        complete: tuple[ContextFragment, ...] = original.all_fragments or original.part.fragments
        return next(
            (
                str(fragment.fragment_id)
                for source in requirement.sources
                for fragment in complete
                if source_pins_match(source, fragment)
            ),
            str(complete[0].fragment_id),
        )

    async def with_neighbors(
        self,
        original: ClarificationContext,
        context: ClarificationContext,
        requirements: list[RequirementView],
        history: list[ClarificationQuestion],
    ) -> ClarificationContext:
        neighbors: tuple[ContextFragment, ...] = neighboring_fragments(
            original.all_fragments or original.part.fragments, context.part.fragments
        )
        omitted: int = 0
        neighbor: ContextFragment
        for neighbor in neighbors:
            candidate: ClarificationContext = self.build(
                original,
                (*context.part.fragments, neighbor),
                requirements,
                history,
                primary_ids=context.part.primary_fragment_ids,
            )
            # Reserve the final omission counter before measuring the candidate.
            candidate.payload.coverage.omitted_neighbor_fragments = len(neighbors)
            candidate = self.render(candidate)
            if await self.fits(candidate):
                context = candidate
            else:
                omitted += 1
        context.payload.coverage.omitted_neighbor_fragments = omitted
        return self.render(context)

    @staticmethod
    def render(context: ClarificationContext) -> ClarificationContext:
        return replace(
            context,
            part=replace(
                context.part,
                messages=(
                    context.part.messages[0],
                    StructuredMessage(
                        MessageRole.USER,
                        clarification_payload_json(context.payload, context.pipeline_versions),
                    ),
                ),
            ),
        )

    async def source_windows(
        self,
        original: ClarificationContext,
        fragments: tuple[ContextFragment, ...],
        requirements: list[RequirementView],
        history: list[ClarificationQuestion] | None = None,
    ) -> list[ClarificationContext]:
        mandatory: tuple[ContextFragment, ...] = self.mandatory_fragments(
            original, fragments, requirements
        )
        context: ClarificationContext = self.build(
            original,
            mandatory,
            requirements,
            history or [],
            primary_ids=frozenset(str(item.fragment_id) for item in fragments),
        )
        neighbors: tuple[ContextFragment, ...] = neighboring_fragments(
            original.all_fragments or original.part.fragments, mandatory
        )
        enriched: ClarificationContext = self.build(
            original,
            (*mandatory, *neighbors),
            requirements,
            history or [],
            primary_ids=context.part.primary_fragment_ids,
        )
        if await self.fits(enriched):
            return [enriched]
        if len(fragments) > 1:
            return await self.partition_sources(original, fragments, requirements, history)
        if len(requirements) > 1:
            middle: int = len(requirements) // 2
            return [
                *await self.source_windows(original, fragments, requirements[:middle], history),
                *await self.source_windows(original, fragments, requirements[middle:], history),
            ]
        if await self.fits(context):
            return [await self.with_neighbors(original, context, requirements, history or [])]
        if requirements:
            raise StructuredGenerationFailure(
                StructuredErrorCode.CONTEXT_TOO_LARGE,
                diagnostic="clarification_mandatory_evidence_exceeds_context",
            )
        return await self.split_background(original, fragments[0], history)

    async def split_background(
        self,
        original: ClarificationContext,
        fragment: ContextFragment,
        history: list[ClarificationQuestion] | None,
    ) -> list[ClarificationContext]:
        if len(fragment.text) < 256:
            raise StructuredGenerationFailure(
                StructuredErrorCode.CONTEXT_TOO_LARGE,
                diagnostic="clarification_history_or_source_exceeds_context",
            )
        middle: int = len(fragment.text) // 2
        return [
            *await self.source_windows(
                original, (replace(fragment, text=fragment.text[:middle]),), [], history
            ),
            *await self.source_windows(
                original,
                (replace(fragment, text=fragment.text[middle:], offset=fragment.offset + middle),),
                [],
                history,
            ),
        ]

    async def partition_sources(
        self,
        original: ClarificationContext,
        fragments: tuple[ContextFragment, ...],
        requirements: list[RequirementView],
        history: list[ClarificationQuestion] | None,
    ) -> list[ClarificationContext]:
        middle: int = len(fragments) // 2
        result: list[ClarificationContext] = []
        segment: tuple[ContextFragment, ...]
        for segment in (fragments[:middle], fragments[middle:]):
            identifiers: set[str] = {str(fragment.fragment_id) for fragment in segment}
            relevant: list[RequirementView] = [
                item
                for item in requirements
                if self.requirement_anchor(original, item) in identifiers
            ]
            result.extend(await self.source_windows(original, segment, relevant, history))
        return result

    async def history_windows(
        self,
        original: ClarificationContext,
        window: ClarificationContext,
        history: list[ClarificationQuestion],
    ) -> list[ClarificationContext]:
        allowed: frozenset[str] = window.requirement_ids
        requirements: list[RequirementView] = [
            item for item in original.requirements if str(item.id) in allowed
        ]
        context: ClarificationContext = self.build(
            original,
            window.part.fragments,
            requirements,
            history,
            primary_ids=window.part.primary_fragment_ids,
        )
        context.payload.coverage.omitted_neighbor_fragments = (
            window.payload.coverage.omitted_neighbor_fragments
        )
        context = self.render(context)
        if await self.fits(context):
            return [context]
        if len(history) <= 1:
            primary: tuple[ContextFragment, ...] = tuple(
                item
                for item in window.part.fragments
                if window.part.owns_source(str(item.fragment_id))
            )
            return await self.source_windows(original, primary, requirements, history)
        middle: int = len(history) // 2
        return [
            *await self.history_windows(original, window, history[:middle]),
            *await self.history_windows(original, window, history[middle:]),
        ]

    async def plan(
        self, original: ClarificationContext, *, include_requirements: bool = True
    ) -> list[ClarificationContext]:
        if questions_contract(
            original.pipeline_versions
        ).inputs == QuestionFormat.VERBATIM and await self.fits(original):
            return [original]
        windows: list[ClarificationContext] = await self.source_windows(
            original,
            original.part.fragments,
            list(original.requirements) if include_requirements else [],
        )
        result: list[ClarificationContext] = []
        window: ClarificationContext
        for window in windows:
            history: list[ClarificationQuestion] = [
                question
                for question in original.history
                if not include_requirements
                or window.requirement_ids
                or any(
                    source.quote in fragment.text
                    for source in question.sources
                    for fragment in window.part.fragments
                )
            ]
            result.extend(await self.history_windows(original, window, history))
        return await self.assign_ownership(result)

    async def assign_ownership(
        self, result: list[ClarificationContext]
    ) -> list[ClarificationContext]:
        seen: set[ContextFragment] = set()
        owned: list[ClarificationContext] = []
        window: ClarificationContext
        source: ContextSource
        for window in result:
            primary_ids: frozenset[str] = frozenset(
                str(item.fragment_id)
                for item in window.part.fragments
                if window.part.owns_source(str(item.fragment_id)) and item not in seen
            )
            seen.update(
                item
                for item in window.part.fragments
                if window.part.owns_source(str(item.fragment_id))
            )
            for source in window.payload.fragments:
                source.context_only = window.source_aliases[source.fragment_id] not in primary_ids
            selected: ClarificationContext = self.render(
                replace(window, part=replace(window.part, primary_fragment_ids=primary_ids))
            )
            if not await self.fits(selected):
                raise StructuredGenerationFailure(
                    StructuredErrorCode.CONTEXT_TOO_LARGE,
                    diagnostic="clarification_primary_ownership_exceeds_context",
                )
            owned.append(selected)
        return owned

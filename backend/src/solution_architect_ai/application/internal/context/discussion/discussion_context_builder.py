from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import GenerationFailure, Missing
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.internal.context.discussion.decision_memory_context import (
    prepare_memory,
)
from solution_architect_ai.application.internal.context.discussion.discussion_binding import (
    get_discussion_binding,
    get_discussion_clarifications,
)
from solution_architect_ai.application.internal.context.discussion.discussion_model_input import (
    DiscussionInputBuilder,
)
from solution_architect_ai.application.internal.context.discussion.discussion_sources import (
    DiscussionSourceContextBuilder,
)
from solution_architect_ai.application.internal.models.discussion_context_models import (
    DiscussionAnalysisContext,
    DiscussionContextManifest,
    DiscussionModelContext,
)
from solution_architect_ai.application.internal.prompts.discussion_prompt import (
    OMISSION_REASON,
    discussion_messages,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.decision_memory_models import (
    DecisionMemoryView,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.application.models.outbound.discussion_models import DiscussionBinding
from solution_architect_ai.application.services.discussion_service import DiscussionService
from solution_architect_ai.domain.runs import RunErrorCode


def analysis_context(state: ClarificationView | None) -> DiscussionAnalysisContext | None:
    if state is None:
        return None
    return DiscussionAnalysisContext(
        run_id=state.run_id,
        history_id=state.history_id,
        cycle=state.cycle,
        initialized=state.initialized,
        resume_pending=state.resume_pending,
        resume_version=state.resume_version,
        requirements=state.requirements,
        questions=state.questions,
        decisions=state.decisions,
        risks=state.risks,
    )


def unavailable_memory(error: Missing | ArchitectureFailure) -> bool:
    return (
        str(error) == "architecture_draft"
        if isinstance(error, Missing)
        else error.code == "draft_not_restorable"
    )


class DiscussionContextBuilder:
    def __init__(self, discussion_service: DiscussionService) -> None:
        self.discussion_service: DiscussionService = discussion_service
        self.source_context_builder: DiscussionSourceContextBuilder = (
            DiscussionSourceContextBuilder(discussion_service)
        )

    async def prepare(self, chat_id: UUID) -> PreparedDiscussion | None:
        messages: list[MessageView] = await self.messages(chat_id)
        prepared: PreparedDiscussion | None = None
        if messages:
            context: DiscussionModelContext = DiscussionModelContext.model_validate_json(
                messages[-1].content
            )
            prepared = DiscussionInputBuilder(context).prepare()
        return await self._with_memory(chat_id, prepared)

    async def _with_memory(
        self, chat_id: UUID, prepared: PreparedDiscussion | None
    ) -> PreparedDiscussion | None:
        binding: DiscussionBinding | None = await get_discussion_binding(
            self.discussion_service.discussion_store_context, chat_id
        )
        if self.discussion_service.decision_memory is None or (
            binding is not None and binding.view.kind in {"model_data", "question", "assumption"}
        ):
            return prepared
        memory: DecisionMemoryView | None = await self._read_memory(
            binding.view.draft_version if binding is not None else None,
            optional=binding is None or binding.view.kind != "decision",
        )
        if memory is None:
            return prepared
        return prepare_memory(
            memory, binding.view.decision_id if binding is not None else None, prepared
        )

    async def _read_memory(
        self, version: int | None, *, optional: bool
    ) -> DecisionMemoryView | None:
        if self.discussion_service.decision_memory is None:
            return None
        try:
            return await self.discussion_service.decision_memory.get(version)
        except (Missing, ArchitectureFailure) as error:
            if optional and unavailable_memory(error):
                return None
            raise

    async def messages(self, chat_id: UUID) -> list[MessageView]:
        binding: DiscussionBinding | None = await get_discussion_binding(
            self.discussion_service.discussion_store_context, chat_id
        )
        if binding is None:
            return []
        sources: list[SourceRef]
        omitted_fragments: int
        try:
            sources, omitted_fragments = await self.source_context_builder.sources(binding)
        except (DocumentFailure, Missing, ValueError) as error:
            raise GenerationFailure(RunErrorCode.DISCUSSION_SOURCE_UNAVAILABLE) from error
        try:
            state: ClarificationView | None = await get_discussion_clarifications(
                self.discussion_service.clarification_service, binding
            )
        except Missing as error:
            raise GenerationFailure(RunErrorCode.DISCUSSION_SUBJECT_UNAVAILABLE) from error
        context: DiscussionModelContext = DiscussionModelContext(
            subject=binding.view,
            candidate_sources=binding.candidate_sources,
            source_fragments=sources,
            context_manifest=DiscussionContextManifest(
                included_fragment_ids=[source.fragment_id for source in sources],
                omitted_fragment_count=omitted_fragments,
                omission_reason=OMISSION_REASON,
            ),
            analysis=analysis_context(state),
            model_data=await self.discussion_service.model_context(binding.view),
        )
        return discussion_messages(context)

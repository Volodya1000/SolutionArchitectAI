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
from solution_architect_ai.application.internal.context.discussion.task_requirements import (
    TaskRequirements,
    TaskRequirementsReader,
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
from solution_architect_ai.application.models.inbound.discussion_models import (
    DecisionSubject,
    DiscussionSubject,
    RequirementSubject,
    SourceSubject,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementAnchor,
    RefinementBasis,
    RequirementRefinement,
)
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.application.models.outbound.discussion_models import DiscussionBinding
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionStore,
)
from solution_architect_ai.application.protocols.outbound.requirement_refinement_protocols import (
    RequirementRefinementStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.decision_memory_service import DecisionMemoryService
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
    def __init__(
        self,
        discussion_service: DiscussionService,
        discussion_store_context: StoreContext[DiscussionStore],
        clarification_service: ClarificationService,
        decision_memory: DecisionMemoryService | None,
        refinements: StoreContext[RequirementRefinementStore] | None = None,
        task_requirements: TaskRequirementsReader | None = None,
    ) -> None:
        self.task_requirements: TaskRequirementsReader | None = task_requirements
        self.discussion_store_context: StoreContext[DiscussionStore] = discussion_store_context
        self.clarification_service: ClarificationService = clarification_service
        self.decision_memory: DecisionMemoryService | None = decision_memory
        self.refinements: StoreContext[RequirementRefinementStore] | None = refinements
        self.discussion_service: DiscussionService = discussion_service
        self.source_context_builder: DiscussionSourceContextBuilder = (
            DiscussionSourceContextBuilder(discussion_service)
        )

    async def prepare(self, chat_id: UUID) -> PreparedDiscussion | None:
        context: DiscussionModelContext | None = await self.model_context(chat_id)
        prepared: PreparedDiscussion | None = None
        if context is not None:
            prepared = DiscussionInputBuilder(context).prepare()
        return await self._with_memory(chat_id, prepared)

    async def _with_memory(
        self, chat_id: UUID, prepared: PreparedDiscussion | None
    ) -> PreparedDiscussion | None:
        binding: DiscussionBinding | None = await get_discussion_binding(
            self.discussion_store_context, chat_id
        )
        if binding is not None and not uses_decision_memory(binding.view.subject):
            return prepared
        memory: DecisionMemoryView | None
        accepted_run: UUID | None
        memory, accepted_run = await self._read_memory(
            binding.view.draft_version if binding is not None else None,
            optional=binding is None or binding.view.kind != "decision",
        )
        requirements: TaskRequirements | None = None
        if (
            binding is None
            and self.task_requirements is not None
            and (memory is None or accepted_run is not None)
        ):
            requirements = await self.task_requirements.read(accepted_run=accepted_run)
        return prepare_memory(
            memory,
            binding.view.decision_id if binding is not None else None,
            prepared,
            requirements,
        )

    async def _read_memory(
        self, version: int | None, *, optional: bool
    ) -> tuple[DecisionMemoryView | None, UUID | None]:
        if self.decision_memory is None:
            return None, None
        try:
            return await self.decision_memory.snapshot_with_basis(version)
        except (Missing, ArchitectureFailure) as error:
            if optional and unavailable_memory(error):
                return None, None
            raise

    async def messages(self, chat_id: UUID) -> list[MessageView]:
        context: DiscussionModelContext | None = await self.model_context(chat_id)
        return discussion_messages(context) if context is not None else []

    async def model_context(self, chat_id: UUID) -> DiscussionModelContext | None:
        binding: DiscussionBinding | None = await get_discussion_binding(
            self.discussion_store_context, chat_id
        )
        if binding is None:
            return None
        sources: list[SourceRef]
        omitted_fragments: int
        try:
            sources, omitted_fragments = await self.source_context_builder.sources(binding)
        except (DocumentFailure, Missing, ValueError) as error:
            raise GenerationFailure(RunErrorCode.DISCUSSION_SOURCE_UNAVAILABLE) from error
        try:
            state: ClarificationView | None = await get_discussion_clarifications(
                self.clarification_service, binding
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
            approved_refinements=await self._approved_refinements(chat_id, binding),
            model_data=await self.discussion_service.model_context(binding.view),
        )
        return context

    async def _approved_refinements(
        self, chat_id: UUID, binding: DiscussionBinding
    ) -> list[RefinementAnchor]:
        if self.refinements is None or binding.view.kind != "requirement":
            return []
        store: RequirementRefinementStore
        async with self.refinements.open() as store:
            basis: RefinementBasis = await store.basis(chat_id)
            latest: RequirementRefinement | None = await store.latest(
                basis.analysis.run_id, basis.requirement_id
            )
        anchors: list[RefinementAnchor] = list(basis.related_refinements)
        if latest is not None:
            anchors.append(
                RefinementAnchor(
                    id=latest.id,
                    run_id=basis.analysis.run_id,
                    requirement_id=basis.requirement_id,
                    revision=latest.revision,
                    content=latest.content,
                    source_versions=latest.basis.sources,
                )
            )
        return anchors


def uses_decision_memory(subject: DiscussionSubject) -> bool:
    return isinstance(subject, (DecisionSubject, RequirementSubject, SourceSubject))

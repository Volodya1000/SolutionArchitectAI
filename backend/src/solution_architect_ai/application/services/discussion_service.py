from uuid import UUID, uuid4

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.data.data_discussion import (
    discussion_backlink,
)
from solution_architect_ai.application.internal.context.discussion.discussion_binding import (
    get_discussion_binding,
    get_discussion_clarifications,
)
from solution_architect_ai.application.internal.context.discussion.question_scope import (
    question_scope,
    question_sources,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.data_models import ModelDataDiscussion
from solution_architect_ai.application.models.inbound.decision_memory_models import (
    DecisionMemoryDetail,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.discussion_models import (
    AssumptionSubject,
    CreateDiscussion,
    DecisionSubject,
    DiscussionSubject,
    DiscussionView,
    ModelDataSubject,
    QuestionSubject,
    RequirementSubject,
    SourceSubject,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    LocatorView,
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.discussion_models import DiscussionBinding
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    ParsedDocumentReader,
)
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionStore,
    ModelDataReader,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.decision_memory_service import DecisionMemoryService
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus


class DiscussionService:
    def __init__(
        self,
        discussion_store_context: StoreContext[DiscussionStore],
        documents_service: ParsedDocumentReader,
        clarification_service: ClarificationService,
        decision_memory: DecisionMemoryService | None = None,
        model_data: ModelDataReader | None = None,
    ) -> None:
        self.discussion_store_context: StoreContext[DiscussionStore] = discussion_store_context
        self.documents_service: ParsedDocumentReader = documents_service
        self.clarification_service: ClarificationService = clarification_service
        self.decision_memory: DecisionMemoryService | None = decision_memory
        self.model_data: ModelDataReader | None = model_data

    async def create(self, command: CreateDiscussion) -> ChatView:
        store: DiscussionStore
        async with self.discussion_store_context.open() as store:
            replay: ChatView | None = await store.replay(command)
        if replay is not None:
            return replay
        binding: DiscussionBinding
        if isinstance(command.subject, (QuestionSubject, AssumptionSubject)):
            binding = await self._question_binding(command.subject)
        elif isinstance(command.subject, RequirementSubject):
            binding = await self._requirement_binding(command.subject)
        elif isinstance(command.subject, ModelDataSubject):
            binding = await self._model_binding(command.subject)
        elif isinstance(command.subject, DecisionSubject):
            binding = await self._decision_binding(command.subject)
        else:
            binding = await self._source_binding(command.subject)
        async with self.discussion_store_context.open() as store:
            return await store.create(command, binding)

    async def model_context(self, view: DiscussionView) -> ModelDataDiscussion | None:
        subject: DiscussionSubject = view.subject
        if not isinstance(subject, ModelDataSubject):
            return None
        if self.model_data is None:
            raise Missing("model_data_subject")
        return await self.model_data.discussion(subject)

    async def _model_binding(self, subject: ModelDataSubject) -> DiscussionBinding:
        if self.model_data is None:
            raise Missing("model_data_subject")
        context: ModelDataDiscussion = await self.model_data.discussion(subject)
        sources: list[SourceRef] = []
        pin: SourcePin
        for pin in context.sources:
            if pin.fragment_id is None:
                raise Missing("model_data_source")
            sources.append(await self._model_source(pin))
        return DiscussionBinding(
            view=DiscussionView(
                chat_id=uuid4(),
                kind="model_data",
                title=context.title,
                analysis_id=None,
                requirement_id=None,
                version_id=None,
                fragment_id=None,
                version_ids=tuple(
                    dict.fromkeys(
                        source.version_id for source in sources if source.version_id is not None
                    )
                ),
                history_id=None,
                backlink=discussion_backlink(subject, context),
                model_source=subject.source,
                model_subject_id=subject.subject_id,
                model_view_id=subject.view_id,
                model_design_scope=subject.design_scope,
                draft_version=subject.source.version
                if isinstance(subject.source, DraftDiagramSource)
                else None,
            ),
            sources=sources,
        )

    async def _model_source(self, pin: SourcePin) -> SourceRef:
        if pin.fragment_id is None or pin.locator is None:
            raise Missing("model_data_source")
        source: SourceRef = await self.source_reference(pin.version_id, pin.fragment_id)
        locator: LocatorView = LocatorView(
            kind=pin.locator.kind.value,
            start=pin.locator.start,
            end=pin.locator.end,
            section=pin.locator.section,
            path=pin.locator.path,
        )
        if (
            source.file_id != pin.document_id
            or source.sha256 != pin.sha256
            or source.locator != locator
            or (pin.quote is not None and pin.quote not in source.quote)
        ):
            raise Missing("model_data_source")
        return source

    async def _decision_binding(self, subject: DecisionSubject) -> DiscussionBinding:
        if self.decision_memory is None:
            raise Missing("decision")
        detail: DecisionMemoryDetail = await self.decision_memory.decision(
            subject.decision_id, subject.version
        )
        return DiscussionBinding(
            view=DiscussionView(
                chat_id=uuid4(),
                kind="decision",
                title=detail.entry.display_title,
                analysis_id=None,
                requirement_id=None,
                version_id=None,
                fragment_id=None,
                version_ids=(),
                history_id=None,
                backlink=f"/decisions/{subject.decision_id}?version={detail.version}",
                decision_id=subject.decision_id,
                draft_version=detail.version,
            ),
            sources=[],
        )

    async def source_reference(self, version_id: UUID, fragment_id: UUID) -> SourceRef:
        store: DiscussionStore
        async with self.discussion_store_context.open() as store:
            await store.check_version(version_id)
        document: ParsedDocument = await self.documents_service.get_parsed_document(version_id)
        fragment: DocumentFragment | None = next(
            (item for item in document.fragments if item.fragment_id == fragment_id), None
        )
        if fragment is None:
            raise Missing("source_fragment")
        return SourceRef(
            file_id=document.file_id,
            version_id=document.version_id,
            sha256=document.sha256,
            fragment_id=str(fragment.fragment_id),
            locator=LocatorView(
                kind=fragment.locator.kind.value,
                start=fragment.locator.start,
                end=fragment.locator.end,
                section=fragment.locator.section,
                path=fragment.locator.path,
            ),
            quote=fragment.text,
            status=EvidenceStatus.VERIFIED,
            reason=None,
        )

    async def _question_binding(
        self, subject: QuestionSubject | AssumptionSubject
    ) -> DiscussionBinding:
        state: ClarificationView = question_scope(
            subject, await self.clarification_service.get(subject.run_id)
        )
        store: DiscussionStore
        async with self.discussion_store_context.open() as store:
            analysis: ExtractionView = await store.analysis(subject.run_id)
        candidates: list[SourceRef] = question_sources(state)
        sources: list[SourceRef] = []
        source: SourceRef
        for source in candidates:
            exact: SourceRef = await self._question_source(analysis, source)
            if exact not in sources:
                sources.append(exact)
        return DiscussionBinding(
            view=DiscussionView(
                chat_id=uuid4(),
                kind=subject.kind,
                question=subject if isinstance(subject, QuestionSubject) else None,
                assumption=subject if isinstance(subject, AssumptionSubject) else None,
                title=state.questions[0].text,
                analysis_id=subject.run_id,
                requirement_id=None,
                version_id=None,
                fragment_id=None,
                version_ids=tuple(dict.fromkeys(s.version_id for s in sources if s.version_id)),
                history_id=state.history_id,
                backlink=f"/questions?run={subject.run_id}&question={state.questions[0].id}",
            ),
            sources=sources,
            candidate_sources=candidates,
            pinned=state,
        )

    async def _question_source(self, analysis: ExtractionView, source: SourceRef) -> SourceRef:
        if source.version_id is None or source.version_id not in analysis.version_ids:
            raise Missing("question_source")
        exact: SourceRef = await self.source_reference(source.version_id, UUID(source.fragment_id))
        if (source.file_id, source.sha256, source.locator) != (
            exact.file_id,
            exact.sha256,
            exact.locator,
        ):
            raise Missing("question_source")
        return exact

    async def _requirement_binding(self, subject: RequirementSubject) -> DiscussionBinding:
        store: DiscussionStore
        async with self.discussion_store_context.open() as store:
            analysis: ExtractionView = await store.analysis(subject.run_id)
        requirement: RequirementView | None = next(
            (item for item in analysis.requirements if item.id == subject.requirement_id), None
        )
        if requirement is None:
            raise Missing("requirement")
        # Resolve the version/fragment pair on the server; never accept caller-supplied locators.
        sources: list[SourceRef] = []
        source: SourceRef
        for source in requirement.sources:
            if source.version_id is None or source.version_id not in analysis.version_ids:
                raise Missing("requirement_source")
            sources.append(await self.source_reference(source.version_id, UUID(source.fragment_id)))
        if not sources:
            raise Missing("requirement_source")
        state: ClarificationView = await self.clarification_service.get(subject.run_id)
        return DiscussionBinding(
            view=DiscussionView(
                chat_id=uuid4(),
                kind="requirement",
                title=requirement.normalized_text,
                analysis_id=subject.run_id,
                requirement_id=subject.requirement_id,
                version_id=sources[0].version_id,
                fragment_id=UUID(sources[0].fragment_id),
                version_ids=tuple(
                    dict.fromkeys(
                        source.version_id for source in sources if source.version_id is not None
                    )
                ),
                history_id=state.history_id,
                backlink=f"/requirements?run={subject.run_id}&requirement={subject.requirement_id}",
            ),
            sources=sources,
            candidate_sources=requirement.sources,
        )

    async def _source_binding(self, subject: SourceSubject) -> DiscussionBinding:
        source: SourceRef = await self.source_reference(subject.version_id, subject.fragment_id)
        history_id: UUID | None = None
        if subject.analysis_id is not None:
            store: DiscussionStore
            async with self.discussion_store_context.open() as store:
                analysis: ExtractionView = await store.analysis(subject.analysis_id)
            if subject.version_id not in analysis.version_ids:
                raise Missing("analysis_source_version")
            state: ClarificationView = await self.clarification_service.get(subject.analysis_id)
            history_id = state.history_id
        analysis_query: str = (
            f"&run={subject.analysis_id}" if subject.analysis_id is not None else ""
        )
        return DiscussionBinding(
            view=DiscussionView(
                chat_id=uuid4(),
                kind="source",
                title=source.quote,
                analysis_id=subject.analysis_id,
                requirement_id=None,
                version_id=subject.version_id,
                fragment_id=subject.fragment_id,
                version_ids=(subject.version_id,),
                history_id=history_id,
                backlink=f"/documents?version={subject.version_id}&fragment={subject.fragment_id}"
                + analysis_query,
            ),
            sources=[source],
        )

    async def get(self, chat_id: UUID) -> DiscussionView | None:
        binding: DiscussionBinding | None = await get_discussion_binding(
            self.discussion_store_context, chat_id
        )
        if binding is not None:
            await self.model_context(binding.view)
        return None if binding is None else binding.view

    async def operation(self, operation_id: UUID) -> ChatView:
        store: DiscussionStore
        async with self.discussion_store_context.open() as store:
            return await store.operation(operation_id)

    async def get_clarifications(self, chat_id: UUID) -> ClarificationView | None:
        binding: DiscussionBinding | None = await get_discussion_binding(
            self.discussion_store_context, chat_id
        )
        return (
            None
            if binding is None
            else await get_discussion_clarifications(self.clarification_service, binding)
        )

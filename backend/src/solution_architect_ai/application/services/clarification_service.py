from uuid import UUID

from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationView,
    CommandResult,
    DecisionResult,
    ResolveAssumption,
    ResumeRun,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.mitigation_review import (
    MitigationCommand,
    MitigationEvent,
    MitigationReview,
)
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    DocumentContentReader,
)
from solution_architect_ai.application.protocols.outbound.clarification_protocols import (
    ClarificationStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)


class ClarificationService:
    def __init__(
        self,
        clarification_store_context: StoreContext[ClarificationStore],
        documents_service: DocumentContentReader,
    ) -> None:
        self.clarification_store_context: StoreContext[ClarificationStore] = (
            clarification_store_context
        )
        self.documents_service: DocumentContentReader = documents_service

    async def get(self, run_id: UUID) -> ClarificationView:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            return await store.get(run_id)

    async def answer(
        self, run_id: UUID, question_id: UUID, command: AnswerClarification
    ) -> DecisionResult:
        # Access and optimistic versions are checked again under the question-row lock.
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            cached: DecisionResult | None = await store.preflight_answer(
                run_id, question_id, command
            )
        if cached is not None:
            return cached
        await self.verify_versions(command.source_versions)
        async with self.clarification_store_context.open() as store:
            return await store.answer(run_id, question_id, command)

    async def resolve(self, decision_id: UUID, command: ResolveAssumption) -> DecisionResult:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            return await store.resolve(decision_id, command)

    async def resume(self, run_id: UUID, command: ResumeRun) -> CommandResult:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            cached: CommandResult | None = await store.preflight_resume(run_id, command)
        if cached is not None:
            return cached
        await self.verify_versions(command.source_versions)
        async with self.clarification_store_context.open() as store:
            return await store.resume(run_id, command)

    async def verify_versions(self, sources: list[SourceVersion]) -> None:
        source: SourceVersion
        for source in sources:
            if (
                await self.documents_service.get_version(source.version_id)
            ).sha256 != source.sha256:
                raise ClarificationConflict("source_versions_changed")
            await self.documents_service.read(source.version_id)

    async def operation(self, operation_id: UUID) -> DecisionResult | CommandResult:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            return await store.operation(operation_id)

    async def mitigation_review(self, risk_id: UUID) -> MitigationReview:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            return await store.mitigation_reviews(risk_id).get()

    async def review_mitigation(self, risk_id: UUID, command: MitigationCommand) -> MitigationEvent:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            return await store.mitigation_reviews(risk_id).execute(command)

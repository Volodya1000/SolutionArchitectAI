from uuid import UUID

from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.prompts.extraction_prompt import (
    CONTRACT_VERSION,
    PROMPT_VERSION,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    AnswerHistorySelection,
    ExtractionHistory,
    ExtractionMatches,
    ExtractionStart,
    ExtractionSummary,
    ExtractionView,
    StoredExtractionSummary,
    StoredModelProfile,
)
from solution_architect_ai.application.models.outbound.extraction_models import (
    StoredExtractionMatches,
)
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.runs import RunStatus


class RequirementsExtractionService:
    def __init__(
        self,
        extraction_store_context: StoreContext[ExtractionStore],
        documents_service: DocumentService,
        model_profile: StoredModelProfile,
        config_digest: str,
    ) -> None:
        self.extraction_store_context: StoreContext[ExtractionStore] = extraction_store_context
        self.documents_service: DocumentService = documents_service
        self.model_profile: StoredModelProfile = model_profile
        self.config_digest: str = config_digest

    async def start(self, command: ExtractionStart) -> ExtractionView:
        command = command.model_copy(
            update={"version_ids": sorted(set(command.version_ids), key=str)}
        )
        version_id: UUID
        for version_id in command.version_ids:
            await self.documents_service.get_version(version_id)
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            return self._describe(
                await store.start(command, self.model_profile, self.config_digest)
            )

    async def get(self, run_id: UUID) -> ExtractionView:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            return self._describe(await store.get(run_id))

    async def list_runs(self) -> list[ExtractionView]:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            return [self._describe(view) for view in await store.list_runs()]

    async def get_operation(self, operation_id: UUID) -> ExtractionView:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            return self._describe(await store.get_operation(operation_id))

    async def get_status(self, run_id: UUID) -> ExtractionSummary:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            return self._summarize(await store.get_status(run_id))

    async def get_matching(
        self,
        version_ids: list[UUID],
        analysis_scope: str,
        history: AnswerHistorySelection | None = None,
    ) -> ExtractionMatches:
        version_id: UUID
        for version_id in version_ids:
            await self.documents_service.get_version(version_id)
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            matches: StoredExtractionMatches = await store.get_matching(
                version_ids, analysis_scope, self.model_profile, history
            )
        return ExtractionMatches(
            active=self._summarize(matches.active) if matches.active is not None else None,
            current_completed=self._summarize(matches.current_completed)
            if matches.current_completed is not None
            else None,
            latest_completed=self._summarize(matches.latest_completed)
            if matches.latest_completed is not None
            else None,
        )

    async def list_history(self, *, limit: int, offset: int) -> ExtractionHistory:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            rows: list[StoredExtractionSummary] = await store.list_history(
                limit=limit, offset=offset
            )
        return ExtractionHistory(
            items=[self._summarize(row) for row in rows[:limit]], has_more=len(rows) > limit
        )

    def _summarize(self, view: StoredExtractionSummary) -> ExtractionSummary:
        return ExtractionSummary.model_validate(
            view.model_dump(exclude={"model_profile", "contract_version", "prompt_version"})
        ).model_copy(
            update={
                "configuration_current": self._configuration_current(view),
                "current_pipeline_versions": current_extraction_pipeline_versions(),
            }
        )

    def _configuration_current(self, view: StoredExtractionSummary) -> bool:
        return (
            view.model_profile == self.model_profile
            and view.prompt_version == PROMPT_VERSION
            and view.contract_version == CONTRACT_VERSION
            and view.pipeline_versions == current_extraction_pipeline_versions()
        )

    async def cancel(self, run_id: UUID) -> ExtractionView:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            return self._describe(await store.set_status(run_id, RunStatus.CANCELLING))

    def _describe(self, view: ExtractionView) -> ExtractionView:
        return view.model_copy(
            update={
                "configuration_current": self._configuration_current(view),
                "current_pipeline_versions": current_extraction_pipeline_versions(),
            }
        )

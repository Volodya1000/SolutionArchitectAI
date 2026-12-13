from dataclasses import replace
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.analysis.analysis_mapping import (
    snapshot_input_digest,
    source_catalogue,
    source_pin_id,
)
from solution_architect_ai.application.internal.architecture.analysis.analysis_readiness import (
    validate_analysis_selection,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.analysis_models import AnalysisSnapshotInput
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.persistence.clarifications.clarification_models import (
    QuestionRevisionRow,
)
from solution_architect_ai.persistence.clarifications.clarification_queries import (
    ClarificationQueries,
)
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.extractions.extraction_store import SqlAlchemyExtractionStore
from solution_architect_ai.persistence.stored_data import read_stored_json


async def require_current_versions(
    documents: SqlAlchemyDocumentStore, extraction: ExtractionView
) -> None:
    for version_id in extraction.version_ids:
        version: DocumentVersionView = await documents.get_version(version_id)
        revisions: list[DocumentVersionView] = await documents.list_versions(version.file_id)
        if not revisions or revisions[0].version_id != version_id:
            raise ArchitectureFailure(
                "analysis_version_conflict",
                "Загружена новая версия документа. Повторите анализ и примите новую основу.",
            )


async def read_analysis_input(
    session: AsyncSession,
    actor: ActorContext,
    workspace_id: UUID,
    command: ImportAnalysis,
    *,
    latest: bool = False,
) -> AnalysisSnapshotInput:
    queries: ClarificationQueries = ClarificationQueries(session, actor)
    await queries.extraction(command.run_id, lock=True)
    extraction: ExtractionView = await SqlAlchemyExtractionStore(
        session, task_id=actor.task_id
    ).get(command.run_id)
    clarification: ClarificationView = await queries.get(command.run_id)
    validate_analysis_selection(extraction, clarification, command)
    documents: SqlAlchemyDocumentStore = SqlAlchemyDocumentStore(session, task_id=actor.task_id)
    if latest:
        await require_current_versions(documents, extraction)
    history: tuple[ClarificationQuestion, ...] = await read_question_history(session, clarification)
    pins: tuple[SourcePin, ...] = await read_pins(documents, workspace_id, clarification, history)
    selected: AnalysisSnapshotInput = AnalysisSnapshotInput(
        extraction,
        clarification,
        source_catalogue(pins),
        "",
        history,
    )
    return replace(selected, input_digest=snapshot_input_digest(selected))


async def read_pins(
    documents: SqlAlchemyDocumentStore,
    workspace_id: UUID,
    clarification: ClarificationView,
    history: tuple[ClarificationQuestion, ...],
) -> tuple[SourcePin, ...]:
    pins: list[SourcePin] = []
    versions: dict[UUID, tuple[DocumentVersionView, StoredParse]] = {}
    sources: list[SourceRef] = [
        source for requirement in clarification.requirements for source in requirement.sources
    ]
    question: ClarificationQuestion
    for question in (*clarification.questions, *history):
        sources.extend((*question.sources, *question.previous_sources))
    source: SourceRef
    for source in sources:
        pin: SourcePin = await read_source_pin(documents, workspace_id, source, versions)
        pins.append(pin)
    return tuple(pins)


async def read_question_history(
    session: AsyncSession, clarification: ClarificationView
) -> tuple[ClarificationQuestion, ...]:
    current: set[tuple[UUID, int]] = {
        (question.id, question.revision) for question in clarification.questions
    }
    needed: set[tuple[UUID, int]] = {
        (answer.question_id, answer.question_revision) for answer in clarification.decisions
    } - current
    history: list[ClarificationQuestion] = []
    question_id: UUID
    revision: int
    for question_id, revision in sorted(needed, key=lambda pair: (str(pair[0]), pair[1])):
        row: QuestionRevisionRow | None = await session.get(
            QuestionRevisionRow, (question_id, revision)
        )
        if row is None:
            raise Missing("question_revision")
        history.append(
            read_stored_json(
                ClarificationQuestion,
                row.snapshot_json,
                failure=ArchitectureFailure(
                    "analysis_snapshot_corrupt", "Historical question is corrupt"
                ),
            )
        )
    return tuple(history)


async def read_source_pin(
    documents: SqlAlchemyDocumentStore,
    workspace_id: UUID,
    source: SourceRef,
    versions: dict[UUID, tuple[DocumentVersionView, StoredParse]],
) -> SourcePin:
    if (
        source.version_id is None
        or source.file_id is None
        or source.sha256 is None
        or source.locator is None
    ):
        raise ArchitectureFailure(
            "source_unresolved", "Analysis evidence needs an immutable source version and locator"
        )
    if source.version_id not in versions:
        metadata: DocumentVersionView = await documents.get_version_in_workspace(
            source.version_id, workspace_id
        )
        saved: StoredParse | None = await documents.get_parse_in_workspace(
            source.version_id, workspace_id
        )
        if saved is None:
            raise ArchitectureFailure(
                "source_unresolved", "Analysis source has no immutable saved parse"
            )
        versions[source.version_id] = (metadata, saved)
    version: DocumentVersionView
    parsed: StoredParse
    version, parsed = versions[source.version_id]
    try:
        fragment_id: UUID = UUID(source.fragment_id)
        locator: SourceLocator = SourceLocator(
            LocatorKind(source.locator.kind),
            source.locator.start,
            source.locator.end,
            source.locator.section,
            source.locator.path,
        )
    except ValueError:
        raise ArchitectureFailure(
            "source_unresolved", "Analysis evidence has an invalid fragment or locator"
        ) from None
    return SourcePin(
        source_pin_id(source),
        source.file_id,
        source.version_id,
        source.sha256,
        path=version.original_name,
        section=source.locator.section,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        fragment_id=fragment_id,
        locator=locator,
        quote=source.quote,
        parser_version=parsed.document.parser_version,
        parse_digest=parsed.digest,
        evidence_status=source.status,
        evidence_reason=source.reason,
    )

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
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
    CompletedCycle,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.analysis_models import AnalysisSnapshotInput
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.clarifications.clarification_models import (
    QuestionRevisionRow,
)
from solution_architect_ai.persistence.clarifications.clarification_queries import (
    ClarificationQueries,
)
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.extractions.extraction_store import SqlAlchemyExtractionStore
from solution_architect_ai.persistence.stored_data import read_stored_json


async def read_analysis_input(
    session: AsyncSession, actor: ActorContext, workspace_id: UUID, command: ImportAnalysis
) -> AnalysisSnapshotInput:
    queries: ClarificationQueries = ClarificationQueries(session, actor)
    await queries.extraction(command.run_id, lock=True)
    extraction: ExtractionView = await SqlAlchemyExtractionStore(
        session, task_id=actor.task_id
    ).get(command.run_id)
    clarification: ClarificationView = await queries.get(command.run_id)
    if (
        extraction.status != RunStatus.COMPLETED
        or not extraction.coverage.complete
        or not clarification.initialized
        or clarification.resume_pending
    ):
        raise ArchitectureFailure(
            "analysis_version_conflict", "Select a complete, unchanged analysis cycle"
        )
    if (
        clarification.cycle != command.expected_cycle
        or clarification.resume_version != command.expected_resume_version
        or not any(
            cycle.cycle == command.expected_cycle for cycle in clarification.completed_cycles
        )
        or any(question.blocks_completion for question in clarification.questions)
    ):
        raise ArchitectureFailure(
            "analysis_version_conflict", "Select a complete, unchanged analysis cycle"
        )
    validate_completion_records(clarification)
    documents: SqlAlchemyDocumentStore = SqlAlchemyDocumentStore(session, task_id=actor.task_id)
    pins: list[SourcePin] = []
    history: tuple[ClarificationQuestion, ...] = await read_question_history(session, clarification)
    sources: list[SourceRef] = [
        source for requirement in clarification.requirements for source in requirement.sources
    ]
    question: ClarificationQuestion
    for question in (*clarification.questions, *history):
        sources.extend((*question.sources, *question.previous_sources))
    source: SourceRef
    for source in sources:
        pin: SourcePin = await read_source_pin(documents, workspace_id, source)
        pins.append(pin)
    selected: AnalysisSnapshotInput = AnalysisSnapshotInput(
        extraction,
        clarification,
        source_catalogue(tuple(pins)),
        "",
        history,
    )
    return replace(selected, input_digest=snapshot_input_digest(selected))


def validate_completion_records(clarification: ClarificationView) -> None:
    completions: tuple[CompletedCycle, ...] = tuple(
        cycle for cycle in clarification.completed_cycles if cycle.cycle == clarification.cycle
    )
    if len(completions) != 1:
        raise ArchitectureFailure(
            "analysis_version_conflict", "Select one unchanged completed cycle"
        )
    completed: CompletedCycle = completions[0]
    if not completion_decisions_match(
        completed, clarification
    ) or not completion_requirements_match(completed, clarification):
        # Legacy completion records do not freeze decision/risk bodies. Refuse a
        # detectable later mutation instead of assigning it the old completed_at.
        raise ArchitectureFailure(
            "analysis_version_conflict",
            "Analysis records changed after the selected cycle completed",
        )


def completion_decisions_match(completed: CompletedCycle, clarification: ClarificationView) -> bool:
    decision_ids: set[UUID] = {decision.decision_id for decision in clarification.decisions}
    if (
        decision_ids != set(completed.decision_ids)
        or len(decision_ids) != len(completed.decision_ids)
        or len(decision_ids) != len(clarification.decisions)
    ):
        return False
    return all(
        decision.created_at <= completed.completed_at
        and (decision.resolved_at is None or decision.resolved_at <= completed.completed_at)
        for decision in clarification.decisions
    )


def completion_requirements_match(
    completed: CompletedCycle, clarification: ClarificationView
) -> bool:
    frozen: dict[UUID, RequirementView] = {
        requirement.id: requirement for requirement in completed.requirements
    }
    current: dict[UUID, RequirementView] = {
        requirement.id: requirement for requirement in clarification.requirements
    }
    return (
        frozen == current
        and len(frozen) == len(completed.requirements)
        and len(current) == len(clarification.requirements)
    )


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
    documents: SqlAlchemyDocumentStore, workspace_id: UUID, source: SourceRef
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
    version: DocumentVersionView = await documents.get_version_in_workspace(
        source.version_id, workspace_id
    )
    parsed: StoredParse | None = await documents.get_parse_in_workspace(
        source.version_id, workspace_id
    )
    if parsed is None:
        raise ArchitectureFailure(
            "source_unresolved", "Analysis source has no immutable saved parse"
        )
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

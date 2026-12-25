"""One current extraction for an unbound chat. Pinned topics use their own evidence."""

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.validation.requirement_mentions import (
    requirement_code,
)
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionHistory,
    ExtractionView,
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.requirements_extraction_service import (
    RequirementsExtractionService,
)
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.domain.runs import RunStatus

_AVAILABLE: Final = (RunStatus.COMPLETED, RunStatus.WAITING_INPUT)
_MAX_CHARACTERS: Final = 12000


class Candidate(DTO):
    ref: str
    category: RequirementCategory
    text: str
    documents: list[str]


class RequirementsContext(DTO):
    status: RunStatus
    items: list[Candidate]
    omitted: int


@dataclass(frozen=True)
class TaskRequirements:
    context: RequirementsContext
    references: dict[str, str]


def verified(source: SourceRef, current: dict[UUID, DocumentVersionView]) -> bool:
    version: DocumentVersionView | None = (
        current.get(source.version_id) if source.version_id else None
    )
    return (
        version is not None
        and source.file_id == version.file_id
        and source.sha256 == version.sha256
        and source.status == EvidenceStatus.VERIFIED
        and bool(source.quote.strip())
    )


def _verified_candidate(
    requirement: RequirementView, current: dict[UUID, DocumentVersionView]
) -> bool:
    if not requirement.sources or not all(verified(s, current) for s in requirement.sources):
        return False
    # Verification applies to the quoted source. A candidate's own prose
    # cannot turn a cross-reference or an invented number into a declaration.
    code: str | None = requirement_code(requirement.original_text)
    return code is None or code == requirement_code(requirement.sources[0].quote)


def task_requirements(
    task_id: UUID,
    run_id: UUID,
    status: RunStatus,
    versions: list[DocumentVersionView],
    requirements: list[RequirementView],
) -> TaskRequirements | None:
    current: dict[UUID, DocumentVersionView] = {
        doc.version_id: doc for doc in versions if doc.task_id == task_id
    }
    context: RequirementsContext = RequirementsContext(
        status=status, items=[], omitted=len(requirements)
    )
    references: dict[str, str] = {}
    remaining: int = _MAX_CHARACTERS
    requirement: RequirementView
    for requirement in requirements:
        if not _verified_candidate(requirement, current):
            continue
        label: str = f"r{len(context.items)}"
        item: Candidate = Candidate(
            ref=label,
            category=requirement.category,
            text=requirement.original_text,
            documents=sorted(
                {current[s.version_id].original_name for s in requirement.sources if s.version_id}
            ),
        )
        size: int = len(item.model_dump_json()) + 1
        if size > remaining:
            continue
        remaining -= size
        context.items.append(item)
        context.omitted -= 1
        references[label] = f"/requirements?run={run_id}&requirement={requirement.id}"
    return TaskRequirements(context, references) if context.items else None


@dataclass(frozen=True)
class TaskRequirementsReader:
    actor: ActorContext
    documents: DocumentService
    extractions: RequirementsExtractionService

    async def read(self, *, accepted_run: UUID | None) -> TaskRequirements | None:
        # A newer attempt or document invalidates the default, even when an older
        # successful extraction still exists. Never silently switch to that run.
        history: ExtractionHistory = await self.extractions.list_history(limit=1, offset=0)
        if not history.items or history.items[0].status not in _AVAILABLE:
            return None
        latest: UUID = history.items[0].id
        if accepted_run is not None and latest != accepted_run:
            return None
        run: ExtractionView = await self.extractions.get(latest)
        if run.status not in _AVAILABLE or not run.coverage.complete:
            return None
        versions: list[DocumentVersionView] = [
            doc.latest_version
            for doc in await self.documents.list_documents()
            if doc.latest_version is not None and doc.task_id == self.actor.task_id
        ]
        if any(version.uploaded_at > run.created_at for version in versions):
            return None
        included: list[DocumentVersionView] = [
            v for v in versions if v.version_id in run.version_ids
        ]
        if len(included) != len(run.version_ids):
            return None
        return task_requirements(self.actor.task_id, run.id, run.status, included, run.requirements)

"""Validate the exact approved discussion without changing historical evidence."""

from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    BrdAddendumView,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationView,
    DecisionResult,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.discussion_basis import DiscussionSelection
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementAnchor,
    RequirementRefinement,
)


def require_refinement(
    selection: DiscussionSelection,
    current: RequirementRefinement | None,
    task_id: UUID,
    chat_id: UUID,
) -> RequirementRefinement:
    if (
        current is None
        or (current.id, current.revision) != (selection.refinement_id, selection.revision)
        or (current.task_id, current.chat_id) != (task_id, chat_id)
        or (current.basis.analysis.run_id, current.basis.requirement_id)
        != (selection.run_id, selection.requirement_id)
    ):
        raise ArchitectureFailure(
            "proposal_refinement_changed", "Согласованное уточнение изменилось или недоступно"
        )
    return current


def require_anchor(
    anchor: RefinementAnchor, current: RequirementRefinement | None, task_id: UUID
) -> RequirementRefinement:
    if (
        current is None
        or current.task_id != task_id
        or (current.id, current.revision) != (anchor.id, anchor.revision)
        or (current.content, current.basis.sources) != (anchor.content, anchor.source_versions)
        or (current.basis.analysis.run_id, current.basis.requirement_id)
        != (anchor.run_id, anchor.requirement_id)
    ):
        raise ArchitectureFailure(
            "proposal_related_refinement_changed", "Изменилось связанное уточнение требования"
        )
    return current


def require_decision(expected: DecisionResult, current: DecisionResult | None) -> None:
    if current is not None and (
        expected.resolution,
        expected.resolution_reason,
        expected.resolved_by,
        expected.resolved_author,
        expected.resolved_at,
    ) != (
        current.resolution,
        current.resolution_reason,
        current.resolved_by,
        current.resolved_author,
        current.resolved_at,
    ):
        raise ArchitectureFailure(
            "proposal_verification_changed", "Изменился результат проверки допущения"
        )
    if expected != current:
        raise ArchitectureFailure("proposal_decision_changed", "Изменилась редакция решения")


def require_analysis(expected: ClarificationView, current: ClarificationView) -> None:
    # Resolution can also update the question, requirement wording, risk and resume version.
    # Report the cause before any of those consequences.
    by_id: dict[UUID, DecisionResult] = {item.decision_id: item for item in current.decisions}
    for decision in expected.decisions:
        require_decision(decision, by_id.get(decision.decision_id))
    if len(expected.decisions) != len(current.decisions):
        raise ArchitectureFailure("proposal_decision_changed", "Изменился состав решений")
    if expected.risks != current.risks:
        raise ArchitectureFailure("proposal_risk_changed", "Изменился связанный риск")
    if expected.requirements != current.requirements:
        raise ArchitectureFailure("proposal_requirement_changed", "Изменилось требование")
    if expected != current:
        raise ArchitectureFailure("proposal_analysis_changed", "Изменились анализ или вопросы")


def selected_decisions(
    selection: DiscussionSelection, analysis: ClarificationView
) -> tuple[DecisionResult, ...]:
    active: set[tuple[UUID, int]] = {(q.id, q.revision) for q in analysis.questions}
    available: dict[UUID, DecisionResult] = {
        decision.decision_id: decision
        for decision in analysis.decisions
        if decision.resolution != "rejected"
        and (decision.question_id, decision.question_revision) in active
    }
    selected: list[DecisionResult] = []
    for pin in selection.decisions:
        item: DecisionResult | None = available.get(pin.decision_id)
        if item is None or item.revision != pin.revision:
            raise ArchitectureFailure("proposal_decision_changed", "Выбранное решение недоступно")
        selected.append(item)
    return tuple(selected)


def addendum_changed() -> ArchitectureFailure:
    return ArchitectureFailure(
        "proposal_addendum_changed", "Выбранная версия дополнения изменилась или недоступна"
    )


def require_addendum(
    selection: DiscussionSelection, refinement: RequirementRefinement, saved: BrdAddendumView
) -> None:
    content: bytes = saved.text.encode()
    if (
        (saved.id, saved.sha256) != (selection.addendum_id, selection.addendum_sha256)
        or saved.task_id != refinement.task_id
        or (saved.sha256, saved.size) != (sha256(content).hexdigest(), len(content))
        or saved.storage_key != f"{saved.task_id}/{saved.id}"
    ):
        raise addendum_changed()
    if not any(item.refinement == refinement for item in saved.refinements) or not any(
        source.version_id == saved.source_version_id and source.sha256 == saved.source_sha256
        for source in refinement.basis.sources
    ):
        raise addendum_changed()


def require_addendum_decisions(saved: BrdAddendumView, available: list[AddendumBasis]) -> None:
    by_id: dict[UUID, AddendumBasis] = {item.decision.decision_id: item for item in available}
    for expected in saved.basis:
        current: AddendumBasis | None = by_id.get(expected.decision.decision_id)
        require_decision(expected.decision, current.decision if current else None)
        if expected != current:
            raise addendum_changed()


def _source_version(source: SourceRef) -> SourceVersion:
    if source.version_id is None or source.sha256 is None:
        raise ArchitectureFailure("proposal_source_changed", "Недоступна версия источника")
    return SourceVersion(version_id=source.version_id, sha256=source.sha256)


def require_sources(
    sources: list[SourceRef],
    versions: list[SourceVersion],
    latest: dict[UUID, tuple[UUID, str]],
    historical: list[SourceRef],
) -> tuple[SourceVersion, ...]:
    pins: set[SourceVersion] = set(versions)
    for source in sources:
        version: SourceVersion = _source_version(source)
        if latest.get(version.version_id) != (source.file_id, version.sha256):
            raise ArchitectureFailure("proposal_source_changed", "Изменилась версия источника")
        pins.add(version)
    for pin in versions:
        metadata: tuple[UUID, str] | None = latest.get(pin.version_id)
        if metadata is None or metadata[1] != pin.sha256:
            raise ArchitectureFailure("proposal_source_changed", "Изменился источник решения")

    # Prior question evidence remains verifiable against its own immutable file.
    # A historical quote is never a requirement that this version still be latest.
    pins.update(_source_version(source) for source in historical)
    return tuple(sorted(pins, key=lambda item: (item.version_id, item.sha256)))

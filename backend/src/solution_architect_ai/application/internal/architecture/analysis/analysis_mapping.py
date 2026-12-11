import re
from dataclasses import replace
from hashlib import sha256
from typing import Final
from uuid import UUID, uuid5

from pydantic import TypeAdapter

from solution_architect_ai.application.internal.architecture.sources.source_models import (
    SourceVerification,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.analysis_models import (
    AnalysisSnapshotInput,
    RequirementInput,
)
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisAssumption,
    AnalysisEvidence,
    AnalysisQuestion,
    AnalysisRisk,
    AnalysisSnapshot,
    AnalysisSourceVersion,
)
from solution_architect_ai.domain.architecture.checks import (
    CheckOrigin,
    CheckOutcome,
    CheckResult,
    Freshness,
)
from solution_architect_ai.domain.architecture.common import (
    EntityRevision,
    Quality,
    QualityStatus,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import ArchitectureModel, Source
from solution_architect_ai.domain.architecture.requirements import (
    Requirement,
    RequirementCoverage,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.requirements import EvidenceStatus

CODE: Final[re.Pattern[str]] = re.compile(r"^\s*\|\s*([RN]-\d{2})\s*\|")


def source_pin_id(source: SourceRef) -> UUID:
    if source.version_id is None or source.file_id is None or source.sha256 is None:
        raise ValueError("An immutable source origin is required")
    locator: SourceLocator | None = (
        SourceLocator(
            LocatorKind(source.locator.kind),
            source.locator.start,
            source.locator.end,
            source.locator.section,
            source.locator.path,
        )
        if source.locator is not None
        else None
    )
    return evidence_identity(
        source.file_id,
        source.version_id,
        source.sha256,
        UUID(source.fragment_id),
        locator,
        source.quote,
    )


def _prefer_source_annotation(previous: SourcePin | None, incoming: SourcePin) -> SourcePin:
    if previous is None:
        return incoming
    # Catalogue annotations are conservative and independent of requirement order.
    return min(
        (previous, incoming),
        key=lambda pin: (pin.evidence_status == EvidenceStatus.VERIFIED, pin.evidence_reason or ""),
    )


def source_catalogue(pins: tuple[SourcePin, ...]) -> tuple[SourcePin, ...]:
    catalogue: dict[UUID, SourcePin] = {}
    pin: SourcePin
    for pin in pins:
        catalogue[pin.id] = _prefer_source_annotation(catalogue.get(pin.id), pin)
    return tuple(sorted(catalogue.values(), key=lambda pin: str(pin.id)))


def requirement_input(
    requirement: RequirementView, selected: AnalysisSnapshotInput
) -> RequirementInput:
    by_id: dict[UUID, SourcePin] = {pin.id: pin for pin in selected.sources}
    codes: set[str] = {
        match.group(1)
        for source in requirement.sources
        if (match := CODE.match(source.quote)) is not None
    }
    return RequirementInput(
        requirement.id,
        next(iter(codes)) if len(codes) == 1 else None,
        requirement.category,
        requirement.original_text,
        requirement.normalized_text,
        requirement.status,
        tuple(
            replace(
                by_id[source_pin_id(source)],
                evidence_status=source.status,
                evidence_reason=source.reason,
            )
            for source in requirement.sources
        ),
        RequirementCoverage(
            selected.extraction.coverage.complete,
            selected.extraction.coverage.total_fragments,
            selected.extraction.coverage.processed_fragments,
            tuple(selected.extraction.coverage.warnings),
        ),
    )


def _analysis_evidence(source: SourceRef) -> AnalysisEvidence:
    return AnalysisEvidence(
        source.file_id,
        source.version_id,
        source.sha256,
        source.fragment_id,
        source.quote,
        source.status.value,
        source.reason,
        source.locator.kind if source.locator else None,
        source.locator.start if source.locator else None,
        source.locator.end if source.locator else None,
        source.locator.section if source.locator else None,
        source.locator.path if source.locator else "",
    )


def _analysis_question(question: ClarificationQuestion) -> AnalysisQuestion:
    return AnalysisQuestion(
        question.id,
        question.gap_key,
        question.revision,
        question.text,
        question.basis,
        question.dependent_decision,
        question.blocking,
        tuple(question.requirement_ids),
        tuple(_analysis_evidence(source) for source in question.sources),
        question.status,
        question.previous_basis,
        tuple(_analysis_evidence(source) for source in question.previous_sources),
        question.mandatory_conflict,
        question.mandatory_conflict_resolved,
        tuple(sorted(question.source_fingerprints.items())),
        tuple(sorted(question.requirement_fingerprints.items(), key=lambda item: str(item[0]))),
        tuple(
            sorted(question.requirement_basis_fingerprints.items(), key=lambda item: str(item[0]))
        ),
    )


def _analysis_answer(answer: DecisionResult) -> AnalysisAnswer:
    assumption: AnalysisAssumption | None = (
        AnalysisAssumption(
            answer.assumption.responsible,
            answer.assumption.verification_condition,
            answer.assumption.consequences,
            answer.assumption.mitigation,
        )
        if answer.assumption is not None
        else None
    )
    return AnalysisAnswer(
        answer.operation_id,
        answer.run_id,
        answer.question_id,
        answer.question_revision,
        answer.decision_id,
        answer.kind,
        answer.text,
        answer.basis,
        answer.author_id,
        answer.author,
        answer.created_at,
        tuple(answer.requirement_ids),
        tuple(
            AnalysisSourceVersion(source.version_id, source.sha256)
            for source in answer.source_versions
        ),
        assumption,
        answer.risk_id,
        answer.resolution,
        answer.resolution_reason,
        answer.revision,
        answer.resolved_by,
        answer.resolved_author,
        answer.resolved_at,
    )


def _freeze_analysis(
    selected: AnalysisSnapshotInput,
    requirements: tuple[Requirement, ...],
    source_check_ids: tuple[UUID, ...],
) -> AnalysisSnapshot:
    return AnalysisSnapshot(
        selected.extraction.id,
        selected.clarification.cycle,
        selected.clarification.resume_version,
        selected.input_digest,
        tuple(EntityRevision(item.id, item.revision) for item in requirements),
        tuple(_analysis_question(question) for question in selected.clarification.questions),
        tuple(_analysis_answer(answer) for answer in selected.clarification.decisions),
        tuple(
            AnalysisRisk(
                risk.id,
                risk.decision_id,
                risk.consequences,
                risk.mitigation,
                risk.status,
                risk.resolution_reason,
            )
            for risk in selected.clarification.risks
        ),
        source_check_ids,
        selected.sources,
        selected.clarification.history_id,
        next(
            cycle.completed_at
            for cycle in selected.clarification.completed_cycles
            if cycle.cycle == selected.clarification.cycle
        ),
        tuple(_analysis_question(question) for question in selected.question_history),
    )


def snapshot_input_digest(selected: AnalysisSnapshotInput) -> str:
    return sha256(TypeAdapter(AnalysisSnapshotInput).dump_json(selected)).hexdigest()


def source_check(result: SourceVerification) -> CheckResult:
    return CheckResult(
        id=uuid5(result.source_id, "analysis-source-check-v1"),
        subject="Source fragment evidence",
        basis="Server-owned immutable document metadata, original bytes and saved parse",
        result=result.result,
        details=result.details,
        quality=Quality(
            QualityStatus.CONFIRMED if result.verified else QualityStatus.VIOLATION,
            "This check verifies source evidence only",
        ),
        method=result.method,
        subject_refs=(SubjectRef(SubjectKind.SOURCE, result.source_id),),
        source_ids=(result.source_id,),
        input_digest=result.input_digest,
        validator_id=result.validator_id,
        validator_version=result.validator_version,
        evaluated_scope=(result.source_id,),
        freshness=Freshness.CURRENT,
        origin=CheckOrigin.ANALYSIS,
    )


def snapshot_model(
    model: ArchitectureModel,
    selected: AnalysisSnapshotInput,
    requirements: tuple[Requirement, ...],
    verification: tuple[SourceVerification, ...],
) -> ArchitectureModel:
    checks: tuple[CheckResult, ...] = tuple(source_check(result) for result in verification)
    pending: CheckResult = CheckResult(
        uuid5(selected.extraction.id, f"architecture-not-run/{selected.clarification.cycle}"),
        "Architecture rules",
        "No architecture validator has run",
        CheckOutcome.NOT_RUN,
    )
    sources: dict[UUID, Source | SourcePin] = {
        pin.id: pin for pin in (*model.sources, *selected.sources)
    }
    requirement_records: dict[UUID, Requirement] = {
        requirement.id: requirement for requirement in (*model.requirements, *requirements)
    }
    candidate: ArchitectureModel = replace(
        model,
        requirements=tuple(requirement_records.values()),
        sources=tuple(sources.values()),
        analysis=_freeze_analysis(selected, requirements, tuple(check.id for check in checks)),
    )
    invalidated: ArchitectureModel = invalidate_changes(model, candidate)
    check_records: dict[UUID, CheckResult] = {
        check.id: check for check in (*invalidated.checks, *checks, pending)
    }
    return replace(
        invalidated,
        checks=tuple(check_records.values()),
        check_report=replace(
            invalidated.check_report, method="not_run", check_ids=tuple(check_records)
        ),
    )

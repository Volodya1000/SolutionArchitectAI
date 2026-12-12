from uuid import UUID

from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisRisk,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.requirements import (
    SourcePin,
)
from solution_architect_ai.domain.architecture.runtime_validation.context import (
    RuntimeValidationContext,
)
from solution_architect_ai.domain.architecture.runtime_validation.sources import validate_pin


def scope_and_analysis(validation: RuntimeValidationContext) -> None:
    object_id: UUID
    if validation.model.scope is not None:
        for object_id in validation.model.scope.selected_object_ids:
            validation.reference(
                None,
                "scope.selected_object_ids",
                object_id,
                {o.id for o in validation.model.objects},
            )
    analysis: AnalysisSnapshot | None = validation.model.analysis
    if analysis is None:
        return
    if analysis.cycle < 0 or analysis.resume_version < 0:
        validation.issues.append(
            ValidationIssue(
                "invalid_analysis",
                analysis.run_id,
                "analysis",
                "Analysis counters must be nonnegative",
            )
        )
    validation.revision_refs(
        None,
        "analysis.requirement_refs",
        analysis.requirement_refs,
        {item.id: item.revision for item in validation.model.requirements},
    )
    pin: SourcePin
    for pin in analysis.sources:
        validate_pin(validation, analysis.run_id, pin, field_prefix="analysis.sources")
    check_id: UUID
    for check_id in analysis.source_check_ids:
        validation.reference(
            None, "analysis.source_check_ids", check_id, {c.id for c in validation.model.checks}
        )


def snapshot_links(validation: RuntimeValidationContext, snapshot: AnalysisSnapshot) -> None:
    selected_ids: set[UUID] = {ref.id for ref in snapshot.requirement_refs}
    question: AnalysisQuestion
    requirement_id: UUID
    for question in (*snapshot.questions, *snapshot.question_history):
        try:
            question.validate_local()
        except ValueError as error:
            validation.issues.append(
                ValidationIssue("invalid_question", question.id, "analysis.questions", str(error))
            )
    for question in snapshot.questions:
        for requirement_id in question.requirement_ids:
            validation.reference(
                question.id, "analysis.questions.requirement_ids", requirement_id, selected_ids
            )
    _snapshot_answer_links(validation, snapshot)
    _snapshot_risk_links(validation, snapshot)


def _snapshot_answer_links(
    validation: RuntimeValidationContext, snapshot: AnalysisSnapshot
) -> None:
    questions: tuple[AnalysisQuestion, ...] = (*snapshot.questions, *snapshot.question_history)
    question_ids: set[UUID] = {question.id for question in questions}
    question_pairs: set[tuple[UUID, int]] = {
        (question.id, question.revision) for question in questions
    }
    risks: dict[UUID, AnalysisRisk] = {risk.id: risk for risk in snapshot.risks}
    answer: AnalysisAnswer
    for answer in snapshot.answers:
        try:
            answer.validate_local()
        except ValueError as error:
            validation.issues.append(
                ValidationIssue(
                    "invalid_answer", answer.decision_id, "analysis.answers", str(error)
                )
            )
        _snapshot_answer_question(validation, answer, question_ids, question_pairs)
        if answer.risk_id is not None:
            validation.reference(
                answer.decision_id, "analysis.answers.risk_id", answer.risk_id, risks
            )
            risk: AnalysisRisk | None = risks.get(answer.risk_id)
            if risk is not None and risk.decision_id != answer.decision_id:
                validation.issues.append(
                    ValidationIssue(
                        "association_mismatch",
                        answer.decision_id,
                        "analysis.answers.risk_id",
                        "Risk belongs to another answer",
                    )
                )


def _snapshot_answer_question(
    validation: RuntimeValidationContext,
    answer: AnalysisAnswer,
    question_ids: set[UUID],
    question_pairs: set[tuple[UUID, int]],
) -> None:
    validation.reference(
        answer.decision_id, "analysis.answers.question_id", answer.question_id, question_ids
    )
    if (
        answer.question_id in question_ids
        and (answer.question_id, answer.question_revision) not in question_pairs
    ):
        validation.issues.append(
            ValidationIssue(
                "revision_mismatch",
                answer.decision_id,
                "analysis.answers.question_revision",
                "Referenced question revision is absent from the frozen snapshot",
            )
        )


def _snapshot_risk_links(validation: RuntimeValidationContext, snapshot: AnalysisSnapshot) -> None:
    answers: dict[UUID, AnalysisAnswer] = {
        answer.decision_id: answer for answer in snapshot.answers
    }
    risk: AnalysisRisk
    for risk in snapshot.risks:
        if risk.status not in {"open", "closed", "realized"}:
            validation.issues.append(
                ValidationIssue(
                    "invalid_status",
                    risk.id,
                    "analysis.risks.status",
                    "Unknown analysis risk status",
                )
            )
        validation.reference(risk.id, "analysis.risks.decision_id", risk.decision_id, answers)
        answer: AnalysisAnswer | None = answers.get(risk.decision_id)
        if answer is not None and answer.risk_id != risk.id:
            validation.issues.append(
                ValidationIssue(
                    "association_mismatch",
                    risk.id,
                    "analysis.risks.decision_id",
                    "Answer does not link to this risk",
                )
            )

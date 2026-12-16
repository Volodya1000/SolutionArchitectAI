from solution_architect_ai.application.internal.context.clarifications.mandatory_conflict_questions import (
    same_source_clause,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    BoundOperation,
    BoundOperationSelection,
    ClarificationSet,
    ExternalResult,
    OperationResult,
    OperationSelection,
    QuestionCandidate,
    QuestionSelection,
    RowOutcome,
    RowSelection,
    SelectedQuestions,
    TableSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.prompts.revisions import (
    prioritizes_bound_result,
    questions_contract,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.source_selection import (
    bind_source_selection,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.evidence_models import Evidence


def uses_question_selection(context: ClarificationContext) -> bool:
    return questions_contract(context.pipeline_versions).inputs.selection


def bind_question_selection(
    candidate: QuestionSelection,
    context: ClarificationContext,
    *,
    bindings: dict[str, ContextFragment] | None = None,
) -> QuestionCandidate:
    evidence: list[Evidence] = bind_source_selection(
        candidate.subject_fragment_ids, context.part, bindings=bindings
    )
    sources: list[SourceRef] = [verify_evidence(item, context.part) for item in evidence]
    identifiers: list[str] = subject_requirement_ids(sources, context)
    if not identifiers:
        raise EvidenceValidationFailure("requirement_ids", "no requirement owns selected subject")
    return QuestionCandidate(
        gap_key=candidate.gap_key,
        text=candidate.text,
        basis=candidate.basis,
        dependent_decision=candidate.dependent_decision,
        blocking=candidate.blocking,
        requirement_ids=identifiers,
        evidence=evidence,
        changed_basis=candidate.changed_basis,
    )


def subject_requirement_ids(sources: list[SourceRef], context: ClarificationContext) -> list[str]:
    return [
        str(requirement.id)
        for requirement in context.requirements
        if str(requirement.id) in context.requirement_ids
        and any(
            same_source_clause(subject, source) and subject.locator == source.locator
            for subject in sources
            for source in requirement.sources
        )
    ]


def check_row_outcomes(
    selection: RowSelection | TableSelection, context: ClarificationContext
) -> None:
    expected: set[str] = set(context.payload.review_rows)
    actual: list[str] = [item.requirement_id for item in selection.outcomes]
    if set(actual) != expected or len(actual) != len(expected):
        raise EvidenceValidationFailure("outcomes", "Cover each review_rows ID exactly once.")
    rows: dict[str, list[str]] = {r.id: r.fragment_ids for r in context.payload.requirements}
    questions: dict[str, QuestionSelection] = {q.gap_key: q for q in selection.questions}
    for item in selection.outcomes:
        check_outcome_link(item, questions, rows[item.requirement_id])


def check_outcome_link(
    item: RowOutcome, questions: dict[str, QuestionSelection], row: list[str]
) -> None:
    if item.status not in {"receipt_pending", "registration_pending"}:
        if item.gap_key is not None:
            raise EvidenceValidationFailure("outcomes", "Only pending outcomes link a gap.")
        return
    question: QuestionSelection | None = questions.get(item.gap_key or "")
    if (
        not question
        or not question.blocking
        or not set(row).issubset(question.subject_fragment_ids)
    ):
        raise EvidenceValidationFailure(
            "outcomes", "Link pending outcomes to a blocking question citing the whole row."
        )


def bind_clarification_selection(
    selection: SelectedQuestions, context: ClarificationContext
) -> ClarificationSet:
    if isinstance(selection, (RowSelection, TableSelection)):
        check_row_outcomes(selection, context)
    candidates: list[QuestionSelection] = selection.questions
    if isinstance(selection, (OperationSelection, BoundOperationSelection)):
        candidates = operation_questions(selection, context) + candidates
    if isinstance(selection, (TableSelection, OperationSelection, BoundOperationSelection)):
        candidates = selection.conflicts + candidates
        if len(candidates) > 100:
            raise EvidenceValidationFailure(
                "questions", "At most 100 questions including conflicts."
            )
    questions: list[QuestionCandidate] = [
        bind_question_selection(candidate, context) for candidate in candidates
    ]
    if isinstance(selection, BoundOperationSelection) and prioritizes_bound_result(
        context.pipeline_versions
    ):
        questions = prefer_bound_choices(selection, questions)
    return ClarificationSet(questions=questions)


def prefer_bound_choices(
    selection: BoundOperationSelection, questions: list[QuestionCandidate]
) -> list[QuestionCandidate]:
    # All candidates, including paraphrases, must pass source binding and limits.
    # Only the final (free-form) list can duplicate a server-rendered choice.
    bound: list[ExternalResult] = [
        row.external
        for row in selection.outcomes
        if row.external and not row.external.pending_rule_ids
    ]
    start: int = len(questions) - len(selection.questions)
    retained: list[QuestionCandidate] = questions[:start]
    for free, candidate in zip(selection.questions, questions[start:], strict=True):
        if not any(
            item.gap_key == free.gap_key
            and {item.event_fragment_id, item.result_fragment_id} <= set(free.subject_fragment_ids)
            for item in bound
        ):
            retained.append(candidate)
    return retained


def operation_questions(
    selection: OperationSelection | BoundOperationSelection, context: ClarificationContext
) -> list[QuestionSelection]:
    actual: list[str] = [item.requirement_id for item in selection.outcomes]
    if set(actual) != set(context.payload.review_rows) or len(set(actual)) != len(actual):
        raise EvidenceValidationFailure("outcomes", "Cover each review_rows ID exactly once.")
    rows: dict[str, list[str]] = {r.id: r.fragment_ids for r in context.payload.requirements}
    rules: set[str] = {f.fragment_id for f in context.payload.fragments}
    rules.update(
        str(d.decision_id) for d in context.payload.decisions if d.resolution != "rejected"
    )
    result: list[QuestionSelection] = []
    for item in selection.outcomes:
        row: list[str] = rows[item.requirement_id]
        question: QuestionSelection | None
        if isinstance(item, BoundOperation):
            question = bound_question(item, row, rules, context)
        else:
            check_pending_result(item, row, rules)
            question = item.pending_question
        if question:
            result.append(question)
    return result


def check_pending_result(item: OperationResult, row: list[str], rules: set[str]) -> None:
    question: QuestionSelection | None = item.pending_question
    if item.result_kind not in {"recipient_gets_records", "external_registration"}:
        if question or item.pending_rule_ids:
            raise EvidenceValidationFailure(
                "outcomes", "Only external outcomes have pending rules."
            )
        return
    check_external_rule(item, rules)
    if question and (not question.blocking or not set(row).issubset(question.subject_fragment_ids)):
        raise EvidenceValidationFailure(
            "pending_question", "Cite the full row for a blocking choice."
        )


def check_external_rule(item: OperationResult, rules: set[str]) -> None:
    if not set(item.pending_rule_ids) <= rules:
        raise EvidenceValidationFailure("pending_rule_ids", "Use only supplied rule IDs.")
    if bool(item.pending_rule_ids) == bool(item.pending_question):
        raise EvidenceValidationFailure(
            "pending_question",
            "Supply either an explicit contingency rule or a question about proceeding while the result is unknown.",
        )


def bound_question(
    item: BoundOperation, row: list[str], rules: set[str], context: ClarificationContext
) -> QuestionSelection | None:
    external: ExternalResult | None = item.external
    if (item.result_kind == "external_result") != (external is not None):
        raise EvidenceValidationFailure("external", "Bind exactly the external results.")
    if external is None:
        return None
    event_id: str = external.event_fragment_id
    result_id: str = external.result_fragment_id
    if event_id == result_id or not {event_id, result_id} <= set(row):
        raise EvidenceValidationFailure("external", "Select distinct event and result in this row.")
    # Provenance only. Whether a separate rule actually settles this choice is a semantic check.
    if not set(external.pending_rule_ids) <= rules - {event_id, result_id}:
        raise EvidenceValidationFailure("pending_rule_ids", "Cite a separate contingency rule.")
    if external.pending_rule_ids:
        return None
    event: str = bind_source_selection([event_id], context.part)[0].quote.strip()
    result: str = bind_source_selection([result_id], context.part)[0].quote.strip()
    return pending_choice(external, row, event, result)


def pending_choice(
    external: ExternalResult, row: list[str], event: str, result: str
) -> QuestionSelection:
    text: str
    decision: str
    label: str = result.removesuffix(".")
    if external.language == "ru":
        text = (
            f"Можно ли завершить операцию «{event}», пока неизвестно, достигнут ли результат "
            f"«{label}», или её нужно отложить?"
        )
        decision = f"Завершить операцию «{event}» или отложить до выяснения результата «{label}»."
    else:
        text = (
            f"Can “{event}” be completed while it is unknown whether “{label}” holds, "
            "or must it be deferred?"
        )
        decision = f"Complete “{event}” or defer until the outcome “{label}” is known."
    return QuestionSelection(
        gap_key=external.gap_key,
        text=text,
        basis=result,
        dependent_decision=decision,
        subject_fragment_ids=row,
        blocking=True,
        changed_basis=external.changed_basis,
    )

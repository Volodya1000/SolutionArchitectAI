from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignAliasPrefix,
    DesignAnalysisRef,
)
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisRisk,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin


def analysis_aliases(model: ArchitectureModel, selected: EntityRevision) -> tuple[DesignAlias, ...]:
    snapshot: AnalysisSnapshot | None = model.analysis
    if snapshot is None:
        return ()
    owner: SubjectRef = SubjectRef(SubjectKind.REQUIREMENT, selected.id, selected.revision)
    questions: dict[tuple[str, int], AnalysisQuestion] = {
        (str(item.id), item.revision): item
        for item in (*snapshot.question_history, *snapshot.questions)
        if selected.id in item.requirement_ids
    }
    aliases: list[DesignAlias] = [
        _question_alias(f"{DesignAliasPrefix.QUESTION}{index}", question, snapshot, owner)
        for index, question in enumerate((questions[key] for key in sorted(questions)), 1)
    ]
    answers: tuple[AnalysisAnswer, ...] = tuple(
        sorted(
            (
                item
                for item in snapshot.answers
                if selected.id in item.requirement_ids
                and (str(item.question_id), item.question_revision) in questions
            ),
            key=lambda item: (str(item.decision_id), item.revision),
        )
    )
    aliases.extend(
        _answer_alias(f"{DesignAliasPrefix.ANSWER}{index}", answer, snapshot, model, owner)
        for index, answer in enumerate(answers, 1)
    )
    risks: tuple[AnalysisRisk, ...] = tuple(
        sorted(
            (
                item
                for item in snapshot.risks
                if any(answer.decision_id == item.decision_id for answer in answers)
            ),
            key=lambda item: str(item.id),
        )
    )
    aliases.extend(
        DesignAlias(
            f"{DesignAliasPrefix.RISK}{index}",
            owner,
            f"status: {risk.status}\n{risk.consequences}\n{risk.mitigation}\n"
            f"resolution_reason: {risk.resolution_reason}",
            analysis_ref=DesignAnalysisRef(
                "risk", risk.id, 1, snapshot.run_id, snapshot.cycle, decision_id=risk.decision_id
            ),
        )
        for index, risk in enumerate(risks, 1)
    )
    return tuple(aliases)


def _question_alias(
    alias: str,
    question: AnalysisQuestion,
    snapshot: AnalysisSnapshot,
    owner: SubjectRef,
) -> DesignAlias:
    return DesignAlias(
        alias,
        owner,
        f"status: {question.status}\nblocking: {question.blocking}\n{question.text}\n"
        f"{question.basis}\n{question.dependent_decision}\n"
        f"mandatory_conflict: {question.mandatory_conflict}\n"
        f"mandatory_conflict_resolved: {question.mandatory_conflict_resolved}",
        analysis_ref=DesignAnalysisRef(
            "question",
            question.id,
            question.revision,
            snapshot.run_id,
            snapshot.cycle,
            question_id=question.id,
            question_revision=question.revision,
        ),
    )


def _answer_alias(
    alias: str,
    answer: AnalysisAnswer,
    snapshot: AnalysisSnapshot,
    model: ArchitectureModel,
    owner: SubjectRef,
) -> DesignAlias:
    pins: tuple[SourcePin, ...] = tuple(
        sorted(
            (
                pin
                for pin in model.sources
                if isinstance(pin, SourcePin)
                and any(
                    pin.version_id == version.version_id and pin.sha256 == version.sha256
                    for version in answer.source_versions
                )
            ),
            key=lambda pin: str(pin.id),
        )
    )
    assumption: str = ""
    if answer.assumption is not None:
        assumption = (
            f"\nUNVERIFIED ASSUMPTION: {answer.assumption.responsible}\n"
            f"{answer.assumption.verification_condition}\n{answer.assumption.consequences}\n"
            f"{answer.assumption.mitigation}"
        )
    return DesignAlias(
        alias,
        owner,
        f"kind: {answer.kind}\nresolution: {answer.resolution}\n"
        f"author: {answer.author} [{answer.author_id}]\ncreated_at: {answer.created_at.isoformat()}\n"
        f"{answer.text}\n{answer.basis}{assumption}",
        pins,
        analysis_ref=DesignAnalysisRef(
            "answer",
            answer.operation_id,
            answer.revision,
            snapshot.run_id,
            snapshot.cycle,
            question_id=answer.question_id,
            question_revision=answer.question_revision,
            decision_id=answer.decision_id,
            source_versions=answer.source_versions,
        ),
    )

from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256

from backend.test_helpers.design_catalogue import (
    alias_for,
    context_fixture,
    identifier,
    model_fixture,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisRisk,
    AnalysisSnapshot,
    AnalysisSourceVersion,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def test_context_is_reproducible_contains_exact_pins_and_full_frozen_catalogue() -> None:
    base: ArchitectureModel = model_fixture()
    context: DesignContext = context_fixture(base)
    reordered: DesignContext = context_fixture(replace(base, objects=tuple(reversed(base.objects))))
    assert context.input_digest == reordered.input_digest
    assert context.input_digest == sha256(context.manifest_json.encode()).hexdigest()
    assert "Manual label" in context.manifest_json
    assert "Load sales daily." in context.manifest_json
    selected: str = alias_for(context, SubjectKind.REQUIREMENT, "req")
    binding: DesignAlias = next(item for item in context.aliases if item.alias == selected)
    assert binding.ref == SubjectRef(SubjectKind.REQUIREMENT, identifier("req"), 3)
    assert binding.pins == base.requirements[0].evidence
    assert context_fixture(replace(base, name="Another model")).input_digest != context.input_digest


def test_analysis_aliases_preserve_exact_question_revision_author_time_and_risk_binding() -> None:
    base: ArchitectureModel = model_fixture()
    requirement_ref: EntityRevision = EntityRevision(identifier("req"), 3)
    question: AnalysisQuestion = AnalysisQuestion(
        identifier("question"),
        "responsibility",
        2,
        "Who owns daily loading?",
        "No operator was specified.",
        "Select the responsible component.",
        False,
        (identifier("req"),),
        (),
        status="answered",
    )
    answer: AnalysisAnswer = AnalysisAnswer(
        identifier("answer-operation"),
        identifier("run"),
        question.id,
        2,
        identifier("answer-decision"),
        "fact",
        "The ingestion team owns loading.",
        "Documented operator responsibility.",
        identifier("author"),
        "Architect",
        datetime(2026, 12, 1, tzinfo=UTC),
        (identifier("req"),),
        source_versions=(AnalysisSourceVersion(identifier("version"), "a" * 64),),
        resolution="accepted",
    )
    risk: AnalysisRisk = AnalysisRisk(
        identifier("risk"),
        answer.decision_id,
        "Operator availability",
        "Document a backup operator.",
    )
    analysis: AnalysisSnapshot = AnalysisSnapshot(
        identifier("run"),
        2,
        5,
        "c" * 64,
        (requirement_ref,),
        questions=(question,),
        answers=(answer,),
        risks=(risk,),
    )
    context: DesignContext = context_fixture(replace(base, analysis=analysis))
    question_alias: DesignAlias = next(
        item for item in context.aliases if item.alias.startswith("Q")
    )
    answer_alias: DesignAlias = next(item for item in context.aliases if item.alias.startswith("A"))
    risk_alias: DesignAlias = next(item for item in context.aliases if item.alias.startswith("K"))
    assert question_alias.analysis_ref is not None
    assert question_alias.analysis_ref.id == question.id
    assert question_alias.analysis_ref.revision == 2
    assert answer_alias.analysis_ref is not None
    assert answer_alias.analysis_ref.question_id == question.id
    assert answer_alias.analysis_ref.question_revision == 2
    assert answer_alias.analysis_ref.decision_id == answer.decision_id
    assert answer_alias.pins == base.requirements[0].evidence
    assert "Architect" in answer_alias.text
    assert "2026-12-01T00:00:00+00:00" in answer_alias.text
    assert "resolution: accepted" in answer_alias.text
    assert risk_alias.analysis_ref is not None
    assert risk_alias.analysis_ref.decision_id == answer.decision_id
    assert "Operator availability" in risk_alias.text

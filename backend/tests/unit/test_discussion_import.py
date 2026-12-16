from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.proposals.discussion_review import (
    verify_import,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementBasis,
    RefinementContent,
    RequirementRefinement,
)
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisSnapshot,
    ResolutionAudit,
)


def approved_revision(decision: DecisionResult) -> RequirementRefinement:
    question: ClarificationQuestion = ClarificationQuestion(
        id=decision.question_id,
        gap_key="pilot",
        text="Which records?",
        basis="BRD",
        dependent_decision="Storage",
        blocking=True,
        status="assumed",
        requirement_ids=list(decision.requirement_ids),
        sources=[],
    )
    return RequirementRefinement(
        id=uuid4(),
        task_id=uuid4(),
        chat_id=uuid4(),
        revision=1,
        operation_id=uuid4(),
        author_id=decision.author_id,
        author=decision.author,
        created_at=decision.created_at,
        basis=RefinementBasis(
            analysis=ClarificationView(
                run_id=decision.run_id,
                history_id=uuid4(),
                cycle=2,
                questions=[question],
                decisions=[decision],
            ),
            requirement_id=decision.requirement_ids[0],
            sources=[],
            previous_id=None,
            previous_text="90 days",
            sources_current=True,
        ),
        content=RefinementContent(
            text="30 days",
            scope="Pilot",
            conditions="90 days elsewhere",
            divergence="Pilot only",
            open_remainder="Backup schedule",
            reason="Policy",
        ),
    )


def test_import_tolerates_order_but_requires_same_verification_in_same_cycle() -> None:
    requirements: tuple[UUID, UUID] = (UUID(int=2), UUID(int=1))
    pending: DecisionResult = DecisionResult(
        operation_id=uuid4(),
        run_id=uuid4(),
        question_id=uuid4(),
        question_revision=1,
        decision_id=uuid4(),
        kind="assumption",
        text="Pilot records distinguishable",
        basis="Tag",
        author_id=uuid4(),
        author="Architect",
        created_at=datetime.now(UTC),
        requirement_ids=requirements,
        source_versions=(
            SourceVersion(version_id=UUID(int=4), sha256="a" * 64),
            SourceVersion(version_id=UUID(int=3), sha256="b" * 64),
        ),
        assumption=AssumptionDetails(
            responsible="Owner",
            verification_condition="Sample",
            consequences="Early deletion",
            mitigation="Audit",
        ),
        risk_id=uuid4(),
    )
    audit: ResolutionAudit = ResolutionAudit("Sample checked", uuid4(), "Owner", datetime.now(UTC))
    approved: RequirementRefinement = approved_revision(pending.resolve("confirmed", audit))
    answer: AnalysisAnswer = approved.basis.analysis.decisions[0].to_analysis_answer()
    snapshot: AnalysisSnapshot = AnalysisSnapshot(
        run_id=pending.run_id,
        history_id=approved.basis.analysis.history_id,
        cycle=2,
        resume_version=1,
        digest="f" * 64,
        requirement_refs=(),
        questions=(
            AnalysisQuestion(
                pending.question_id,
                "pilot",
                1,
                "Which records?",
                "BRD",
                "Storage",
                True,
                requirements,
                (),
                "assumed",
            ),
        ),
        answers=(
            replace(
                answer,
                requirement_ids=requirements[::-1],
                source_versions=answer.source_versions[::-1],
            ),
        ),
    )
    verify_import(snapshot, approved)
    with pytest.raises(ArchitectureFailure) as failure:
        verify_import(replace(snapshot, answers=(pending.to_analysis_answer(),)), approved)
    assert failure.value.code == "proposal_decision_changed"

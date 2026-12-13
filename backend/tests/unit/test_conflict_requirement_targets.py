from uuid import uuid4

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.context.clarifications.mandatory_conflict_questions import (
    bind_confirmed_conflicts,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import RequirementCategory


def test_conflict_question_targets_both_source_rules_without_unrelated_same_fragment_statement() -> (
    None
):
    source: ParsedDocument = document(uuid4(), "Keep 3 days. Keep 9 days. Read only.")
    requirements: list[RequirementView] = []
    text: str
    for text in ("Keep 3 days.", "Keep 9 days.", "Read only."):
        requirement: RequirementView = referenced_requirement(source, source.fragments[0])
        requirement.original_text = requirement.normalized_text = text
        requirement.sources[0].quote = text
        requirements.append(requirement)
    conflict: RequirementView = referenced_requirement(source, source.fragments[0])
    conflict.category = RequirementCategory.CONTRADICTION
    conflict.sources = [item.sources[0] for item in requirements[:2]]
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="retention",
        text="Which retention applies?",
        basis="Two source rules",
        dependent_decision="Deletion schedule",
        blocking=True,
        requirement_ids=[conflict.id],
        sources=conflict.sources,
    )
    assessment: ConflictAssessment = ConflictAssessment(
        requirement_id=conflict.id,
        status="confirmed",
        reason="Incompatible limits",
        sources=conflict.sources,
    )
    original_sources: list[SourceRef] = list(conflict.sources)

    bound: ClarificationQuestion = bind_confirmed_conflicts(
        [*requirements, conflict], [question], [assessment]
    )[0]

    assert set(bound.requirement_ids) == {conflict.id, requirements[0].id, requirements[1].id}
    assert len(bound.requirement_ids) == 3
    assert bound.sources == original_sources
    assert question.requirement_ids == [conflict.id]
    assert all(source.quote in bound.text for source in original_sources)
    assert bound.dependent_decision == question.dependent_decision

import json
from datetime import UTC, datetime
from uuid import uuid4

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
    clarification_payload_json,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_decision_selector import (
    applicable_review_decisions,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_workflow import (
    answer_review_context,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import ParsedDocument


def test_answer_review_contains_current_decision_without_unrelated_open_history() -> None:
    source: ParsedDocument = document(uuid4(), "Keep 3 days. Keep 9 days.")
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="retention",
        text="Which time applies?",
        basis="Conflicting rules",
        dependent_decision="Deletion schedule",
        blocking=True,
        status="answered",
        requirement_ids=[requirement.id],
        sources=requirement.sources,
        mandatory_conflict="Two limits",
    )
    unrelated: ClarificationQuestion = question.model_copy(
        update={
            "id": uuid4(),
            "gap_key": "notification",
            "status": "open",
            "mandatory_conflict": None,
        }
    )
    decision: DecisionResult = DecisionResult(
        operation_id=uuid4(),
        run_id=uuid4(),
        question_id=question.id,
        question_revision=1,
        decision_id=uuid4(),
        kind="answer",
        text="Use 3 days, replacing 9 days.",
        basis="Owner choice",
        author_id=uuid4(),
        author="Owner",
        created_at=datetime.now(UTC),
        requirement_ids=[requirement.id],
    )
    original: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [unrelated, question],
        [decision],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16000, 2048),
    )

    selected: ClarificationContext = answer_review_context(original, question, decision)

    assert selected.history == (question,)
    assert selected.decisions == (decision,)
    assert applicable_review_decisions(selected, question) == [decision]
    assert selected.part.fragments == original.part.fragments
    assert selected.requirements == original.requirements
    assert original.history == (unrelated, question)


def test_compact_generation_retains_authentic_sources_claims_and_verification_flags() -> None:
    source: ParsedDocument = document(uuid4(), "Requests are accepted only before confirmation.")
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16000, 2048),
    )
    legacy: ExtractionPipelineVersions = current_extraction_pipeline_versions().model_copy(
        update={"clarification_prompt_version": "clarify-5"}
    )
    compact: str = clarification_payload_json(context.payload, None)
    full: str = clarification_payload_json(context.payload, legacy)
    assert full == context.payload.model_dump_json()
    assert len(compact) < len(full)
    value: dict[str, object] = json.loads(compact)
    assert value["fragments"] == context.payload.model_dump()["fragments"]
    assert requirement.normalized_text in compact
    assert '"status":"verified"' in compact
    assert '"source_available":true' in compact
    assert context.payload.requirements[0].original_text == requirement.original_text
    assert context.payload.requirements[0].evidence[0].candidate_quote == source.fragments[0].text

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4

import pytest

from backend.test_helpers.clarification_models import ClarificationModel, referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.agents.clarification_agent import (
    ClarificationAgent,
    map_clarification_questions,
)
from solution_architect_ai.application.internal.architecture.export.register import answer_record
from solution_architect_ai.application.internal.architecture.initial.context import (
    first_context,
)
from solution_architect_ai.application.internal.architecture.serialization import model_payload
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.discussion.review_input import (
    review_input,
)
from solution_architect_ai.application.internal.context.source_fingerprints import (
    fragment_fingerprints,
    requirement_fingerprint,
)
from solution_architect_ai.application.internal.models.answer_review_context_models import (
    ReviewInput,
)
from solution_architect_ai.application.internal.models.answer_review_models import (
    AssumptionCandidate,
    MessageEvidence,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.clarification_review_models import (
    ClarificationReviewResult,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.validation.answer_review_validation import (
    validate_assumption,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AssumptionContent,
    PrepareAssumption,
    RejectedAnswer,
    VerificationContent,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    AssumptionRevision,
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
    NewRemainder,
    RetainedRemainder,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.domain.architecture.analysis import AnalysisAnswer
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.persistence.architecture.codec import decode_model, encode_model


def context(statement: str) -> ReviewContext:
    return ReviewContext(
        uuid4(),
        ClarificationView(run_id=uuid4(), history_id=uuid4()),
        [],
        True,
        [
            MessageView(
                id=UUID(int=1),
                role=MessageRole.USER,
                content=statement,
                position=0,
                incomplete=False,
            )
        ],
        (),
    )


def candidate() -> AssumptionCandidate:
    return AssumptionCandidate(
        kind="assumption",
        assumption=AssumptionContent(
            text="AD только локально",
            basis="Предложение",
            scope="Локально",
            assumption=AssumptionDetails(
                responsible="Иван",
                verification_condition="Пилот",
                consequences="Задержка",
                mitigation="Проверка",
            ),
        ),
        verification=None,
        question=None,
        reason="Выбрана область",
        support="Иван проверит локальный пилот",
        intent="substantive",
        references=[MessageEvidence(message_id=UUID(int=1), quote="Иван проверит локальный пилот")],
    )


@pytest.mark.parametrize(
    "statement", ["Да", "Ассистент назвал владельцем Ивана", "Пётр проверит локальный пилот"]
)
def test_model_cannot_supply_an_unquoted_owner_or_consent(statement: str) -> None:
    with pytest.raises(Conflict, match="assumption_support_missing"):
        validate_assumption(
            candidate(),
            context(statement),
            PrepareAssumption(
                action="prepare_assumption",
                operation_id=uuid4(),
                expected_version=0,
                last_message_id=uuid4(),
                purpose="accept",
            ),
        )


def test_exact_user_quote_and_named_owner_allow_a_proposal_not_a_decision() -> None:
    proposal: AssumptionCandidate = candidate()
    assert (
        validate_assumption(
            proposal,
            context("Иван проверит локальный пилот"),
            PrepareAssumption(
                action="prepare_assumption",
                operation_id=uuid4(),
                expected_version=0,
                last_message_id=uuid4(),
                purpose="accept",
            ),
        )
        == proposal
    )


def test_verification_requires_literal_user_evidence_and_requested_outcome() -> None:
    proposal: AssumptionCandidate = AssumptionCandidate(
        kind="verification",
        assumption=None,
        verification=VerificationContent(resolution="confirm", evidence="Пилот успешен"),
        question=None,
        reason="Проверка",
        support="Иван проверил локальный пилот",
        intent="substantive",
        references=[
            MessageEvidence(message_id=UUID(int=1), quote="Иван проверил локальный пилот"),
            MessageEvidence(message_id=UUID(int=1), quote="Пилот успешен"),
        ],
    )
    command: PrepareAssumption = PrepareAssumption(
        action="prepare_assumption",
        operation_id=uuid4(),
        expected_version=0,
        last_message_id=uuid4(),
        purpose="confirm",
    )
    with pytest.raises(Conflict, match="assumption_support_missing"):
        validate_assumption(proposal, context("Иван проверил локальный пилот"), command)
    assert (
        validate_assumption(
            proposal, context("Иван проверил локальный пилот. Пилот успешен"), command
        )
        == proposal
    )
    with pytest.raises(Conflict, match="verification_evidence_missing"):
        validate_assumption(
            proposal,
            context("Иван проверил локальный пилот. Пилот успешен"),
            command.model_copy(update={"purpose": "refute"}),
        )


def residual_context() -> tuple[ClarificationContext, ClarificationQuestion]:
    source: ParsedDocument = document(
        uuid4(), "Authentication applies to local and cloud deployments."
    )
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    profile: ModelProfile = ModelProfile("test", StructuredMode.JSON_TEXT, 16000, 2048)
    initial: ClarificationContext = ClarificationContextBuilder().build(
        (source,), [requirement], [], [], profile
    )
    residual: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="remainder:auth",
        text="Как входить в облаке?",
        basis="Архитектор оставил облако открытым",
        dependent_decision="Облачный вход",
        blocking=True,
        requirement_ids=[requirement.id],
        sources=requirement.sources,
        parent_question_id=uuid4(),
        source_fingerprints=fragment_fingerprints(initial.part.fragments),
        requirement_fingerprints={requirement.id: requirement_fingerprint(requirement)},
    )
    followup: ClarificationContext = ClarificationContextBuilder().build(
        (source,), [requirement], [residual], [], profile
    )
    return followup, residual


def test_open_residual_survives_a_new_analysis_when_model_omits_it() -> None:
    followup: ClarificationContext
    residual: ClarificationQuestion
    followup, residual = residual_context()
    questions: list[ClarificationQuestion] = map_clarification_questions(
        ClarificationSet(questions=[]), followup
    )
    assert len(questions) == 1
    assert questions[0].id == residual.id
    assert questions[0].parent_question_id == residual.parent_question_id
    assert questions[0].status == "open"
    assert questions[0].blocks_completion
    assert questions[0].sources == residual.sources


def test_legacy_decision_round_trip_keeps_its_old_receipt_shape() -> None:
    original: DecisionResult = DecisionResult(
        operation_id=uuid4(),
        run_id=uuid4(),
        question_id=uuid4(),
        question_revision=1,
        decision_id=uuid4(),
        kind="answer",
        text="Ответ",
        basis="Основание",
        author_id=uuid4(),
        author="Автор",
        created_at=datetime.now(UTC),
        requirement_ids=(uuid4(),),
    )
    snapshot: dict[str, object] = original.model_dump()
    assert "scope" not in snapshot
    assert "previous_revisions" not in snapshot
    assert DecisionResult.model_validate(snapshot).model_dump() == snapshot


def test_pr_a_first_design_model_and_manifest_keep_exact_bytes() -> None:
    root: Path = Path(__file__).parents[1] / "fixtures/chat_assumptions"
    original: str = (root / "pr-a-model.json").read_text(encoding="utf-8")
    decoded: DecodedModel = decode_model(original)
    assert decoded.model is not None
    assert encode_model(decoded.model) == original
    assert model_payload(decoded.model) == json.loads(
        (root / "pr-a-model-payload.json").read_text(encoding="utf-8")
    )
    assert first_context(decoded.model).manifest_json + "\n" == (
        root / "pr-a-first-context.json"
    ).read_text(encoding="utf-8")


@pytest.mark.anyio
@pytest.mark.parametrize("modern", [False, True])
async def test_explicit_residual_survives_complete_review_pipeline(modern: bool) -> None:
    followup: ClarificationContext
    residual: ClarificationQuestion
    followup, residual = residual_context()
    if modern:
        followup = replace(followup, pipeline_versions=current_extraction_pipeline_versions())
    model: ClarificationModel = ClarificationModel('{"questions": []}')
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 10, 0, 1, 0, 12000),
        LangChainTokenCounter(2, chat_prompt=False),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    )
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(generator)
    ).run(followup, ExecutionBudget(1, monotonic() + 10, 5, correction_retries=0))
    assert len(result.questions) == 1
    assert result.questions[0].id == residual.id
    assert result.questions[0].parent_question_id == residual.parent_question_id
    assert result.questions[0].blocks_completion
    assert result.questions[0].status == "open"
    assert len(model.requests) == 1


def test_changed_brd_keeps_explicit_remainder_on_current_sources_without_llm_repetition() -> None:
    original: ClarificationContext
    residual: ClarificationQuestion
    original, residual = residual_context()
    file_id: UUID | None = residual.sources[0].file_id
    assert file_id is not None
    changed: ParsedDocument = document(
        file_id, "New BRD: environments are office and cloud. Authentication is still undecided."
    )
    first: RequirementView = referenced_requirement(changed, changed.fragments[0])
    second: RequirementView = referenced_requirement(changed, changed.fragments[0])
    unrelated: ParsedDocument = document(uuid4(), "Unrelated business service")
    foreign: RequirementView = referenced_requirement(unrelated, unrelated.fragments[0])
    current: ClarificationContext = ClarificationContextBuilder().build(
        (changed, unrelated), [first, second, foreign], [residual], [], original.profile
    )
    carried: list[ClarificationQuestion] = map_clarification_questions(
        ClarificationSet(questions=[]), current
    )
    assert len(carried) == 1
    actual: ClarificationQuestion = carried[0]
    assert actual.id == residual.id
    assert actual.gap_key == residual.gap_key
    assert actual.parent_question_id == residual.parent_question_id
    assert actual.text == residual.text
    assert actual.status == "open"
    assert actual.blocks_completion
    assert set(actual.requirement_ids) == {first.id, second.id}
    assert actual.sources == first.sources
    assert actual.previous_sources == residual.sources
    assert actual.previous_basis == residual.basis
    assert actual.basis == "Основания изменились: повторно рассмотрите открытый остаток."
    assert set(actual.requirement_fingerprints) == {first.id, second.id}
    repeated: ClarificationContext = ClarificationContextBuilder().build(
        (changed, unrelated), [first, second, foreign], [actual], [], original.profile
    )
    assert map_clarification_questions(ClarificationSet(questions=[]), repeated) == carried


def test_explicit_remainder_is_not_rebound_to_unrelated_document() -> None:
    original: ClarificationContext
    residual: ClarificationQuestion
    original, residual = residual_context()
    unrelated: ParsedDocument = document(uuid4(), "Unrelated business service")
    foreign: RequirementView = referenced_requirement(unrelated, unrelated.fragments[0])
    current: ClarificationContext = ClarificationContextBuilder().build(
        (unrelated,), [foreign], [residual], [], original.profile
    )
    assert map_clarification_questions(ClarificationSet(questions=[]), current) == []


def test_revision_audit_survives_snapshot_codec_and_export_without_changing_the_original_receipt() -> (
    None
):
    original: DecisionResult = DecisionResult(
        operation_id=uuid4(),
        run_id=uuid4(),
        question_id=uuid4(),
        question_revision=1,
        decision_id=uuid4(),
        kind="assumption",
        text="Локально и облако",
        basis="Исходное условие",
        author_id=uuid4(),
        author="Автор A",
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        requirement_ids=(uuid4(),),
        assumption=AssumptionDetails(
            responsible="Иван",
            verification_condition="Пилот",
            consequences="Задержка",
            mitigation="Резерв",
        ),
        risk_id=uuid4(),
    )
    receipt: str = original.model_dump_json()
    assert original.assumption is not None
    revised: DecisionResult = DecisionResult.model_validate(
        {
            **original.model_dump(),
            "text": "Только локально",
            "revision": 2,
            "revision_author_id": uuid4(),
            "revision_author": "Автор B",
            "revised_at": datetime(2026, 12, 2, tzinfo=UTC),
            "revision_reason": "Облако не согласовано",
            "previous_revisions": (
                AssumptionRevision(
                    revision=1,
                    text=original.text,
                    basis=original.basis,
                    assumption=original.assumption,
                    scope=None,
                    author_id=original.author_id,
                    author=original.author,
                    created_at=original.created_at,
                ),
            ),
        }
    )
    frozen: AnalysisAnswer = revised.to_analysis_answer()
    assert frozen.revision_audit is not None
    assert frozen.author == "Автор A"
    assert frozen.revision_audit.author == "Автор B"
    assert frozen.revision_audit.previous_revisions[0].text == "Локально и облако"
    root: Path = Path(__file__).parents[1] / "fixtures/chat_assumptions"
    model: ArchitectureModel | None = decode_model((root / "pr-a-model.json").read_text()).model
    assert model is not None
    assert model.analysis is not None
    snapshot: ArchitectureModel = replace(
        model, analysis=replace(model.analysis, answers=(frozen,))
    )
    restored: ArchitectureModel | None = decode_model(encode_model(snapshot)).model
    assert restored is not None
    assert restored.analysis is not None
    assert restored.analysis.answers[0] == frozen
    html: str = answer_record(restored.analysis.answers[0])
    assert "Первоначальный автор: Автор A" in html
    assert "Пересмотр · Автор B · 2026-12-02" in html
    assert "Облако не согласовано" in html
    assert "Локально и облако" in html
    assert original.model_dump_json() == receipt
    assert "Автор B" not in answer_record(original.to_analysis_answer())


def test_review_projection_preserves_related_open_questions_and_pinned_state() -> None:
    followup: ClarificationContext
    residual: ClarificationQuestion
    followup, residual = residual_context()
    parent: ClarificationQuestion = ClarificationQuestion.model_validate(
        {
            **residual.model_dump(),
            "id": residual.parent_question_id,
            "parent_question_id": None,
            "text": "Как входить?",
        }
    )
    pinned: ClarificationView = ClarificationView(
        run_id=uuid4(),
        history_id=uuid4(),
        questions=[parent, residual],
        requirements=list(followup.requirements),
    )
    original: str = pinned.model_dump_json()
    review: ReviewContext = ReviewContext(uuid4(), pinned, parent.sources, True, [], ())
    payload: ReviewInput = review_input(review, "replace")
    assert payload.target_question.id == parent.id
    assert payload.related_questions == [residual]
    assert payload.related_questions[0].blocks_completion
    assert payload.requirements == list(followup.requirements)
    assert payload.source_fragments == parent.sources
    assert pinned.model_dump_json() == original


def test_review_preserves_target_candidates_separately_from_authentic_fragments() -> None:
    followup: ClarificationContext
    question: ClarificationQuestion
    followup, question = residual_context()
    authentic: SourceRef = question.sources[0]
    candidate_source: SourceRef = SourceRef.model_validate(
        authentic.model_dump()
        | {
            "quote": "Cloud authentication is already selected",
            "status": EvidenceStatus.UNVERIFIED,
            "reason": "Candidate quote is absent from the fragment",
        }
    )
    question.sources = [candidate_source]
    question.basis = "The candidate contradicts the unresolved cloud scope"
    requirement_source: SourceRef = SourceRef.model_validate(
        authentic.model_dump() | {"quote": "Authentication applies to local"}
    )
    requirement: RequirementView = RequirementView.model_validate(
        followup.requirements[0].model_dump() | {"sources": [requirement_source]}
    )
    pinned: ClarificationView = ClarificationView(
        run_id=uuid4(),
        history_id=uuid4(),
        questions=[question],
        requirements=[requirement],
    )
    original: str = pinned.model_dump_json()
    payload: ReviewInput = ReviewInput.model_validate_json(
        review_input(
            ReviewContext(uuid4(), pinned, [authentic], True, [], ()), "replace"
        ).model_dump_json()
    )
    assert payload.target_question.basis == "The candidate contradicts the unresolved cloud scope"
    assert payload.target_question.sources == [candidate_source]
    assert payload.target_question.sources[0].quote == "Cloud authentication is already selected"
    assert payload.target_question.sources[0].status == EvidenceStatus.UNVERIFIED
    assert (
        payload.target_question.sources[0].reason == "Candidate quote is absent from the fragment"
    )
    assert payload.requirements[0].sources == [requirement_source]
    assert payload.requirements[0].sources[0].quote == "Authentication applies to local"
    assert payload.source_fragments == [authentic]
    assert authentic.quote == "Authentication applies to local and cloud deployments."
    assert authentic.status == EvidenceStatus.VERIFIED
    assert (candidate_source.version_id, candidate_source.fragment_id) == (
        authentic.version_id,
        authentic.fragment_id,
    )
    assert pinned.model_dump_json() == original


def test_review_projection_keeps_the_latest_manual_rejection_reason() -> None:
    followup: ClarificationContext
    residual: ClarificationQuestion
    followup, residual = residual_context()
    rejection: RejectedAnswer = RejectedAnswer(
        operation_id=uuid4(),
        version=2,
        author_id=uuid4(),
        author="Архитектор",
        created_at=datetime.now(UTC),
        proposal_id=uuid4(),
        reason="Исключите удалённый доступ, оставьте только офис",
    )
    pinned: ClarificationView = ClarificationView(
        run_id=uuid4(),
        history_id=uuid4(),
        questions=[residual],
        requirements=list(followup.requirements),
    )
    review_context: ReviewContext = ReviewContext(uuid4(), pinned, [], True, [], (rejection,))
    payload: ReviewInput = review_input(review_context, "answer")
    assert payload.latest_review == rejection
    assert "Исключите удалённый доступ, оставьте только офис" in payload.model_dump_json()


def test_an_objection_cannot_authorize_acceptance_even_with_a_valid_owner_quote() -> None:
    proposal: AssumptionCandidate = candidate()
    proposal.intent = "objection"
    command: PrepareAssumption = PrepareAssumption(
        action="prepare_assumption",
        operation_id=uuid4(),
        expected_version=0,
        last_message_id=UUID(int=1),
        purpose="accept",
    )
    with pytest.raises(Conflict, match="assumption_support_missing"):
        validate_assumption(proposal, context("Иван проверит локальный пилот. Я против."), command)


def test_assumption_cannot_retain_a_nonexistent_question_on_acceptance() -> None:
    proposal: AssumptionCandidate = candidate()
    assert proposal.assumption is not None
    proposal.assumption = proposal.assumption.model_copy(
        update={
            "remainder": RetainedRemainder(
                kind="retain", question_id=uuid4(), expected_revision=1, text="What remains open?"
            )
        }
    )
    command: PrepareAssumption = PrepareAssumption(
        action="prepare_assumption",
        operation_id=uuid4(),
        expected_version=0,
        last_message_id=UUID(int=1),
        purpose="accept",
    )
    with pytest.raises(Conflict, match="assumption_support_missing"):
        validate_assumption(proposal, context("Иван проверит локальный пилот"), command)


def test_replacement_can_retain_only_an_offered_open_child_revision() -> None:
    followup: ClarificationContext
    child: ClarificationQuestion
    followup, child = residual_context()
    assert child.parent_question_id is not None
    parent: ClarificationQuestion = child.model_copy(
        update={"id": child.parent_question_id, "parent_question_id": None}
    )
    original: ReviewContext = context("Иван проверит локальный пилот")
    review: ReviewContext = replace(
        original,
        pinned=original.pinned.model_copy(
            update={"questions": [parent, child], "requirements": list(followup.requirements)}
        ),
    )
    command: PrepareAssumption = PrepareAssumption(
        action="prepare_assumption",
        operation_id=uuid4(),
        expected_version=0,
        last_message_id=UUID(int=1),
        purpose="replace",
    )
    proposal: AssumptionCandidate = candidate()
    assert proposal.assumption is not None
    retained: RetainedRemainder = RetainedRemainder(
        kind="retain", question_id=child.id, expected_revision=child.revision, text=child.text
    )
    proposal.assumption = proposal.assumption.model_copy(update={"remainder": retained})
    assert validate_assumption(proposal, review, command) == proposal
    proposal.assumption = proposal.assumption.model_copy(
        update={"remainder": retained.model_copy(update={"expected_revision": child.revision + 1})}
    )
    with pytest.raises(Conflict, match="assumption_support_missing"):
        validate_assumption(proposal, review, command)
    proposal.assumption = proposal.assumption.model_copy(
        update={"remainder": NewRemainder(kind="new", text=child.text)}
    )
    with pytest.raises(Conflict, match="assumption_support_missing"):
        validate_assumption(proposal, review, command)

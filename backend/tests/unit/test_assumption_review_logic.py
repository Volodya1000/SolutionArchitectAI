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
from solution_architect_ai.application.internal.agents.assumption_agent import AssumptionCandidate
from solution_architect_ai.application.internal.agents.clarification_agent import (
    ClarificationAgent,
    map_clarification_questions,
)
from solution_architect_ai.application.internal.architecture.initial.context import (
    first_context,
)
from solution_architect_ai.application.internal.architecture.serialization import model_payload
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.source_fingerprints import (
    fragment_fingerprints,
    requirement_fingerprint,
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
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AssumptionContent,
    PrepareAssumption,
    VerificationContent,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.messages import MessageRole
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
                id=uuid4(), role=MessageRole.USER, content=statement, position=0, incomplete=False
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
    )


@pytest.mark.parametrize(
    "statement", ["Да", "Ассистент назвал владельцем Ивана", "Пётр проверит локальный пилот"]
)
def test_model_cannot_supply_an_unquoted_owner_or_consent(statement: str) -> None:
    with pytest.raises(Conflict, match="assumption_support_missing"):
        candidate().grounded(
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
        proposal.grounded(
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
    )
    command: PrepareAssumption = PrepareAssumption(
        action="prepare_assumption",
        operation_id=uuid4(),
        expected_version=0,
        last_message_id=uuid4(),
        purpose="confirm",
    )
    with pytest.raises(Conflict, match="verification_evidence_missing"):
        proposal.grounded(context("Иван проверил локальный пилот"), command)
    assert (
        proposal.grounded(context("Иван проверил локальный пилот. Пилот успешен"), command)
        == proposal
    )
    with pytest.raises(Conflict, match="verification_evidence_missing"):
        proposal.grounded(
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

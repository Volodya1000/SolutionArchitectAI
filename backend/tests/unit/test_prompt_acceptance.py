import gzip
import json
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from backend.test_helpers.architecture_pin_boundaries import pinned_boundary_model
from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.saved_conflict_case import (
    conflict_budget,
    conflict_generator,
    saved_conflict_context,
)
from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.errors.proposal_errors import ProposalFailure
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.initial.validation import (
    selected_design,
    validate_design,
    validate_response,
)
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    check_resume,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    bind_clarification_selection,
    check_pending_result,
    check_row_outcomes,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    BoundOperationSelection,
    ClarificationSelection,
    ExternalResult,
    OperationResult,
    QuestionSelection,
    RowSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.clarification_review_models import (
    ClarificationReviewResult,
)
from solution_architect_ai.application.internal.models.design_routes import (
    Route,
    RoutedPacket,
    RoutedResponse,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.models.first_design_models import (
    DesignPacket,
    Exchange,
    FirstDesignQuestion,
    FirstDesignResponse,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    HISTORICAL,
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.prompts.first_design_prompt import first_messages
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
    ResumeRun,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.first_design import (
    DesignCall,
    DesignFlow,
    FirstDesign,
    FirstSelection,
    ProjectAssumption,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)

ROOT: Final = Path(__file__).parents[3] / "docs/technical/evidence/prompt-architecture"
PROFILE: Final = ModelProfile("test", StructuredMode.JSON_TEXT, 1048576, 16384, 512, 32768, False)
pytestmark: Final = pytest.mark.anyio


def recorded(key: str) -> str:
    return TypeAdapter(str).validate_python(
        json.loads(gzip.decompress((ROOT / "gemini.json.gz").read_bytes()))["records"][key]["text"]
    )


def context_for(name: str, *, previous: bool = False) -> ClarificationContext:
    cases: list[dict[str, object]] = json.loads((ROOT / "holdout.json").read_bytes())
    lines: list[str] = TypeAdapter(list[str]).validate_python(
        next(c["brd"] for c in cases if c["id"] == name)
    )
    fragments: tuple[DocumentFragment, ...] = tuple(
        DocumentFragment(UUID(int=i + 2), line, SourceLocator(LocatorKind.LINES, i, i))
        for i, line in enumerate(lines, 1)
    )
    body: str = "\n".join(lines)
    document: ParsedDocument = ParsedDocument(
        UUID(int=1), UUID(int=2), sha256(body.encode()).hexdigest(), "documents-v1", body, fragments
    )
    requirements: list[RequirementView] = [referenced_requirement(document, f) for f in fragments]
    builder: ClarificationContextBuilder = ClarificationContextBuilder()
    return builder.build_fragments(
        builder.build((document,), requirements, [], [], PROFILE).part.fragments,
        requirements,
        [],
        [],
        PROFILE,
        pipeline_versions=next(r for r in HISTORICAL if r.questions == "clarify-16").versions()
        if previous
        else current_extraction_pipeline_versions(),
    )


class Replay:
    def __init__(self, *answers: str) -> None:
        self.answers: list[str] = list(answers)

    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        return StructuredResponse(self.answers.pop(0), "stop")


def assessment(outcome: str, *ids: str) -> str:
    return json.dumps(
        {
            "checks": [
                {
                    "outcome": outcome,
                    "reason": "Technical acknowledgement alone has no business effect.",
                    "evidence_fragment_ids": ids,
                }
            ]
        }
    )


def confirmed(*ids: str) -> str:
    return json.dumps(
        {
            "status": "confirmed",
            "reason": "Incompatible deadlines for the same event",
            "evidence_fragment_ids": ids,
        }
    )


def resume(result: ClarificationReviewResult) -> None:
    view: ClarificationView = ClarificationView(
        run_id=uuid4(),
        history_id=uuid4(),
        questions=result.questions,
        conflict_assessments=result.assessments,
    )
    check_resume(
        view,
        ResumeRun(
            operation_id=uuid4(),
            question_revisions={q.id: q.revision for q in view.questions},
            source_versions=[
                SourceVersion(version_id=UUID(int=2), sha256=view.questions[0].sources[0].sha256)
            ],
        ),
    )


@pytest.mark.parametrize("previous", [False, True])
async def test_archive_after_review_and_resume(previous: bool) -> None:
    extra: list[str] = [] if previous else [assessment("architect", "f3:0:53", "f3:53:86")]
    model: Replay = Replay(
        recorded("ask_archive-H"),
        recorded("check_ask_archive1-H"),
        *extra,
        recorded("check_ask_archive0-H"),
        confirmed("f0", "f1"),
    )
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(conflict_generator(model))
    ).run(context_for("archive", previous=previous), conflict_budget())
    assert not model.answers
    dispute: ClarificationQuestion = result.questions[-1]
    assert dispute.mandatory_conflict
    assert dispute.blocks_completion
    assert [s.quote.split(" hours")[0][-2:] for s in dispute.sources] == ["48", "72"]
    with pytest.raises(ClarificationConflict, match="blocking_questions_open"):
        resume(result)
    dispute.status = "answered"
    dispute.mandatory_conflict_resolved = True
    if previous:
        assert len(result.questions) == 2
        assert result.questions[0].blocks_completion
        with pytest.raises(ClarificationConflict, match="blocking_questions_open"):
            resume(result)
    else:
        assert result.questions == [dispute]
        resume(result)


async def test_required_external_result_survives_review() -> None:
    model: Replay = Replay(recorded("ask_seed-bank-H"), recorded("check_ask_seed-bank0-H"))
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(conflict_generator(model))
    ).run(context_for("seed-bank"), conflict_budget())
    assert [(q.gap_key.split(":", 1)[1], q.blocks_completion) for q in result.questions] == [
        ("confirmation_of_external_registry_registration", True)
    ]


async def test_p04_actor_confirmation_is_separate_from_issue_and_duration() -> None:
    context: ClarificationContext = saved_conflict_context()
    original: ClarificationContext = ClarificationContextBuilder().build_fragments(
        context.part.fragments,
        list(context.requirements),
        [],
        [],
        PROFILE,
        pipeline_versions=next(r for r in HISTORICAL if r.questions == "clarify-18").versions(),
    )
    model: Replay = Replay(
        recorded("subject-H"),
        recorded("check_subject1-H"),
        recorded("check_subject0-H"),
        assessment("architect", "f3:41:111", "f9", "f10", "f11"),
        recorded("check_subject2-H"),
        confirmed("f11", "f19:0:100"),
    )
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(conflict_generator(model))
    ).run(original, conflict_budget())
    assert [(q.gap_key.split(":", 1)[1], q.blocks_completion) for q in result.questions] == [
        ("issue_confirmation_failure", True),
        ("reserve_duration_conflict", True),
    ]


def room_context() -> FirstDesignContext:
    manifest: str = TypeAdapter(str).validate_python(
        json.loads(gzip.decompress((ROOT / "gemini.json.gz").read_bytes()))["records"][
            "initial_retry-L"
        ]["messages"][1]["content"]
    )
    return design_context(manifest)


def design_context(manifest: str) -> FirstDesignContext:
    requirements: dict[str, dict[str, object]] = json.loads(manifest)["requirements"]
    model: ArchitectureModel = pinned_boundary_model(uuid4())
    assert model.analysis
    template: Requirement = model.requirements[0]
    items: list[Requirement] = []
    for facts in requirements.values():
        quotes: list[str] = TypeAdapter(list[str]).validate_python(facts["quotes"])
        text: str = "\n".join(quotes)
        items.append(
            replace(
                template,
                id=uuid4(),
                original_text=text,
                normalized_text=text,
                evidence=tuple(replace(template.evidence[0], id=uuid4(), quote=q) for q in quotes),
            )
        )
    return first_context(
        replace(
            model,
            requirements=tuple(items),
            analysis=replace(
                model.analysis,
                completed_at=datetime.now(UTC),
                sources=tuple(pin for item in items for pin in item.evidence),
                requirement_refs=tuple(EntityRevision(item.id, item.revision) for item in items),
            ),
        )
    )


def test_archived_schema_valid_design_is_not_a_valid_read() -> None:
    basis: FirstDesignContext = room_context()
    response: FirstDesignResponse = FirstDesignResponse.model_validate_json(
        recorded("initial_retry-L")
    )
    packet: DesignPacket | FirstDesignQuestion = response.result
    assert isinstance(packet, DesignPacket)
    validate_design(packet.design(), basis)
    auth, rooms, save = packet.exchanges
    with pytest.raises(EvidenceValidationFailure) as failure:
        validate_response(response, basis)
    assert failure.value.field_path == "auth_check"
    assert auth.invocation
    returned: Exchange = auth.model_copy(
        update={
            "source": auth.target,
            "target": auth.source,
            "invocation": auth.invocation.model_copy(update={"initiator": "target"}),
        }
    )
    with pytest.raises(EvidenceValidationFailure) as payload:
        validate_response(
            FirstDesignResponse(
                result=packet.model_copy(update={"exchanges": [returned, rooms, save]})
            ),
            basis,
        )
    assert payload.value.field_path == "auth_check"
    with pytest.raises(EvidenceValidationFailure) as reverse:
        validate_response(
            FirstDesignResponse(
                result=packet.model_copy(update={"exchanges": [rooms, auth, save]})
            ),
            basis,
        )
    assert reverse.value.field_path == "fetch_rooms"


async def test_correction_cannot_pass_the_archived_errors_or_drop_the_call() -> None:
    basis: FirstDesignContext = room_context()
    budget: ExecutionBudget = conflict_budget()
    budget.correction_retries = 1
    model: Replay = Replay(recorded("initial-L"), recorded("initial_retry-L"))
    with pytest.raises(StructuredGenerationFailure) as failure:
        await conflict_generator(model).generate(
            StructuredRequest(first_messages(basis), PROFILE, retain_last_response=True),
            FirstDesignResponse,
            budget,
            validator=partial(validate_response, context=basis),
        )
    assert failure.value.diagnostic
    assert "auth_check" in failure.value.diagnostic
    assert (budget.requests, budget.corrections) == (2, 1)


async def test_inconclusive_reassessment_preserves_business_blocker_and_budget() -> None:
    unknown: str = assessment("uncertain", "f1:0:124")
    model: Replay = Replay(recorded("ask_seed-bank-H"), unknown, unknown)
    budget: ExecutionBudget = conflict_budget()
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(conflict_generator(model))
    ).run(context_for("seed-bank"), budget)
    assert len(result.questions) == 1
    assert result.questions[0].blocks_completion
    assert budget.requests == 3


async def test_incomplete_table_scan_cannot_skip_the_other_operations() -> None:
    source: ClarificationContext = replace(saved_conflict_context(), profile=PROFILE)
    old: str = acceptance_event("receive", 28)
    budget: ExecutionBudget = conflict_budget()
    budget.correction_retries = 0
    with pytest.raises(StructuredGenerationFailure) as failure:
        await ClarificationAgent(conflict_generator(Replay(old))).clarify(source, budget)
    assert "conflicts" in str(failure.value.diagnostic)
    assert budget.requests == 1


def acceptance_event(event: str, number: int) -> str:
    return TypeAdapter(str).validate_python(
        next(
            e["text"] if event == "receive" else e["messages"][1]["content"]
            for e in json.loads(gzip.decompress((ROOT / "acceptance.json.gz").read_bytes()))[
                "events"
            ]
            if e["event"] == event and e["id"] == number
        )
    )


def test_pending_choice_requires_exact_coverage_and_its_own_question() -> None:
    context: ClarificationContext = saved_conflict_context()
    assert context.payload.review_rows == ["r6", "r7", "r8"]
    outcomes: list[dict[str, str | None]] = [
        {
            "requirement_id": key,
            "operation": action,
            "completion": result,
            "reason": reason,
            "status": "receipt_pending" if key == "r7" else "settled",
            "gap_key": "issue_confirmation_failure" if key == "r7" else None,
        }
        for key, action, result, reason in [
            ("r6", "Reserve", "Actor confirms", "Notification only"),
            ("r7", "Issue", "Recipient gets both IDs", "No receipt rule"),
            ("r8", "Cancel", "Release", "Repeat is idempotent"),
        ]
    ]
    selection: RowSelection = RowSelection.model_validate(
        {"outcomes": outcomes, **json.loads(recorded("subject-H"))}
    )
    check_row_outcomes(selection, context)
    selection.questions.pop(1)
    with pytest.raises(EvidenceValidationFailure, match="blocking question"):
        check_row_outcomes(selection, context)
    selection.outcomes[1] = selection.outcomes[0]
    with pytest.raises(EvidenceValidationFailure, match="exactly once"):
        check_row_outcomes(selection, context)


@pytest.mark.parametrize(("number", "field"), [(31, "participants"), (32, "fetch_lab_result_req")])
def test_original_bridge_responses_fail_for_different_reasons(number: int, field: str) -> None:
    basis: FirstDesignContext = design_context(acceptance_event("send", 31))
    response: FirstDesignResponse = FirstDesignResponse.model_validate_json(
        acceptance_event("receive", number)
    )
    with pytest.raises(EvidenceValidationFailure) as failure:
        validate_response(response, basis)
    assert failure.value.field_path == field


def routed_answer(*, bridge: bool) -> str:
    old: DesignPacket = DesignPacket.model_validate(
        json.loads(acceptance_event("receive", 31))["result"]
    )
    middle: list[str] = ["bridge"] if bridge else []
    routes: list[dict[str, object]] = []
    for exchange in old.exchanges:
        assert exchange.invocation
        routes.append(
            {
                **exchange.model_dump(include={"key", "name", "purpose", "refs", "data"}),
                "operation": exchange.access,
                "query_inputs": [],
                "call_path": [
                    "controller",
                    *middle,
                    "laboratory" if exchange.access == "read" else "journal",
                ],
                "invocation": exchange.invocation.model_dump(exclude={"initiator"}),
            }
        )
    return json.dumps(
        {
            "result": {
                **old.model_dump(exclude={"exchanges", "datasets", "constraints"}),
                "datasets": [{**d.model_dump(), "specified_fields": []} for d in old.datasets],
                "constraints": [
                    {"rule": rule, "observable_effect": "Контроллер проверяет условие"}
                    for rule in old.constraints
                ],
                "alternative": {"reason_no_compliant_option": "Нужен полный путь."},
                "routes": routes,
            }
        }
    )


async def test_corrected_path_keeps_read_and_write_distinct_after_unpack() -> None:
    basis: FirstDesignContext = design_context(acceptance_event("send", 31))
    budget: ExecutionBudget = conflict_budget()
    budget.correction_retries = 1
    model: Replay = Replay(routed_answer(bridge=False), routed_answer(bridge=True))
    response: RoutedResponse = await ArchitectureDesignAgent(
        conflict_generator(model)
    ).first_design(basis, PROFILE, budget)
    assert (budget.requests, budget.corrections) == (2, 1)
    design: FirstDesign | FirstDesignQuestion = response.unpack()
    assert isinstance(design, FirstDesign)
    assert [(call.key, call.caller, call.target) for call in design.calls] == [
        ("invoke_fetch", "controller", "bridge"),
        ("invoke_fetch_2", "bridge", "laboratory"),
        ("invoke_send", "controller", "bridge"),
        ("invoke_send_2", "bridge", "journal"),
    ]
    assert [(f.call, f.source, f.target, f.access, f.data) for f in design.flows] == [
        ("invoke_fetch", "bridge", "controller", "read", ("test_result",)),
        ("invoke_fetch_2", "laboratory", "bridge", "read", ("test_result",)),
        ("invoke_send", "controller", "bridge", "write", ("release_act",)),
        ("invoke_send_2", "bridge", "journal", "write", ("release_act",)),
    ]


def test_query_arguments_share_calls_across_two_intermediaries_and_push_has_no_return() -> None:
    route: Route = Route.model_validate(
        {
            "key": "lookup",
            "name": "Measurement",
            "purpose": "Check value",
            "refs": ["R1"],
            "call_path": ["user", "proxy", "relay", "sensor"],
            "operation": "read",
            "data": ["value"],
            "query_inputs": ["id"],
            "invocation": {"key": "ask", "name": "Lookup", "purpose": "Fetch", "refs": ["R1"]},
        }
    )
    calls: list[DesignCall] = []
    flows: list[DesignFlow] = []
    route.expand(calls, flows)
    route.model_copy(
        update={
            "operation": "push",
            "query_inputs": [],
            "call_path": ["sensor", "log"],
            "invocation": None,
            "key": "note",
        }
    ).expand(calls, flows)
    assert [(c.caller, c.target) for c in calls] == [
        ("user", "proxy"),
        ("proxy", "relay"),
        ("relay", "sensor"),
    ]
    assert [(f.source, f.target, f.call, f.data) for f in flows] == [
        ("user", "proxy", "ask", ("id",)),
        ("proxy", "user", "ask", ("value",)),
        ("proxy", "relay", "ask_2", ("id",)),
        ("relay", "proxy", "ask_2", ("value",)),
        ("relay", "sensor", "ask_3", ("id",)),
        ("sensor", "relay", "ask_3", ("value",)),
        ("sensor", "log", None, ("value",)),
    ]
    with pytest.raises(ValidationError, match="separate"):
        route.model_copy(update={"query_inputs": ["value"]})
    with pytest.raises(ValidationError, match="omit"):
        route.model_copy(update={"invocation": None})


async def test_wrong_returned_dataset_after_routing_still_fails_validation() -> None:
    basis: FirstDesignContext = design_context(acceptance_event("send", 31))
    invalid: str = routed_answer(bridge=True).replace(
        '"data": ["test_result"]', '"data": ["release_act"]'
    )
    budget: ExecutionBudget = conflict_budget()
    budget.correction_retries = 1
    model: Replay = Replay(routed_answer(bridge=False), invalid)
    with pytest.raises(StructuredGenerationFailure) as failure:
        await ArchitectureDesignAgent(conflict_generator(model)).first_design(
            basis, PROFILE, budget
        )
    assert "fetch_result" in str(failure.value.diagnostic)
    assert "release_act" in str(failure.value.diagnostic)
    assert (budget.requests, budget.corrections) == (2, 1)


def test_declared_fields_must_come_from_the_cited_requirement() -> None:
    basis: FirstDesignContext = design_context(acceptance_event("send", 31))
    source: str = routed_answer(bridge=True)
    forged: str = source.replace('"specified_fields": []', '"specified_fields": ["timestamp"]', 1)
    with pytest.raises(EvidenceValidationFailure) as failure:
        validate_response(RoutedResponse.model_validate_json(forged), basis)
    assert failure.value.field_path == "test_result"
    verified: RoutedResponse = RoutedResponse.model_validate_json(
        forged.replace("timestamp", "результат испытаний")
    )
    validate_response(verified, basis)
    design: FirstDesign | FirstDesignQuestion = verified.unpack()
    assert isinstance(design, FirstDesign)
    assert design.datasets[0].purpose.endswith("(результат испытаний)")


def test_receipt_is_not_an_answer_to_the_unknown_receipt_case() -> None:
    context: ClarificationContext = saved_conflict_context()
    original: ClarificationSelection = ClarificationSelection.model_validate_json(
        recorded("subject-H")
    )
    issue: QuestionSelection = original.questions[1]
    result: OperationResult = OperationResult(
        requirement_id="r7",
        operation="Issue",
        result_kind="recipient_gets_records",
        completion="Receipt of two identifiers",
        reason="The normal result is specified",
        pending_rule_ids=[],
        pending_question=None,
    )
    row: list[str] = ["f12", "f13", "f14"]
    rules: set[str] = set(context.source_aliases)
    with pytest.raises(EvidenceValidationFailure, match="contingency rule"):
        check_pending_result(result, row, rules)
    result.pending_question = issue
    check_pending_result(result, row, rules)
    result.pending_question = None
    result.pending_rule_ids = ["absent"]
    with pytest.raises(EvidenceValidationFailure, match="supplied rule IDs"):
        check_pending_result(result, row, rules)


def outcome_response(number: int) -> str:
    return TypeAdapter(str).validate_python(
        next(
            event["text"]
            for event in json.loads(gzip.decompress((ROOT / "outcomes.json.gz").read_bytes()))[
                "events"
            ]
            if event["event"] == "receive" and event["id"] == number
        )
    )


async def test_generated_row_issue_and_dispute_survive_the_recorded_reviews() -> None:
    model: Replay = Replay(*(outcome_response(i) for i in range(8, 13)))
    budget: ExecutionBudget = conflict_budget()
    budget.correction_retries = 2
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(conflict_generator(model))
    ).run(
        ClarificationContextBuilder().build_fragments(
            saved_conflict_context().part.fragments,
            list(saved_conflict_context().requirements),
            [],
            [],
            PROFILE,
            pipeline_versions=next(r for r in HISTORICAL if r.questions == "clarify-21").versions(),
        ),
        budget,
    )
    assert not model.answers
    assert (budget.requests, budget.corrections) == (5, 1)
    issue, conflict = result.questions
    assert issue.gap_key.endswith(":issue_registration_confirmation")
    assert issue.blocks_completion
    assert not issue.mandatory_conflict
    assert conflict.blocks_completion
    assert conflict.mandatory_conflict
    assert {source.quote.strip() for source in conflict.sources} == {
        "Резерв действует 24 часа \u0441 момента подтверждения.",
        "Если ноутбук не получен в течение 48 часов после подтверждения, склад автоматически снимает резерв.",
    }


def test_generated_route_keeps_actors_and_distinct_payloads() -> None:
    response: RoutedResponse = RoutedResponse.model_validate_json(outcome_response(7))
    validate_response(response, design_context(acceptance_event("send", 31)))
    design: FirstDesign | FirstDesignQuestion = response.unpack()
    assert isinstance(design, FirstDesign)
    assert [(f.source, f.target, f.data, f.access) for f in design.flows] == [
        ("bridge", "controller", ("test_result",), "read"),
        ("lab", "bridge", ("test_result",), "read"),
        ("controller", "bridge", ("release_act",), "write"),
        ("bridge", "journal", ("release_act",), "write"),
    ]


@pytest.mark.parametrize("number", [19, 20])
def test_wrapped_fields_do_not_authorize_an_unrelated_external_relay(number: int) -> None:
    response: RoutedResponse = RoutedResponse.model_validate_json(outcome_response(number))
    basis: FirstDesignContext = design_context(acceptance_event("send", 23))
    with pytest.raises(EvidenceValidationFailure) as failure:
        validate_response(response, basis)
    assert failure.value.field_path == "auth_system"
    assert "intermediary" in failure.value.feedback


@pytest.mark.parametrize(
    ("depends_on", "keep", "remaining"),
    [
        (
            ("submit_release_act", "inv_submit_act"),
            ("submit_release_act_2", "inv_submit_act_2"),
            ("submit_release_act_2", "inv_submit_act_2"),
        ),
        (
            ("get_test_result",),
            ("get_test_result_in", "inv_get_test"),
            ("get_test_result_in", "inv_get_test"),
        ),
        (
            ("get_test_result",),
            ("get_test_result_in_2", "inv_get_test_2"),
            ("get_test_result_in_2", "inv_get_test_2"),
        ),
        (("inv_get_test",), ("get_test_result_2", "inv_get_test_2"), ("inv_get_test_2",)),
        (
            ("get_test_result",),
            ("inv_get_test_2", "submit_release_act", "inv_submit_act"),
            ("inv_get_test_2",),
        ),
    ],
)
def test_partial_selection_cannot_detach_a_route_assumption(
    depends_on: tuple[str, ...], keep: tuple[str, ...], remaining: tuple[str, ...]
) -> None:
    packet: RoutedPacket = RoutedPacket.model_validate(json.loads(outcome_response(7))["result"])
    lookup, submit = packet.routes
    assumption: ProjectAssumption = ProjectAssumption(
        text="Path available",
        responsible="Owner",
        verify="Check",
        risk="Outage",
        mitigation="Wait",
        depends_on=depends_on,
    )
    packet = packet.model_copy(
        update={
            "assumptions": (assumption,),
            "routes": (lookup.model_copy(update={"query_inputs": ("release_act",)}), submit),
        }
    )
    design: FirstDesign = FirstDesign.model_validate_json(packet.design().model_dump_json())
    context: FirstDesignContext = design_context(acceptance_event("send", 31))
    shared: tuple[str, ...] = (
        design.system.key,
        "controller",
        "bridge",
        "lab",
        "journal",
        "release_act",
        "test_result",
    )
    choice: FirstSelection = FirstSelection(
        parent_id=uuid4(), review_digest="a" * 64, keep=shared + keep, edits=(), consent=(False,)
    )
    with pytest.raises(ProposalFailure, match="отклонённого допущения"):
        selected_design(design, choice, context)
    accepted: FirstDesign = selected_design(
        design, choice.model_copy(update={"consent": (True,)}), context
    )
    assert accepted.assumptions == (assumption.model_copy(update={"depends_on": remaining}),)
    independent: tuple[str, ...] = (
        ("get_test_result", "inv_get_test")
        if "submit_release_act" in depends_on
        else ("submit_release_act", "inv_submit_act")
    )
    other: FirstSelection = choice.model_copy(update={"keep": shared + independent})
    assert not selected_design(design, other, context).assumptions
    # No provenance map exists when loading an already normalized historical review.
    historical: FirstDesign = design.model_copy(update={"assumptions": (assumption,)})
    assert not selected_design(historical, choice, context).assumptions


def test_old_registration_paraphrase_is_not_a_bound_operation() -> None:
    with pytest.raises(ValidationError, match="result_kind"):
        ClarificationAgent.schema(saved_conflict_context()).model_validate_json(outcome_response(9))


def operation_context(result: str, rule: str) -> ClarificationContext:
    cells: tuple[DocumentFragment, ...] = tuple(
        DocumentFragment(
            UUID(int=i + 10),
            text,
            SourceLocator(LocatorKind.TABLE_CELL, i, i, path=f"/table/1/row/2/cell/{i}"),
        )
        for i, text in enumerate(("Передача", "Акт готов", result), 1)
    )
    fragments: tuple[DocumentFragment, ...] = (
        *cells,
        DocumentFragment(UUID(int=14), rule, SourceLocator(LocatorKind.PARAGRAPH, 4, 4)),
    )
    body: str = "\n".join(f.text for f in fragments)
    document: ParsedDocument = ParsedDocument(
        UUID(int=1), UUID(int=2), sha256(body.encode()).hexdigest(), "documents-v1", body, fragments
    )
    requirements: list[RequirementView] = [referenced_requirement(document, f) for f in fragments]
    row: RequirementView = RequirementView(
        id=uuid4(),
        category="functional",
        original_text="\n".join(f.text for f in cells),
        normalized_text="\n".join(f.text for f in cells),
        sources=[r.sources[0] for r in requirements[:3]],
    )
    builder: ClarificationContextBuilder = ClarificationContextBuilder()
    return builder.build_fragments(
        builder.build((document,), requirements, [], [], PROFILE).part.fragments,
        [row, requirements[3]],
        [],
        [],
        PROFILE,
        pipeline_versions=current_extraction_pipeline_versions(),
    )


def external_selection(*rules: str) -> BoundOperationSelection:
    return BoundOperationSelection.model_validate(
        {
            "conflicts": [],
            "questions": [],
            "outcomes": [
                {
                    "requirement_id": "r0",
                    "result_kind": "external_result",
                    "reason": "Внешний результат",
                    "external": {
                        "event_fragment_id": "f0",
                        "result_fragment_id": "f2",
                        "language": "ru",
                        "gap_key": "transfer",
                        "pending_rule_ids": list(rules),
                    },
                }
            ],
        }
    )


@pytest.mark.parametrize("result", ["Архив получает номер акта.", "Архив регистрирует акт."])
def test_pending_choice_quotes_only_the_selected_result(result: str) -> None:
    context: ClarificationContext = operation_context(result, "Шлюз принимает сообщения.")
    assert context.payload.review_rows == ["r0"]
    (question,) = bind_clarification_selection(external_selection(), context).questions
    assert question.blocking
    assert question.basis == result
    assert result.removesuffix(".") in question.text
    assert result.removesuffix(".") in question.dependent_decision
    assert [e.quote for e in question.evidence] == ["Передача", "Акт готов", result]
    with pytest.raises(EvidenceValidationFailure, match="separate contingency"):
        bind_clarification_selection(external_selection("f2"), context)
    invalid: BoundOperationSelection = external_selection()
    external: ExternalResult | None = invalid.outcomes[0].external
    assert external
    external.result_fragment_id = "f3"
    with pytest.raises(EvidenceValidationFailure, match="in this row"):
        bind_clarification_selection(invalid, context)


def test_separate_contingency_can_settle_external_outcome() -> None:
    context: ClarificationContext = operation_context(
        "Архив получает номер акта.", "Если получение неизвестно, передача откладывается."
    )
    assert not bind_clarification_selection(external_selection("f3"), context).questions


@pytest.mark.parametrize(
    ("kind", "result"),
    [
        ("lookup", "Оператор видит доступные даты."),
        ("notification", "После подтверждения передачи архив получает уведомление."),
    ],
)
def test_non_external_row_creates_no_pending_choice(kind: str, result: str) -> None:
    context: ClarificationContext = operation_context(result, "Формат не определён.")
    selection: BoundOperationSelection = BoundOperationSelection.model_validate(
        {
            "conflicts": [],
            "questions": [],
            "outcomes": [
                {"requirement_id": "r0", "result_kind": kind, "reason": result, "external": None}
            ],
        }
    )
    assert not bind_clarification_selection(selection, context).questions


async def test_missing_participant_cannot_be_repaired_by_unrelated_transit() -> None:
    basis: FirstDesignContext = design_context(acceptance_event("send", 23))
    disconnected: RoutedResponse = RoutedResponse.model_validate_json(outcome_response(18))
    with pytest.raises(EvidenceValidationFailure) as failure:
        validate_response(disconnected, basis)
    assert failure.value.field_path == "participants"
    assert "auth_system" in failure.value.feedback
    budget: ExecutionBudget = conflict_budget()
    budget.correction_retries = 2
    model: Replay = Replay(*(outcome_response(i) for i in (18, 19, 20)))
    with pytest.raises(StructuredGenerationFailure) as rejected:
        await ArchitectureDesignAgent(conflict_generator(model)).first_design(
            basis, PROFILE, budget
        )
    assert "auth_system" in str(rejected.value.diagnostic)
    assert (budget.requests, budget.corrections) == (3, 2)


def narrow_answer(number: int) -> str:
    return TypeAdapter(str).validate_python(
        next(
            event["text"]
            for event in json.loads(gzip.decompress((ROOT / "narrow.json.gz").read_bytes()))[
                "events"
            ]
            if event["event"] == "receive" and event["id"] == number
        )
    )


@pytest.mark.parametrize("historical", [True, False])
async def test_table_result_is_distinct_from_the_reviewers_interpretation(
    *, historical: bool
) -> None:
    source: ClarificationContext = saved_conflict_context()
    context: ClarificationContext = ClarificationContextBuilder().build_fragments(
        source.part.fragments,
        list(source.requirements),
        [],
        [],
        PROFILE,
        pipeline_versions=next(r for r in HISTORICAL if r.questions == "clarify-23").versions()
        if historical
        else current_extraction_pipeline_versions(),
    )
    replay: Replay = Replay(*(narrow_answer(i) for i in range(8, 14)))
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(conflict_generator(replay))
    ).run(context, conflict_budget())
    assert not replay.answers
    issue, conflict = result.questions
    assert issue.blocks_completion
    assert not issue.mandatory_conflict
    assert conflict.blocks_completion
    assert conflict.mandatory_conflict
    assert {"24", "48"} <= set(conflict.text.split())
    outcome: str = "Склад получает номер заявки и инвентарный номер."
    assert outcome[:-1] in issue.text
    assert outcome[:-1] in issue.dependent_decision
    assert {s.quote for s in issue.sources} == {
        "Выдача",
        "Сотрудник предъявил номер заявки",
        outcome,
    }
    if historical:
        assert "фиксации данных" in issue.basis
    else:
        assert issue.basis == outcome


async def test_separate_operations_after_both_recorded_repairs() -> None:
    budget: ExecutionBudget = conflict_budget()
    budget.correction_retries = 2
    replay: Replay = Replay(*(narrow_answer(i) for i in range(1, 4)))
    response: RoutedResponse = await ArchitectureDesignAgent(
        conflict_generator(replay)
    ).first_design(design_context(acceptance_event("send", 23)), PROFILE, budget)
    assert (budget.requests, budget.corrections) == (3, 2)
    design: FirstDesign | FirstDesignQuestion = response.unpack()
    assert isinstance(design, FirstDesign)
    assert [(f.source, f.target, f.access, f.data) for f in design.flows] == [
        ("booking_service", "employee", "read", ("auth_result",)),
        ("auth_system", "booking_service", "read", ("auth_result",)),
        ("booking_service", "employee", "read", ("room_info",)),
        ("room_directory", "booking_service", "read", ("room_info",)),
        ("employee", "booking_service", "write", ("booking_record",)),
        ("booking_service", "booking_db", "write", ("booking_record",)),
    ]
    assert {d.key: d.storage for d in design.datasets} == {
        "room_info": None,
        "auth_result": None,
        "booking_record": "booking_db",
    }


async def test_free_paraphrase_cannot_redefine_the_bound_result_before_review() -> None:
    context: ClarificationContext = operation_context(
        "Архив регистрирует акт.", "Шлюз принимает сообщения для архива."
    )
    model: Replay = Replay(narrow_answer(16))
    questions: list[ClarificationQuestion] = await ClarificationAgent(
        conflict_generator(model)
    ).clarify(context, conflict_budget())
    (question,) = questions
    assert question.basis == "Архив регистрирует акт."
    assert "Архив регистрирует акт" in question.text
    assert [s.quote for s in question.sources] == [
        "Передача",
        "Акт готов",
        "Архив регистрирует акт.",
    ]


def test_bound_result_does_not_hide_independent_choices_on_the_same_row() -> None:
    context: ClarificationContext = operation_context(
        "Архив регистрирует акт.", "Шлюз принимает сообщения для архива."
    )
    selection: BoundOperationSelection = BoundOperationSelection.model_validate_json(
        narrow_answer(16)
    )
    selection.questions.append(
        QuestionSelection(
            gap_key="permitted_sender",
            text="Кто вправе передать акт?",
            basis="Акт готов",
            dependent_decision="Ограничить круг отправителей",
            blocking=True,
            subject_fragment_ids=["f0", "f1", "f2"],
        )
    )
    assert [q.gap_key for q in bind_clarification_selection(selection, context).questions] == [
        "archive_registration_gap",
        "permitted_sender",
    ]

import gzip
import json
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel, TypeAdapter

from backend.test_helpers.architecture_pin_boundaries import pinned_boundary_model
from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.saved_conflict_case import (
    conflict_budget,
    conflict_generator,
    saved_conflict_context,
)
from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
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
    validate_design,
    validate_response,
)
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    check_resume,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.clarification_review_models import (
    ClarificationReviewResult,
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
    ).run(replace(saved_conflict_context(), profile=PROFILE), conflict_budget())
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
        await ArchitectureDesignAgent(conflict_generator(model)).first_design(
            basis, PROFILE, budget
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

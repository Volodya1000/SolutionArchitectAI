from dataclasses import dataclass, replace
from hashlib import sha256
from uuid import UUID, uuid4

import pytest

from backend.test_helpers.clarification_models import referenced_requirement
from solution_architect_ai.application.errors.extraction_retry_errors import ExtractionRetryConflict
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
    QuestionCandidate,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.evidence_recovery import (
    ClarificationEvidenceFailure,
    evidence_failure_record,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_source_correction import (
    correct_question_source,
)
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    SourceCorrection,
)
from solution_architect_ai.application.models.inbound.extraction_retry_models import ExtractionRetry
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    CorrectedQuestionStep,
    EvidenceFailureRecord,
)
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)
from solution_architect_ai.persistence.extractions.extraction_retry_store import retry_digest


@dataclass(frozen=True)
class CorrectionCase:
    context: ClarificationContext
    failure: EvidenceFailureRecord
    command: SourceCorrection
    actor: ActorContext


@pytest.fixture(name="correction_case")
def correction_case_fixture() -> CorrectionCase:
    first: DocumentFragment = DocumentFragment(
        uuid4(), "Retain the reporting window.", SourceLocator(LocatorKind.LINES, 1, 1)
    )
    second: DocumentFragment = DocumentFragment(
        uuid4(), "Resume only after validation.", SourceLocator(LocatorKind.LINES, 2, 2)
    )
    document: ParsedDocument = ParsedDocument(
        uuid4(), uuid4(), "a" * 64, "test", first.text + second.text, (first, second)
    )
    context: ClarificationContext = ClarificationContextBuilder().build(
        (document,),
        [referenced_requirement(document, first)],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 64000, 4096),
    )
    payload: ClarificationSet = ClarificationSet.model_validate(
        {
            "questions": [
                {
                    "gap_key": "failure",
                    "text": "How to resume?",
                    "basis": "Missing policy",
                    "dependent_decision": "Resume policy",
                    "blocking": True,
                    "requirement_ids": ["r0"],
                    "evidence": [{"fragment_id": str(first.fragment_id), "quote": second.text}],
                }
            ]
        }
    )
    failure: EvidenceFailureRecord | None = evidence_failure_record(
        ClarificationEvidenceFailure(payload, "questions.0.evidence.0: quote_not_in_context"),
        context,
        "step-key",
        4,
    )
    assert failure is not None
    assert failure.view.source.fragment_id == str(first.fragment_id)
    assert [source.fragment_id for source in failure.view.matching_sources] == [
        str(second.fragment_id)
    ]
    return CorrectionCase(
        context,
        failure,
        SourceCorrection(
            failure_id=failure.view.id,
            fragment_id=str(second.fragment_id),
            reason="Checked original lines",
        ),
        ActorContext.local(uuid4()),
    )


def test_correction_preserves_quote_failed_payload_and_unreviewed_meaning(
    correction_case: CorrectionCase,
) -> None:
    case: CorrectionCase = correction_case
    previous: str = case.failure.payload_json
    result: CorrectedQuestionStep = correct_question_source(
        case.failure, case.command, case.context, case.actor
    )
    assert len(result.result.questions) == 1
    assert result.result.questions[0].status == "open"
    assert result.result.questions[0].sources == case.failure.view.matching_sources
    assert result.result.questions[0].sources[0].quote == "Resume only after validation."
    assert result.audit.previous_source == case.failure.view.source
    assert result.audit.actor_id == case.actor.id
    assert result.audit.reason == "Checked original lines"
    assert case.failure.payload_json == previous
    assert case.context.requirements[0].status == "needs_review"


@pytest.mark.parametrize("changed_identity", ["file_id", "version_id", "sha256"])
def test_correction_rejects_changed_source_identity(
    correction_case: CorrectionCase, changed_identity: str
) -> None:
    case: CorrectionCase = correction_case

    def changed(fragment: ContextFragment) -> ContextFragment:
        if changed_identity == "file_id":
            return replace(fragment, file_id=uuid4())
        if changed_identity == "version_id":
            return replace(fragment, version_id=uuid4())
        return replace(fragment, sha256="b" * 64)

    fragments: tuple[ContextFragment, ...] = tuple(
        changed(fragment) for fragment in case.context.part.fragments
    )
    context: ClarificationContext = replace(
        case.context, part=replace(case.context.part, fragments=fragments)
    )
    with pytest.raises(ExtractionRetryConflict, match="source_correction_invalid"):
        correct_question_source(case.failure, case.command, context, case.actor)


def test_correction_rejects_missing_source_or_arbitrary_target(
    correction_case: CorrectionCase,
) -> None:
    case: CorrectionCase = correction_case
    with pytest.raises(ExtractionRetryConflict, match="source_correction_invalid"):
        correct_question_source(
            case.failure,
            case.command,
            replace(case.context, part=replace(case.context.part, fragments=())),
            case.actor,
        )
    with pytest.raises(ExtractionRetryConflict, match="source_correction_invalid"):
        correct_question_source(
            case.failure,
            SourceCorrection(
                failure_id=case.failure.view.id,
                fragment_id=str(uuid4()),
                reason="Same text elsewhere",
            ),
            case.context,
            case.actor,
        )


def test_retry_digest_preserves_receipts_created_before_optional_correction_field() -> None:
    run_id: UUID = UUID("00000000-0000-4000-8000-000000000001")
    operation_id: UUID = UUID("00000000-0000-4000-8000-000000000002")
    legacy: str = f'{run_id}:{{"operation_id":"{operation_id}","expected_requests":7}}'
    assert (
        retry_digest(run_id, ExtractionRetry(operation_id=operation_id, expected_requests=7))
        == sha256(legacy.encode()).hexdigest()
    )


def test_correction_revalidates_other_evidence_in_the_same_response(
    correction_case: CorrectionCase,
) -> None:
    case: CorrectionCase = correction_case
    payload: ClarificationSet = ClarificationSet.model_validate_json(case.failure.payload_json)
    candidate: QuestionCandidate = payload.questions[0]
    invalid: ClarificationSet = ClarificationSet(
        questions=[
            QuestionCandidate.model_validate(
                {
                    **candidate.model_dump(),
                    "evidence": [
                        *candidate.evidence,
                        Evidence(fragment_id="unknown", quote="Not in the document"),
                    ],
                }
            )
        ]
    )
    failure: EvidenceFailureRecord = EvidenceFailureRecord.model_validate(
        {**case.failure.model_dump(), "payload_json": invalid.model_dump_json()}
    )
    with pytest.raises(ExtractionRetryConflict, match="source_correction_invalid"):
        correct_question_source(failure, case.command, case.context, case.actor)


def test_glued_quote_has_no_permitted_manual_binding(correction_case: CorrectionCase) -> None:
    case: CorrectionCase = correction_case
    payload: ClarificationSet = ClarificationSet.model_validate_json(case.failure.payload_json)
    candidate: QuestionCandidate = payload.questions[0]
    glued: ClarificationSet = ClarificationSet(
        questions=[
            QuestionCandidate.model_validate(
                {
                    **candidate.model_dump(),
                    "evidence": [
                        Evidence(
                            fragment_id=case.failure.view.source.fragment_id,
                            quote="Retain the reporting window. Resume only after validation.",
                        )
                    ],
                }
            )
        ]
    )
    failure: EvidenceFailureRecord | None = evidence_failure_record(
        ClarificationEvidenceFailure(glued, "questions.0.evidence.0: quote_not_in_context"),
        case.context,
        "step-key",
        4,
    )
    assert failure is not None
    assert failure.view.source.status == "unverified"
    assert failure.view.matching_sources == []


def test_unknown_requirement_reference_is_preserved_without_inventing_a_source(
    correction_case: CorrectionCase,
) -> None:
    case: CorrectionCase = correction_case
    payload: ClarificationSet = ClarificationSet.model_validate_json(case.failure.payload_json)
    failure: EvidenceFailureRecord | None = evidence_failure_record(
        ClarificationEvidenceFailure(
            payload, "questions.0.requirement_ids: unknown dependent requirement"
        ),
        case.context,
        "step-key",
        7,
    )
    assert failure is not None
    assert failure.view.reason == "invalid_requirement_reference"
    assert failure.view.source.version_id is None
    assert failure.view.source.quote == ""
    assert failure.view.matching_sources == []
    assert failure.payload_json == payload.model_dump_json()

import re
from uuid import uuid4

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.validation.clarification_validation import (
    resolve_evidence,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureReason,
    EvidenceFailureView,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    EvidenceFailureRecord,
)
from solution_architect_ai.domain.requirements import EvidenceStatus


class ClarificationEvidenceFailure(StructuredGenerationFailure):
    def __init__(self, payload: ClarificationSet, diagnostic: str | None) -> None:
        super().__init__(StructuredErrorCode.EVIDENCE_INVALID, diagnostic=diagnostic)
        self.payload: ClarificationSet = payload


def unavailable_evidence_source(diagnostic: str | None) -> SourceRef:
    return SourceRef(
        file_id=None,
        version_id=None,
        sha256=None,
        fragment_id="",
        locator=None,
        quote="",
        status=EvidenceStatus.UNVERIFIED,
        reason=diagnostic,
    )


def evidence_failure_record(
    error: ClarificationEvidenceFailure,
    context: ClarificationContext,
    step_key: str,
    requests: int,
) -> EvidenceFailureRecord | None:
    location: re.Match[str] | None = re.match(
        r"questions\.(\d+)\.evidence\.(\d+):", error.diagnostic or ""
    )
    if location is None:
        return EvidenceFailureRecord(
            view=EvidenceFailureView(
                id=uuid4(),
                requests=requests,
                matching_sources=[],
                reason=EvidenceFailureReason.INVALID_REQUIREMENT_REFERENCE
                if "requirement_ids" in (error.diagnostic or "")
                else EvidenceFailureReason.INVALID_EVIDENCE,
                source=unavailable_evidence_source(error.diagnostic),
            ),
            step_key=step_key,
            payload_json=error.payload.model_dump_json(),
            question_index=-1,
            evidence_index=-1,
            diagnostic=error.diagnostic or "evidence_invalid",
        )
    question_index: int = int(location[1])
    evidence_index: int = int(location[2])
    evidence: Evidence = error.payload.questions[question_index].evidence[evidence_index]
    source: SourceRef = verify_evidence(resolve_evidence(evidence, context), context.part)
    return EvidenceFailureRecord(
        view=EvidenceFailureView(
            id=uuid4(),
            source=source,
            matching_sources=matching_evidence_sources(source, context.part),
            requests=requests,
        ),
        step_key=step_key,
        payload_json=error.payload.model_dump_json(),
        question_index=question_index,
        evidence_index=evidence_index,
        diagnostic=error.diagnostic or "evidence_invalid",
    )


def matching_evidence_sources(source: SourceRef, context: ContextPart) -> list[SourceRef]:
    if not source.quote.strip():
        return []
    matches: dict[str, SourceRef] = {}
    fragment: ContextFragment
    for fragment in context.fragments:
        if (source.file_id, source.version_id, source.sha256) == (
            fragment.file_id,
            fragment.version_id,
            fragment.sha256,
        ) and source.quote in fragment.text:
            matches[str(fragment.fragment_id)] = verify_evidence(
                Evidence(fragment_id=str(fragment.fragment_id), quote=source.quote), context
            )
    return list(matches.values())

import json
from dataclasses import asdict, replace
from hashlib import sha256
from uuid import UUID, uuid4

from pydantic import BaseModel

from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.evidence_recovery import (
    ClarificationEvidenceFailure,
    evidence_failure_record,
    unavailable_evidence_source,
)
from solution_architect_ai.application.internal.prompts.correction import CORRECTION_HASH
from solution_architect_ai.application.internal.prompts.structured_prompt import render_messages
from solution_architect_ai.application.internal.validation.evidence import reverify_source
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureReason,
    EvidenceFailureStage,
    EvidenceFailureView,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.clarification_step_models import (
    ClarificationStepResult,
)
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    EvidenceFailureRecord,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    Renderer,
    StructuredRequest,
)
from solution_architect_ai.application.protocols.outbound.clarification_protocols import (
    ClarificationStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.requirements import EvidenceStatus


def validate_cached_questions(
    questions: list[ClarificationQuestion], context: ClarificationContext
) -> None:
    identifiers: set[UUID] = {item.id for item in context.requirements}
    source_context: ContextPart = replace(
        context.part,
        fragments=restore_contiguous_fragments(context.all_fragments or context.part.fragments),
    )
    question: ClarificationQuestion
    for question in questions:
        validate_cached_question(question, identifiers, source_context, context.history)


def restore_contiguous_fragments(
    fragments: tuple[ContextFragment, ...],
) -> tuple[ContextFragment, ...]:
    # Keep every identity field in the grouping key. Equal text in a different
    # fragment/version/locator must never supply missing source content.
    groups: dict[ContextFragment, set[tuple[int, str]]] = {}
    fragment: ContextFragment
    for fragment in fragments:
        identity: ContextFragment = replace(fragment, text="", offset=0)
        groups.setdefault(identity, set()).add((fragment.offset, fragment.text))
    return tuple(
        fragment
        for identity, chunks in groups.items()
        for fragment in join_contiguous_chunks(identity, chunks)
    )


def join_contiguous_chunks(
    identity: ContextFragment, chunks: set[tuple[int, str]]
) -> list[ContextFragment]:
    restored: list[ContextFragment] = []
    current: ContextFragment | None = None
    offset: int
    text: str
    for offset, text in sorted(chunks):
        if current is not None and offset == current.offset + len(current.text):
            current = replace(current, text=current.text + text)
        else:
            if current is not None:
                restored.append(current)
            current = replace(identity, text=text, offset=offset)
    if current is not None:
        restored.append(current)
    return restored


def validate_cached_question(
    question: ClarificationQuestion,
    identifiers: set[UUID],
    source_context: ContextPart,
    history: tuple[ClarificationQuestion, ...],
) -> None:
    if not set(question.requirement_ids) <= identifiers:
        raise StoredExtractionCorrupt("stored_extraction_corrupt")
    if not cached_status_matches(question, history):
        raise StoredExtractionCorrupt("stored_extraction_corrupt")
    if any(not cached_source_matches(source, source_context) for source in question.sources):
        raise StoredExtractionCorrupt("stored_extraction_corrupt")


def cached_status_matches(
    question: ClarificationQuestion, history: tuple[ClarificationQuestion, ...]
) -> bool:
    return question.status == "open" or any(
        (item.id, item.revision, item.status) == (question.id, question.revision, question.status)
        for item in history
    )


def cached_source_matches(source: SourceRef, source_context: ContextPart) -> bool:
    return source.status == EvidenceStatus.VERIFIED and source == reverify_source(
        source, source_context
    )


class ClarificationReviewCache:
    def __init__(self, run_id: UUID, store_context: StoreContext[ClarificationStore]) -> None:
        self.run_id: UUID = run_id
        self.store_context: StoreContext[ClarificationStore] = store_context

    @staticmethod
    def key(
        context: ClarificationContext,
        request: StructuredRequest,
        schema: type[BaseModel],
        subject: BaseModel | None = None,
    ) -> str:
        payload: dict[str, object] = {
            "contract": "clarification-review-step-1",
            "messages": [
                asdict(item)
                for item in render_messages(request, schema, include_native_schema=True)
            ],
            "profile": asdict(request.profile),
            "sources": dict(context.source_aliases),
            "requirements": dict(context.requirement_aliases),
            "fragments": [
                asdict(item) for item in (context.all_fragments or context.part.fragments)
            ],
            "history": [item.model_dump(mode="json") for item in context.history],
            "requirement_state": [item.model_dump(mode="json") for item in context.requirements],
            "decisions": [item.model_dump(mode="json") for item in context.decisions],
            "subject": subject.model_dump(mode="json") if subject is not None else None,
        }
        if request.renderer != Renderer.LEGACY:
            payload["renderer"] = request.renderer
            payload["correction"] = CORRECTION_HASH
            payload["pipeline"] = (
                context.pipeline_versions.model_dump() if context.pipeline_versions else None
            )
        return sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()

    async def load(self, key: str) -> ClarificationStepResult | None:
        store: ClarificationStore
        async with self.store_context.open() as store:
            return await store.get_review_step(self.run_id, key)

    async def save_failure(
        self,
        error: ClarificationEvidenceFailure,
        context: ClarificationContext,
        key: str,
        requests: int,
    ) -> None:
        record: EvidenceFailureRecord | None = evidence_failure_record(
            error, context, key, requests
        )
        if record is not None:
            store: ClarificationStore
            async with self.store_context.open() as store:
                await store.save_evidence_failure(self.run_id, record)

    async def save_review_failure(
        self,
        error: StructuredGenerationFailure,
        key: str,
        requests: int,
        stage: EvidenceFailureStage,
    ) -> None:
        if error.reason != StructuredErrorCode.EVIDENCE_INVALID:
            return
        record: EvidenceFailureRecord = EvidenceFailureRecord(
            view=EvidenceFailureView(
                id=uuid4(),
                source=error.source or unavailable_evidence_source(error.diagnostic),
                reason=EvidenceFailureReason.QUOTE_NOT_IN_CONTEXT
                if error.source is not None
                else EvidenceFailureReason.INVALID_EVIDENCE,
                matching_sources=[],
                requests=requests,
                stage=stage,
            ),
            step_key=key,
            payload_json=error.payload_json or "",
            question_index=-1,
            evidence_index=-1,
            diagnostic=error.diagnostic or "evidence_invalid",
        )
        store: ClarificationStore
        async with self.store_context.open() as store:
            await store.save_evidence_failure(self.run_id, record)

    async def save(self, key: str, result: ClarificationStepResult) -> ClarificationStepResult:
        store: ClarificationStore
        async with self.store_context.open() as store:
            await store.save_review_step(self.run_id, key, result)
            saved: ClarificationStepResult | None = await store.get_review_step(self.run_id, key)
            if saved is None:
                raise StoredExtractionCorrupt("stored_extraction_corrupt")
            return saved

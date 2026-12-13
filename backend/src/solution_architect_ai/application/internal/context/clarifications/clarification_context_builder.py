from types import MappingProxyType
from uuid import UUID

from solution_architect_ai.application.internal.context.clarifications.clarification_sources import (
    canonical_fragments,
    source_pins_match,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    CandidateQuoteReference,
    ClarificationContext,
    ClarificationPayload,
    ContextCoverage,
    ContextSource,
    DecisionHistoryContext,
    HistoricalSourceContext,
    QuestionHistoryContext,
    RequirementContext,
    RequirementEvidenceContext,
)
from solution_architect_ai.application.internal.prompts.revisions import clarification_revision
from solution_architect_ai.application.internal.validation.markdown_structure import (
    separator_fragment_ids,
    table_header,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.requirements import EvidenceStatus


def clarification_payload_json(
    payload: ClarificationPayload, versions: ExtractionPipelineVersions | None
) -> str:
    if versions is not None and versions.clarification_prompt_version == "clarify-5":
        return payload.model_dump_json()
    # References replace only verified exact substrings of supplied text.
    # Unverified candidate claims remain literal, visibly distinct from source.
    rendered: ClarificationPayload = payload.model_copy(deep=True)
    texts: dict[str, str] = {item.fragment_id: item.text for item in payload.fragments}
    requirement: RequirementContext
    evidence: RequirementEvidenceContext
    for requirement in rendered.requirements:
        for evidence in requirement.evidence:
            if evidence.status != EvidenceStatus.VERIFIED or not isinstance(
                evidence.candidate_quote, str
            ):
                continue
            text: str = texts.get(evidence.fragment_id, "")
            start: int = text.find(evidence.candidate_quote)
            if evidence.candidate_quote and start >= 0:
                reference: CandidateQuoteReference = CandidateQuoteReference(
                    fragment_id=evidence.fragment_id,
                    start=start,
                    end=start + len(evidence.candidate_quote),
                )
                if len(reference.model_dump_json()) < len(evidence.candidate_quote):
                    evidence.candidate_quote = reference
    return rendered.model_dump_json(
        exclude={
            "requirements": {
                index: {"original_text"}
                for index, item in enumerate(payload.requirements)
                if item.original_text == item.normalized_text
            }
        }
    )


def requirement_evidence(
    source: SourceRef, source_keys: dict[str, str], fragments: tuple[ContextFragment, ...]
) -> RequirementEvidenceContext:
    available: bool = any(source_pins_match(source, fragment) for fragment in fragments)
    verified: bool = (
        available
        and bool(source.quote)
        and any(
            source_pins_match(source, fragment) and source.quote in fragment.text
            for fragment in fragments
        )
    )
    reason: str | None = source.reason
    if not verified:
        reason = "quote_not_in_context" if available else "source_not_verified_in_context"
    return RequirementEvidenceContext(
        fragment_id=source_keys.get(source.fragment_id, source.fragment_id),
        candidate_quote=source.quote,
        status=source.status if verified else EvidenceStatus.UNVERIFIED,
        reason=reason,
        source_available=available,
    )


class ClarificationContextBuilder:
    def build(
        self,
        documents: tuple[ParsedDocument, ...],
        requirements: list[RequirementView],
        history: list[ClarificationQuestion],
        decisions: list[DecisionResult],
        profile: ModelProfile,
    ) -> ClarificationContext:
        fragments: tuple[ContextFragment, ...] = tuple(
            ContextFragment(
                document.file_id,
                document.version_id,
                document.sha256,
                fragment.fragment_id,
                fragment.locator,
                fragment.text,
                0,
                len(fragment.text),
                table_header(document, fragment),
            )
            for document in documents
            for separator_ids in (separator_fragment_ids(document),)
            for fragment in document.fragments
            if str(fragment.fragment_id) not in separator_ids
        )
        return self.build_fragments(fragments, requirements, history, decisions, profile)

    def build_fragments(
        self,
        fragments: tuple[ContextFragment, ...],
        requirements: list[RequirementView],
        history: list[ClarificationQuestion],
        decisions: list[DecisionResult],
        profile: ModelProfile,
        *,
        pipeline_versions: ExtractionPipelineVersions | None = None,
    ) -> ClarificationContext:
        fragments = canonical_fragments(fragments)
        source_aliases: dict[str, str] = {
            f"f{index}": str(fragment.fragment_id) for index, fragment in enumerate(fragments)
        }
        requirement_aliases: dict[str, str] = {
            f"r{index}": str(requirement.id) for index, requirement in enumerate(requirements)
        }
        source_keys: dict[str, str] = {
            identifier: alias for alias, identifier in source_aliases.items()
        }
        requirement_keys: dict[str, str] = {
            identifier: alias for alias, identifier in requirement_aliases.items()
        }
        file_ids: set[UUID] = {fragment.file_id for fragment in fragments}
        history = [
            question
            for question in history
            if any(source.file_id in file_ids for source in question.sources)
        ]
        history_ids: set[UUID] = {question.id for question in history}
        decisions = [decision for decision in decisions if decision.question_id in history_ids]
        payload: ClarificationPayload = ClarificationPayload(
            fragments=[
                ContextSource(
                    fragment_id=source_keys[str(fragment.fragment_id)],
                    text=fragment.text,
                    table_header=fragment.table_header,
                )
                for fragment in fragments
            ],
            requirements=[
                RequirementContext(
                    id=requirement_keys[str(requirement.id)],
                    category=requirement.category,
                    original_text=requirement.original_text,
                    normalized_text=requirement.normalized_text,
                    fragment_ids=[
                        source_keys[source.fragment_id]
                        for source in requirement.sources
                        if source.fragment_id in source_keys
                    ],
                    evidence=[
                        requirement_evidence(source, source_keys, fragments)
                        for source in requirement.sources
                    ],
                )
                for requirement in requirements
            ],
            history=[
                QuestionHistoryContext(
                    id=question.id,
                    gap_key=question.gap_key,
                    revision=question.revision,
                    text=question.text,
                    basis=question.basis,
                    status=question.status,
                    requirement_ids=question.requirement_ids,
                    sources=[
                        HistoricalSourceContext(
                            fragment_id=source.fragment_id,
                            version_id=source.version_id,
                            quote=source.quote,
                            status=source.status,
                            reason=source.reason,
                        )
                        for source in question.sources
                    ],
                )
                for question in history
            ],
            decisions=[DecisionHistoryContext.from_decision(decision) for decision in decisions],
            coverage=ContextCoverage(
                selected_versions=sorted({fragment.version_id for fragment in fragments}, key=str)
            ),
        )
        messages: tuple[StructuredMessage, ...] = (
            StructuredMessage(
                MessageRole.SYSTEM,
                clarification_revision(
                    pipeline_versions.clarification_prompt_version if pipeline_versions else None
                ).text,
            ),
            StructuredMessage(
                MessageRole.USER, clarification_payload_json(payload, pipeline_versions)
            ),
        )
        return ClarificationContext(
            ContextPart("clarification", fragments, messages, 0),
            frozenset(str(requirement.id) for requirement in requirements),
            tuple(history),
            profile,
            MappingProxyType(source_aliases),
            MappingProxyType(requirement_aliases),
            tuple(requirements),
            payload,
            decisions=tuple(decisions),
            pipeline_versions=pipeline_versions,
        )

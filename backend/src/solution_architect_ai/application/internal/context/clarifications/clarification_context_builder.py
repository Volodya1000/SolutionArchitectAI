from types import MappingProxyType
from uuid import UUID

from solution_architect_ai.application.internal.context.clarifications.clarification_sources import (
    canonical_fragments,
    source_pins_match,
)
from solution_architect_ai.application.internal.context.clarifications.selected_requirement_evidence import (
    has_complete_verbatim_context,
    project_selected_evidence,
)
from solution_architect_ai.application.internal.context.clarifications.source_labels import (
    source_location,
)
from solution_architect_ai.application.internal.context.clarifications.source_payload import (
    compact_source_exclusions,
    requirement_payload_exclusions,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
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
from solution_architect_ai.application.internal.prompts.revisions import (
    QuestionFormat,
    questions_contract,
)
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
from solution_architect_ai.application.models.outbound.structured_models import (
    Renderer,
    StructuredMessage,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.requirements import EvidenceStatus


def grouped_row(requirement: RequirementView) -> bool:
    # Use the parser's row identity. A three-column table need not describe an operation.
    cells: set[str] = set()
    rows: set[tuple[UUID | None, str]] = set()
    for source in requirement.sources:
        if not source.locator or source.locator.kind != "table_cell":
            return False
        row, separator, column = source.locator.path.partition("/cell/")
        if not separator:
            return False
        rows.add((source.version_id, row))
        cells.add(column.split("/", 1)[0])
    return len(rows) == 1 and len(cells) >= 3


def compact_candidate_quote(evidence: RequirementEvidenceContext, texts: dict[str, str]) -> None:
    # References replace only verified exact substrings of supplied text.
    # Unverified candidate claims remain literal, visibly distinct from source.
    if evidence.status != EvidenceStatus.VERIFIED or not isinstance(evidence.candidate_quote, str):
        return
    text: str = texts.get(evidence.fragment_id, "")
    start: int = text.find(evidence.candidate_quote)
    if not evidence.candidate_quote or start < 0:
        return
    reference: CandidateQuoteReference = CandidateQuoteReference(
        fragment_id=evidence.fragment_id, start=start, end=start + len(evidence.candidate_quote)
    )
    if len(reference.model_dump_json()) < len(evidence.candidate_quote):
        evidence.candidate_quote = reference


def clarification_payload_json(
    payload: ClarificationPayload, versions: ExtractionPipelineVersions | None
) -> str:
    if questions_contract(versions).inputs == QuestionFormat.LEGACY:
        return payload.model_dump_json(exclude={"fragments": {"__all__": {"location"}}})
    rendered: ClarificationPayload = payload.model_copy(deep=True)
    texts: dict[str, str] = {item.fragment_id: item.text for item in payload.fragments}
    requirement: RequirementContext
    evidence: RequirementEvidenceContext
    for requirement in rendered.requirements:
        for evidence in requirement.evidence:
            compact_candidate_quote(evidence, texts)
    exclusions: dict[int, set[str]] = requirement_payload_exclusions(
        payload.requirements,
        verbatim_texts=texts
        if questions_contract(versions).inputs == QuestionFormat.VERBATIM
        else None,
    )
    return rendered.model_dump_json(
        exclude={
            **(
                {"fragments": {"__all__": {"location"}}}
                if not questions_contract(versions).inputs.selection
                else {"fragments": compact_source_exclusions(rendered.fragments)}
            ),
            "requirements": exclusions,
        }
    )


def requirement_evidence(
    source: SourceRef,
    source_keys: dict[str, str],
    fragments: tuple[ContextFragment, ...],
    selections: dict[str, ContextFragment] | None = None,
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
    alias: str = source_keys.get(source.fragment_id, source.fragment_id)
    if selections is not None:
        alias = selected_evidence_alias(source, selections)
        verified = verified and alias in selections
        if not verified and reason is None:
            reason = "quote_not_in_selected_range"
    return RequirementEvidenceContext(
        fragment_id=alias,
        candidate_quote=source.quote,
        status=source.status if verified else EvidenceStatus.UNVERIFIED,
        reason=reason,
        source_available=available,
    )


def selected_evidence_alias(source: SourceRef, selections: dict[str, ContextFragment]) -> str:
    return next(
        (
            key
            for key, fragment in selections.items()
            if source_pins_match(source, fragment) and source.quote in fragment.text
        ),
        source.fragment_id,
    )


def requirement_context(
    index: int,
    requirement: RequirementView,
    source_keys: dict[str, str],
    fragments: tuple[ContextFragment, ...],
    selections: dict[str, ContextFragment] | None,
    compact_verbatim: bool = False,
) -> RequirementContext:
    evidence: list[RequirementEvidenceContext] = []
    for source in requirement.sources:
        projected: list[RequirementEvidenceContext] | None = (
            project_selected_evidence(source, fragments, selections)
            if selections is not None
            else None
        )
        evidence.extend(
            projected
            if projected is not None
            else [requirement_evidence(source, source_keys, fragments, selections)]
        )
    return RequirementContext(
        id=f"r{index}",
        category=requirement.category,
        original_text=requirement.original_text,
        normalized_text=requirement.normalized_text,
        fragment_ids=(
            [
                requirement_evidence(source, source_keys, fragments).fragment_id
                for source in requirement.sources
                if source.fragment_id in source_keys
            ]
            if selections is None
            else [
                item.fragment_id
                for item in evidence
                if item.source_available and item.fragment_id in selections
            ]
        ),
        evidence=evidence,
        verbatim_sources=compact_verbatim and has_complete_verbatim_context(requirement, evidence),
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
        selections: dict[str, ContextFragment] | None = (
            source_selection_bindings(ContextPart("offered", fragments, (), 0))
            if questions_contract(pipeline_versions).inputs.selection
            else None
        )
        source_aliases: dict[str, str] = {
            alias: str(fragment.fragment_id)
            for alias, fragment in (
                selections.items()
                if selections is not None
                else ((f"f{index}", item) for index, item in enumerate(fragments))
            )
        }
        requirement_aliases: dict[str, str] = {
            f"r{index}": str(requirement.id) for index, requirement in enumerate(requirements)
        }
        source_keys: dict[str, str] = {
            identifier: alias for alias, identifier in source_aliases.items()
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
                    fragment_id=alias,
                    text=fragment.text,
                    table_header=fragment.table_header,
                    location=source_location(fragment.locator, pipeline_versions)
                    if questions_contract(pipeline_versions).inputs.selection
                    else "",
                )
                for alias, fragment in (
                    selections.items()
                    if selections is not None
                    else ((f"f{index}", item) for index, item in enumerate(fragments))
                )
            ],
            requirements=[
                requirement_context(
                    index,
                    requirement,
                    source_keys,
                    fragments,
                    selections,
                    questions_contract(pipeline_versions).inputs
                    in {QuestionFormat.COMPACT, QuestionFormat.VERBATIM},
                )
                for index, requirement in enumerate(requirements)
            ],
            review_rows=[
                f"r{index}" for index, item in enumerate(requirements) if grouped_row(item)
            ]
            if questions_contract(pipeline_versions).check_rows
            else [],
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
                questions_contract(pipeline_versions).text,
            ),
            StructuredMessage(
                MessageRole.USER, clarification_payload_json(payload, pipeline_versions)
            ),
        )
        return ClarificationContext(
            ContextPart(
                "clarification",
                fragments,
                messages,
                0,
                renderer=Renderer(pipeline_versions.structured_prompt_version)
                if pipeline_versions and pipeline_versions.structured_prompt_version
                else Renderer.LEGACY,
            ),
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

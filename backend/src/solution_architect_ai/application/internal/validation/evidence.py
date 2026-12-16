from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    LocatorView,
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.domain.requirements import EvidenceStatus


def verify_evidence(evidence: Evidence, part: ContextPart) -> SourceRef:
    identifier: str = part.resolve_source_label(evidence.fragment_id)
    fragments: list[ContextFragment] = [
        item for item in part.fragments if str(item.fragment_id) == identifier
    ]
    if identifier != evidence.fragment_id and part.extraction_contract_version in {
        "requirements-5",
        "requirements-6",
        "requirements-7",
        "requirements-8",
    }:
        selected: ContextFragment | None = source_selection_bindings(part).get(evidence.fragment_id)
        if selected is not None:
            fragments = [selected]
    # Windows may repeat slices of one physical fragment. Distinct pins must
    # never collapse into one citation when a provider returns a bare ID.
    ambiguous: bool = (
        len({(item.file_id, item.version_id, item.sha256, item.locator) for item in fragments}) > 1
    )
    if not fragments or ambiguous:
        return SourceRef(
            file_id=None,
            version_id=None,
            sha256=None,
            fragment_id=evidence.fragment_id,
            locator=None,
            quote=evidence.quote,
            status=EvidenceStatus.UNVERIFIED,
            reason="ambiguous_source" if ambiguous else "fragment_not_in_context",
        )
    matching: list[ContextFragment] = [
        item for item in fragments if evidence.quote.strip() and evidence.quote in item.text
    ]
    source: ContextFragment = matching[0] if matching else fragments[0]
    return SourceRef(
        file_id=source.file_id,
        version_id=source.version_id,
        sha256=source.sha256,
        fragment_id=identifier,
        locator=LocatorView(
            kind=source.locator.kind.value,
            start=source.locator.start,
            end=source.locator.end,
            section=source.locator.section,
            path=source.locator.path,
        ),
        quote=evidence.quote,
        status=EvidenceStatus.VERIFIED if matching else EvidenceStatus.UNVERIFIED,
        reason=None if matching else "quote_not_in_context",
    )


def reverify_part(result: PartResult, context: ContextPart) -> PartResult:
    updated: PartResult = result.model_copy(deep=True)
    requirement: RequirementView
    for requirement in updated.requirements:
        requirement.sources = [reverify_source(source, context) for source in requirement.sources]
        if not requirement.sources:
            requirement.sources = [
                SourceRef(
                    file_id=None,
                    version_id=None,
                    sha256=None,
                    fragment_id="",
                    locator=None,
                    quote="",
                    status=EvidenceStatus.UNVERIFIED,
                    reason="missing_evidence",
                )
            ]
    return updated


def reverify_source(source: SourceRef, context: ContextPart) -> SourceRef:
    if (
        not source.fragment_id
        or len(source.fragment_id) > 128
        or not source.quote.strip()
        or len(source.quote) > 8000
    ):
        return SourceRef(
            file_id=None,
            version_id=None,
            sha256=None,
            fragment_id=source.fragment_id,
            locator=None,
            quote=source.quote,
            status=EvidenceStatus.UNVERIFIED,
            reason="invalid_evidence",
        )
    return verify_evidence(Evidence(fragment_id=source.fragment_id, quote=source.quote), context)

"""Bounded source selection without truncating or replacing authoritative text."""

import json
from dataclasses import asdict, replace
from typing import Final

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.models.inbound.sketch_graph_models import SketchSource
from solution_architect_ai.application.models.outbound.sketch_models import SketchGenerationContext
from solution_architect_ai.domain.architecture.common import SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureObject, Relationship, Source
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity

MAX_CONTEXT_CHARACTERS: Final[int] = 100_000
MAX_SOURCE_CHARACTERS: Final[int] = 20_000
MAX_SOURCES: Final[int] = 512


def sketch_sources(context: SketchGenerationContext) -> tuple[SketchSource, ...]:
    sources: list[SketchSource] = []
    seen: set[tuple[str, str]] = set()
    # Original saved fragments come first. Their bytes/versions are verified by the caller.
    fragment: ContextFragment
    for fragment in context.source_fragments:
        pin: SourcePin = _fragment_pin(context, fragment)
        _append_source(sources, seen, fragment.text, pin=pin)
    source: SourcePin | Source
    for source in context.model.sources:
        if isinstance(source, SourcePin) and source.quote:
            _append_source(sources, seen, source.quote, pin=source)
    _append_catalog(context, sources, seen)
    if not sources:
        raise StructuredGenerationFailure(StructuredErrorCode.REJECTED)
    if (
        len(sources) > MAX_SOURCES
        or sum(len(source.text) for source in sources) > MAX_CONTEXT_CHARACTERS
    ):
        raise StructuredGenerationFailure(StructuredErrorCode.CONTEXT_TOO_LARGE)
    return tuple(sources)


def _append_source(
    sources: list[SketchSource],
    seen: set[tuple[str, str]],
    text: str,
    *,
    pin: SourcePin | None = None,
    subject: SubjectRef | None = None,
) -> None:
    if not text.strip():
        return
    if len(text) > MAX_SOURCE_CHARACTERS:
        raise StructuredGenerationFailure(StructuredErrorCode.CONTEXT_TOO_LARGE)
    key: tuple[str, str] = (str(pin.id if pin else subject), text)
    if key in seen:
        return
    seen.add(key)
    sources.append(SketchSource(ref=f"S{len(sources) + 1}", text=text, pin=pin, subject=subject))


def _append_catalog(
    context: SketchGenerationContext,
    sources: list[SketchSource],
    seen: set[tuple[str, str]],
) -> None:
    requirement: Requirement
    for requirement in context.model.requirements:
        _append_source(
            sources,
            seen,
            requirement.original_text + "\n" + requirement.normalized_text,
            subject=SubjectRef(SubjectKind.REQUIREMENT, requirement.id, requirement.revision),
        )
    rule: ArchitectureRule
    for rule in context.model.rules:
        _append_source(
            sources,
            seen,
            rule.text,
            subject=SubjectRef(SubjectKind.RULE, rule.id, rule.revision),
        )
    records: tuple[ArchitectureObject | Relationship, ...] = (
        *context.model.objects,
        *context.model.relationships,
    )
    record: ArchitectureObject | Relationship
    for record in records:
        _append_source(
            sources,
            seen,
            json.dumps(asdict(record), ensure_ascii=False, default=str),
            subject=SubjectRef(
                SubjectKind.OBJECT
                if isinstance(record, ArchitectureObject)
                else SubjectKind.RELATIONSHIP,
                record.id,
                record.revision,
            ),
        )


def _fragment_pin(context: SketchGenerationContext, fragment: ContextFragment) -> SourcePin:
    origin: SourcePin = next(
        (
            source
            for source in context.model.sources
            if isinstance(source, SourcePin)
            and (source.document_id, source.version_id, source.sha256)
            == (fragment.file_id, fragment.version_id, fragment.sha256)
        ),
        SourcePin(
            id=fragment.fragment_id,
            document_id=fragment.file_id,
            version_id=fragment.version_id,
            sha256=fragment.sha256,
        ),
    )
    return replace(
        origin,
        id=evidence_identity(
            fragment.file_id,
            fragment.version_id,
            fragment.sha256,
            fragment.fragment_id,
            fragment.locator,
            fragment.text,
        ),
        fragment_id=fragment.fragment_id,
        locator=fragment.locator,
        quote=fragment.text,
        section=fragment.locator.section,
    )

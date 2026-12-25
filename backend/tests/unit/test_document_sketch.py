from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.sketches.document_preview import (
    document_context,
)
from solution_architect_ai.application.internal.context.sketch_context import sketch_sources
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.sketch_graph_models import SketchSource
from solution_architect_ai.application.models.outbound.sketch_models import SketchGenerationContext
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)


def document() -> tuple[DocumentVersionView, ParsedDocument]:
    fragment: DocumentFragment = DocumentFragment(
        uuid4(), "Экран вызывает сервис", SourceLocator(LocatorKind.LINES, 3, 3)
    )
    version: DocumentVersionView = DocumentVersionView(
        file_id=uuid4(),
        version_id=uuid4(),
        task_id=uuid4(),
        sha256="b" * 64,
        mime_type="text/markdown",
        size=len(fragment.text.encode()),
        original_name="Пример.md",
        uploaded_at=datetime.now(UTC),
        storage_key="test-key",
    )
    return version, ParsedDocument(
        version.file_id, version.version_id, version.sha256, "1", fragment.text, (fragment,)
    )


def test_no_draft_or_existing_catalogue_is_needed_for_cited_preview() -> None:
    version: DocumentVersionView
    parsed: ParsedDocument
    version, parsed = document()
    context: SketchGenerationContext = document_context(version, parsed, uuid4())
    sources: tuple[SketchSource, ...] = sketch_sources(context)
    assert not context.model.objects
    assert context.model.analysis is None
    assert len(sources) == 1
    source: SketchSource = sources[0]
    assert source.text == "Экран вызывает сервис"
    assert source.pin
    assert source.pin.version_id == version.version_id
    assert source.pin.fragment_id == parsed.fragments[0].fragment_id
    assert source.pin.locator == parsed.fragments[0].locator


def test_preview_cannot_borrow_a_parse_from_another_version_with_identical_text() -> None:
    version: DocumentVersionView
    parsed: ParsedDocument
    version, parsed = document()
    with pytest.raises(ArchitectureFailure, match="Содержимое источника"):
        document_context(version, replace(parsed, version_id=uuid4()), uuid4())

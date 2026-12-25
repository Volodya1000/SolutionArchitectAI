"""Build an ephemeral sketch from a verified task document without a draft or chat."""

from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.outbound.sketch_models import (
    DocumentSketchSource,
    SketchGenerationContext,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.documents import ParsedDocument


def document_context(
    version: DocumentVersionView, parsed: ParsedDocument, workspace_id: UUID
) -> SketchGenerationContext:
    if (parsed.file_id, parsed.version_id, parsed.sha256) != (
        version.file_id,
        version.version_id,
        version.sha256,
    ):
        raise ArchitectureFailure(
            "sketch_source_mismatch", "Содержимое источника изменилось. Откройте актуальную версию."
        )
    return SketchGenerationContext(
        task_id=version.task_id,
        source=DocumentSketchSource(version.version_id),
        revision_label=version.original_name,
        model_digest=parsed.sha256,
        model=ArchitectureModel(workspace_id, version.original_name),
        source_fragments=tuple(
            ContextFragment(
                parsed.file_id,
                parsed.version_id,
                parsed.sha256,
                item.fragment_id,
                item.locator,
                item.text,
                0,
            )
            for item in parsed.fragments
            if item.text.strip()
        ),
    )

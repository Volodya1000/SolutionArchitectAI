from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.models.inbound.document_dto import StoredParse
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import DocumentFragment


async def sketch_source_fragments(
    model: ArchitectureModel, scope: RepositoryScope, sources: SourcePinService
) -> tuple[ContextFragment, ...]:
    fragments: list[ContextFragment] = []
    pins: tuple[SourcePin, ...] = tuple(
        item for item in model.sources if isinstance(item, SourcePin)
    )
    saved: StoredParse
    for saved in await sources.read_pinned_parses(scope, pins):
        fragment: DocumentFragment
        for fragment in saved.document.fragments:
            fragments.append(
                ContextFragment(
                    saved.document.file_id,
                    saved.document.version_id,
                    saved.document.sha256,
                    fragment.fragment_id,
                    fragment.locator,
                    fragment.text,
                    0,
                )
            )
    return tuple(fragments)

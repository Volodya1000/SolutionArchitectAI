from solution_architect_ai.application.internal.architecture.source_pin_service import (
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
    versions: set[tuple[str, str]] = set()
    pin: SourcePin
    for pin in (item for item in model.sources if isinstance(item, SourcePin)):
        # Verify every evidence claim before exposing any of the saved document.
        saved: object = await sources.read_pinned_source(scope, pin, "parsed")
        if not isinstance(saved, StoredParse):
            raise TypeError("Pinned parsed source has an unexpected format")
        version: tuple[str, str] = (str(pin.version_id), pin.sha256)
        if version in versions:
            continue
        versions.add(version)
        fragment: DocumentFragment
        for fragment in saved.document.fragments:
            fragments.append(
                ContextFragment(
                    pin.document_id,
                    pin.version_id,
                    pin.sha256,
                    fragment.fragment_id,
                    fragment.locator,
                    fragment.text,
                    0,
                )
            )
    return tuple(fragments)

from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
    ValidationView,
)
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue


def draft_view(revision: DraftRevision, codec: ArchitectureCodec) -> DraftView:
    decoded: DecodedModel = codec.decode(revision.canonical_json or revision.raw_json)
    issues: tuple[ValidationIssue, ...] = tuple(
        dict.fromkeys((*revision.validation.issues, *decoded.validation.issues))
    )
    return DraftView(
        task_id=revision.task_id,
        version=revision.version,
        last_valid_version=revision.last_valid_version,
        raw_json=revision.raw_json,
        canonical_json=revision.canonical_json,
        model=decoded.model,
        validation=ValidationView(valid=not issues, issues=issues),
        author_id=revision.author_id,
        author_name=revision.author_name,
        created_at=revision.created_at,
        base_head=revision.base_head,
    )

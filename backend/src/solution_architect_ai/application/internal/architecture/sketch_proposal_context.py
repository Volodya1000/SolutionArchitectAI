from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design_context import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
)
from solution_architect_ai.application.internal.architecture.design_serialization import (
    canonical_payload,
    digest_text,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
    ProposalSketchContext,
)
from solution_architect_ai.application.models.inbound.sketch_models import SketchView


def attach_sketch(
    context: DesignContext, sketch: SketchView, chat_id: UUID, base_digest: str
) -> DesignContext:
    if sketch.chat_id != chat_id or sketch.model_digest != base_digest:
        raise ArchitectureFailure(
            "sketch_proposal_base_mismatch",
            "Эскиз должен относиться к этому чату и текущей подтверждённой базе",
        )
    basis: ProposalSketchContext = ProposalSketchContext(
        sketch.sketch_id,
        sketch.parent_sketch_id,
        sketch.version,
        sketch.source,
        sketch.model_digest,
        sketch.graph,
    )
    return attach_sketch_snapshot(context, basis)


def attach_sketch_snapshot(context: DesignContext, basis: ProposalSketchContext) -> DesignContext:
    """Retain the exact authorized suggestion frozen when the proposal was admitted."""
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(context.manifest_json)
    encoded: str = canonical_payload(replace(manifest, source_sketch=basis), MANIFEST_ADAPTER)
    return replace(context, manifest_json=encoded, input_digest=digest_text(encoded))

from dataclasses import replace
from uuid import uuid5

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.analysis.analysis_mapping import (
    source_check,
)
from solution_architect_ai.application.internal.architecture.sources.source_models import (
    SourceVerification,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.publication_models import PublicationIntent
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.checks import (
    CheckOrigin,
    CheckOutcome,
    CheckResult,
    Freshness,
)
from solution_architect_ai.domain.architecture.common import Quality, QualityStatus
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.validation import validate_model


def selected_model(
    codec: ArchitectureCodec, revision: DraftRevision, intent: PublicationIntent
) -> ArchitectureModel:
    decoded: DecodedModel = codec.decode(revision.canonical_json or revision.raw_json)
    if (
        not revision.validation.valid
        or not decoded.validation.valid
        or decoded.model is None
        or decoded.model.workspace_id != intent.binding.workspace_id
    ):
        raise ArchitectureFailure(
            "architecture_model_invalid", "Repair the selected draft before publication"
        )
    return decoded.model


async def verified_candidate(
    model: ArchitectureModel, intent: PublicationIntent, sources: SourcePinService
) -> ArchitectureModel:
    scope: RepositoryScope = RepositoryScope(
        intent.binding.workspace_id, intent.binding.repository_id
    )
    pins: tuple[SourcePin, ...] = tuple(pin for pin in model.sources if isinstance(pin, SourcePin))
    if len(pins) != len(model.sources):
        raise ArchitectureFailure(
            "source_pin_unverifiable", "Legacy source metadata needs explicit immutable evidence"
        )
    verification: tuple[SourceVerification, ...] = await sources.verify_source_pins(scope, pins)
    if any(not result.verified for result in verification):
        raise ArchitectureFailure(
            "source_pin_unverifiable", "Original source evidence could not be verified"
        )
    checks: tuple[CheckResult, ...] = tuple(
        replace(
            source_check(result),
            id=uuid5(intent.operation_id, f"source/{result.source_id}"),
            origin=CheckOrigin.RUNTIME,
        )
        for result in verification
    )
    structural: CheckResult = CheckResult(
        uuid5(intent.operation_id, "structure"),
        "Model structure",
        "Runtime structural validator",
        CheckOutcome.PASSED,
        "Structure only; architecture semantics have not been checked",
        quality=Quality(QualityStatus.CONFIRMED, "Structural validation only"),
        method="runtime_structure",
        validator_id="runtime_structure",
        validator_version="1",
        freshness=Freshness.CURRENT,
    )
    candidate: ArchitectureModel = replace(
        model,
        checks=(*model.checks, *checks, structural),
        check_report=replace(
            model.check_report,
            method="not_run",
            check_ids=(
                *model.check_report.check_ids,
                *(check.id for check in checks),
                structural.id,
            ),
        ),
    )
    if not validate_model(candidate).valid:
        raise ArchitectureFailure(
            "architecture_model_invalid", "Publication candidate is structurally invalid"
        )
    return candidate

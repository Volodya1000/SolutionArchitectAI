from uuid import UUID

from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureModelRegistry,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.validation import validate_model


def validate_draft_model(model: ArchitectureModel, workspace_id: UUID) -> ValidationResult:
    result: ValidationResult = validate_model(model)
    if model.workspace_id == workspace_id:
        return result
    return ValidationResult(
        (
            *result.issues,
            ValidationIssue(
                "workspace_mismatch",
                None,
                "workspace_id",
                "Model Workspace differs from the server task scope",
            ),
        )
    )


async def validate_draft_for_save(
    store: ArchitectureModelRegistry, model: ArchitectureModel, workspace_id: UUID
) -> ValidationResult:
    result: ValidationResult = validate_draft_model(model, workspace_id)
    if model.workspace_id != workspace_id:
        return result
    issues: tuple[ValidationIssue, ...] = (
        await store.register_model_revisions(workspace_id, model)
        if result.valid
        else await store.validate_registered_revisions(workspace_id, model)
    )
    return ValidationResult((*result.issues, *issues))

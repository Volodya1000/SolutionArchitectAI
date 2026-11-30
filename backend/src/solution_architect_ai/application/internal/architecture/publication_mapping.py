from solution_architect_ai.application.models.inbound.publication_models import OperationView
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)


def operation_view(operation: ArchitectureOperation) -> OperationView:
    return OperationView(
        operation_id=operation.intent.operation_id,
        task_id=operation.intent.binding.task_id,
        draft_version=operation.intent.draft_version,
        expected_head=operation.intent.expected_head,
        stage=operation.stage,
        outcome=operation.outcome,
        recovery_status=operation.recovery_status,
        inputs_ready=operation.inputs_ready,
        planned_sha=operation.frozen.planned_sha if operation.frozen else None,
        result=operation.result,
        error=operation.error,
        diagnostic=operation.diagnostic,
        operation_url=f"/api/tasks/{operation.intent.binding.task_id}/architecture/operations/{operation.intent.operation_id}",
    )

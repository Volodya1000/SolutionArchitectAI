from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationView,
    PublicationResult,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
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


def replay_result(operation: ArchitectureOperation) -> PublicationResult | TaskBinding:
    if operation.error is not None:
        raise ArchitectureFailure(
            operation.error.code, operation.error.message, status_code=operation.error.status_code
        )
    if isinstance(operation.result, (PublicationResult, TaskBinding)):
        return operation.result
    raise ArchitectureFailure("publication_pending", "Operation is pending recovery")

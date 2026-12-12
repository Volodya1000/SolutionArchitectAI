from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import StoredDataCorrupt
from solution_architect_ai.application.models.inbound.task_models import TaskBinding, TaskGitState
from solution_architect_ai.persistence.models import TaskRow


def read_task_binding(task: TaskRow, workspace_id: UUID, repository_id: UUID) -> TaskBinding:
    try:
        return TaskBinding(
            task.id,
            task.project_id,
            workspace_id,
            repository_id,
            task.branch_ref,
            task.base_main_sha,
            task.head_sha,
            TaskGitState(task.git_state),
        )
    except ValueError:
        raise StoredDataCorrupt("task_binding_corrupt") from None

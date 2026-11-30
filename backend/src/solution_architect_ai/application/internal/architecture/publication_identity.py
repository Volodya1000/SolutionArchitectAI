from hashlib import sha256

from solution_architect_ai.application.models.inbound.clarification_models import ActorContext
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.publication_models import CommandKind


def request_digest(
    actor: ActorContext, binding: TaskBinding, kind: CommandKind, command_json: str
) -> str:
    return sha256(
        f"architecture-command-v1/{actor.id}/{binding.workspace_id}/{binding.task_id}/{binding.repository_id}/{kind}\n{command_json}".encode()
    ).hexdigest()

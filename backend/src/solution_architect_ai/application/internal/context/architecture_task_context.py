from dataclasses import dataclass

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    DraftReader,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)


@dataclass(frozen=True, slots=True)
class ArchitectureTaskContext[StoreT: DraftReader = ArchitectureStore]:
    binding: TaskBinding
    actor: ActorContext
    store_context: StoreContext[StoreT]

    def __post_init__(self) -> None:
        if self.binding.task_id != self.actor.task_id:
            raise ValueError("Actor and task binding must share a task context")

    @property
    def scope(self) -> RepositoryScope:
        return RepositoryScope(self.binding.workspace_id, self.binding.repository_id)

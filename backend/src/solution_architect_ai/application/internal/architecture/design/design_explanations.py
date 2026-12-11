"""Visible Domain constraints, without inferring the user's intent from free text."""

from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    ComponentChoice,
    CreateInternalComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.domain.architecture.model import ArchitectureObject, ObjectKind


def owner_constraint_explanation(context: DesignContext, choice: ComponentChoice) -> str:
    if not isinstance(choice, CreateInternalComponent):
        return ""
    data: tuple[ArchitectureObject, ...] = tuple(
        item for item in context.model.objects if item.kind == ObjectKind.DATA
    )
    if not data:
        return ""
    owner: ArchitectureObject = DesignReferenceResolver(context).resolve_object(choice.owner_ref)
    excluded: str = "; ".join(f"{item.name} [{item.id}]" for item in data[:10])
    return (
        f"Ограничение Domain: владелец COMPONENT должен иметь тип SYSTEM. "
        f"Предложен {owner.name} [{owner.id}], тип {owner.kind.value.upper()}. "
        f"Объекты DATA ({excluded}) являются данными и не могут быть owner_id компонента. "
        "Если запрос требует такого владельца, эта операция недопустима; системная граница является альтернативой и требует решения архитектора."
    )

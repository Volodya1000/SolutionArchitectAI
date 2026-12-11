from dataclasses import replace

import pytest

from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_creation_review import (
    creation_review_issue,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
)
from solution_architect_ai.domain.architecture.requirements import RuleFormalization
from tools.design_evaluation.dataset import EvaluationCase, load_dataset
from tools.design_evaluation.runner import case_context


@pytest.mark.parametrize("index", [1, 6, 7])
def test_natural_language_catalog_does_not_prove_a_new_component_is_necessary(index: int) -> None:
    context: DesignContext = case_context(load_dataset().cases[index])
    issue: ValidationIssue | None = creation_review_issue(context)
    assert issue is not None
    assert issue.code == "creation_necessity_unproven"
    renamed: DesignContext = replace(
        context,
        model=replace(
            context.model,
            objects=tuple(replace(item, name="Unrelated label") for item in context.model.objects),
        ),
    )
    assert creation_review_issue(renamed) == issue


def test_empty_component_catalog_proves_no_existing_component_can_be_reused() -> None:
    context: DesignContext = case_context(load_dataset().cases[1])
    context = replace(
        context,
        model=replace(
            context.model,
            objects=tuple(
                item for item in context.model.objects if item.kind != ObjectKind.COMPONENT
            ),
        ),
    )
    assert creation_review_issue(context) is None


def test_formal_incompatibility_can_exclude_every_existing_component() -> None:
    context: DesignContext = case_context(load_dataset().cases[1])
    assert context.model.scope is not None
    objects: tuple[ArchitectureObject, ...] = tuple(
        replace(item, attributes=(*item.attributes, Attribute("role", "queries")))
        if item.kind == ObjectKind.COMPONENT
        else item
        for item in context.model.objects
    )
    model: ArchitectureModel = replace(
        context.model,
        objects=objects,
        rules=tuple(
            replace(
                rule,
                formalization=RuleFormalization(
                    expression="ingestion|queries",
                    validator_id="component-responsibility-separation/v1",
                ),
            )
            for rule in context.model.rules
        ),
        scope=replace(
            context.model.scope,
            context=(Attribute(f"responsibility_role:{context.requirement_ref.id}", "ingestion"),),
        ),
    )
    case: EvaluationCase = load_dataset().cases[1]

    checked: DesignContext = build_context(
        model,
        EntityRevision(context.requirement_ref.id, context.requirement_ref.revision),
        case.input.selected_view_id,
        context.request_text,
    )
    assert creation_review_issue(checked) is None

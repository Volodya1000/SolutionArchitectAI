from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
)
from solution_architect_ai.domain.architecture.runtime_validation.analysis import (
    scope_and_analysis,
    snapshot_links,
)
from solution_architect_ai.domain.architecture.runtime_validation.catalogue import catalogue
from solution_architect_ai.domain.architecture.runtime_validation.context import (
    RuntimeValidationContext,
)
from solution_architect_ai.domain.architecture.runtime_validation.decisions import (
    checks_and_decisions,
)


def validate_v11(model: ArchitectureModel) -> tuple[ValidationIssue, ...]:
    validator: RuntimeValidationContext = RuntimeValidationContext(model)
    catalogue(validator)
    checks_and_decisions(validator)
    scope_and_analysis(validator)
    if model.analysis is not None:
        snapshot_links(validator, model.analysis)
    return tuple(validator.issues)

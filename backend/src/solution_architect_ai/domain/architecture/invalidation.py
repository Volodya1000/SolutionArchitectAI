from solution_architect_ai.domain.architecture.dependency_graph import (
    Dependencies,
    SubjectKey,
    Subjects,
    dependency_closure,
    reverse_dependencies,
    subject_records,
)
from solution_architect_ai.domain.architecture.derived_state import restore_model
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
)
from solution_architect_ai.domain.architecture.semantic_comparison import semantic_content


def invalidate_changes(
    previous: ArchitectureModel, candidate: ArchitectureModel
) -> ArchitectureModel:
    old: Subjects = subject_records(previous)
    new: Subjects = subject_records(candidate)
    changed: set[SubjectKey] = {
        key
        for key in old.keys() | new.keys()
        if key not in old
        or key not in new
        or semantic_content(old[key]) != semantic_content(new[key])
    }
    dependencies: Dependencies = reverse_dependencies(old)
    key: SubjectKey
    dependents: set[SubjectKey]
    for key, dependents in reverse_dependencies(new).items():
        dependencies.setdefault(key, set()).update(dependents)
    affected: set[SubjectKey] = dependency_closure(dependencies, changed)
    return restore_model(candidate, previous, old, affected)

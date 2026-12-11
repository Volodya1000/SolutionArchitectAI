from dataclasses import replace

from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.checks import CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import (
    Approval,
    Provenance,
    Quality,
)
from solution_architect_ai.domain.architecture.dependency_graph import Subject
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    Relationship,
    TaskArchitectureScope,
    View,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
)


def semantic_content(value: Subject) -> Subject:
    value = _normalize_semantic_record(value)
    if isinstance(value, ArchitectureObject | Relationship):
        return replace(
            value, quality=Quality(check_ids=ordered(value.quality.check_ids)), approval=Approval()
        )
    if isinstance(value, Decision):
        return replace(value, approval=Approval(), freshness=Freshness.STALE)
    if isinstance(value, CheckResult):
        return replace(
            value,
            quality=Quality(check_ids=ordered(value.quality.check_ids)),
            freshness=Freshness.STALE,
        )
    return value


def ordered[ValueT](values: tuple[ValueT, ...]) -> tuple[ValueT, ...]:
    """Normalize ID sets for comparison without changing the candidate snapshot."""
    return tuple(sorted(values, key=repr))


def _normalized_provenance(value: Provenance) -> Provenance:
    return replace(
        value,
        source_ids=ordered(value.source_ids),
        subject_refs=ordered(value.subject_refs),
        requirement_refs=ordered(value.requirement_refs),
        rule_refs=ordered(value.rule_refs),
        decision_refs=ordered(value.decision_refs),
    )


def _normalize_semantic_record(value: Subject) -> Subject:
    if isinstance(value, ArchitectureObject):
        return replace(
            value,
            attributes=ordered(value.attributes),
            provenance=_normalized_provenance(value.provenance),
        )
    if isinstance(value, Relationship):
        return replace(
            value,
            attributes=ordered(value.attributes),
            provenance=_normalized_provenance(value.provenance),
            semantics=replace(value.semantics, data_ids=ordered(value.semantics.data_ids)),
        )
    if isinstance(value, Decision):
        return replace(
            value,
            provenance=_normalized_provenance(value.provenance),
            subject_refs=ordered(value.subject_refs),
            requirement_refs=ordered(value.requirement_refs),
            rule_refs=ordered(value.rule_refs),
        )
    if isinstance(value, CheckResult):
        return replace(
            value,
            subject_refs=ordered(value.subject_refs),
            rule_refs=ordered(value.rule_refs),
            source_ids=ordered(value.source_ids),
            evaluated_scope=ordered(value.evaluated_scope),
        )
    return _normalize_context_record(value)


def _normalize_context_record(value: Subject) -> Subject:
    if isinstance(value, Requirement):
        return replace(
            value,
            evidence=ordered(value.evidence),
            coverage=replace(
                value.coverage,
                warnings=ordered(value.coverage.warnings),
                subject_ids=ordered(value.coverage.subject_ids),
            ),
        )
    if isinstance(value, ArchitectureRule):
        return replace(
            value,
            evidence=ordered(value.evidence),
            exceptions=ordered(
                tuple(
                    replace(exception, scope_ids=ordered(exception.scope_ids))
                    for exception in value.exceptions
                )
            ),
        )
    if isinstance(value, TaskArchitectureScope):
        return replace(
            value,
            context=ordered(value.context),
            selected_object_ids=ordered(value.selected_object_ids),
        )
    if isinstance(value, View):
        return replace(
            value,
            nodes=ordered(tuple(replace(node, style=ordered(node.style)) for node in value.nodes)),
            edges=ordered(tuple(replace(edge, style=ordered(edge.style)) for edge in value.edges)),
            references=ordered(value.references),
            groups=ordered(
                tuple(replace(group, node_ids=ordered(group.node_ids)) for group in value.groups)
            ),
        )
    return value


def _normalized_analysis(value: AnalysisSnapshot | None) -> AnalysisSnapshot | None:
    if value is None:
        return None
    return replace(
        value,
        requirement_refs=ordered(value.requirement_refs),
        source_check_ids=ordered(value.source_check_ids),
        sources=ordered(value.sources),
        risks=ordered(value.risks),
        questions=ordered(
            tuple(
                replace(
                    question,
                    requirement_ids=ordered(question.requirement_ids),
                    source_fingerprints=ordered(question.source_fingerprints),
                    requirement_fingerprints=ordered(question.requirement_fingerprints),
                    requirement_basis_fingerprints=ordered(question.requirement_basis_fingerprints),
                )
                for question in value.questions
            )
        ),
        answers=ordered(
            tuple(
                replace(
                    answer,
                    requirement_ids=ordered(answer.requirement_ids),
                    source_versions=ordered(answer.source_versions),
                )
                for answer in value.answers
            )
        ),
    )


def global_content(model: ArchitectureModel) -> ArchitectureModel:
    """Compare tree metadata separately from normalized subjects and derived statuses."""
    return replace(
        model,
        objects=(),
        relationships=(),
        sources=(),
        decisions=(),
        folders=(),
        views=(),
        requirements=(),
        rules=(),
        checks=(),
        scope=None,
        selected_object_ids=ordered(model.selected_object_ids),
        analysis=_normalized_analysis(model.analysis),
        check_report=replace(
            model.check_report, approval=Approval(), check_ids=ordered(model.check_report.check_ids)
        ),
    )

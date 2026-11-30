from dataclasses import replace
from typing import Final

from pydantic import TypeAdapter

from solution_architect_ai.domain.architecture.analysis import (
    AnalysisEvidence,
    AnalysisQuestion,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.common import Quality, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Attribute,
    EntityRevision,
    Provenance,
    View,
)
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.validation import Identified

PIN_ADAPTER: Final[TypeAdapter[SourcePin]] = TypeAdapter(SourcePin)
EVIDENCE_ADAPTER: Final[TypeAdapter[AnalysisEvidence]] = TypeAdapter(AnalysisEvidence)


def by_id[RecordT: Identified](values: tuple[RecordT, ...]) -> tuple[RecordT, ...]:
    return tuple(sorted(values, key=lambda item: str(item.id)))


def attributes(values: tuple[Attribute, ...]) -> tuple[Attribute, ...]:
    return tuple(sorted(values, key=lambda item: item.name))


def provenance(value: Provenance) -> Provenance:
    return replace(
        value,
        source_ids=tuple(sorted(value.source_ids, key=str)),
        subject_refs=references(value.subject_refs),
        requirement_refs=references(value.requirement_refs),
        rule_refs=references(value.rule_refs),
        decision_refs=references(value.decision_refs),
    )


def references[RefT: EntityRevision | SubjectRef](values: tuple[RefT, ...]) -> tuple[RefT, ...]:
    return tuple(sorted(values, key=lambda ref: (str(ref.id), ref.revision)))


def pins(values: tuple[SourcePin, ...]) -> tuple[SourcePin, ...]:
    return tuple(sorted(values, key=PIN_ADAPTER.dump_json))


def analysis_evidence(values: tuple[AnalysisEvidence, ...]) -> tuple[AnalysisEvidence, ...]:
    return tuple(sorted(values, key=EVIDENCE_ADAPTER.dump_json))


def quality(value: Quality) -> Quality:
    return replace(value, check_ids=tuple(sorted(value.check_ids, key=str)))


def canonical_question(question: AnalysisQuestion) -> AnalysisQuestion:
    return replace(
        question,
        sources=analysis_evidence(question.sources),
        previous_sources=analysis_evidence(question.previous_sources),
        requirement_ids=tuple(sorted(question.requirement_ids, key=str)),
        source_fingerprints=tuple(sorted(question.source_fingerprints)),
        requirement_fingerprints=tuple(
            sorted(question.requirement_fingerprints, key=lambda item: str(item[0]))
        ),
        requirement_basis_fingerprints=tuple(
            sorted(question.requirement_basis_fingerprints, key=lambda item: str(item[0]))
        ),
    )


def canonical_analysis(snapshot: AnalysisSnapshot | None) -> AnalysisSnapshot | None:
    if snapshot is None:
        return None
    return replace(
        snapshot,
        requirement_refs=references(snapshot.requirement_refs),
        source_check_ids=tuple(sorted(snapshot.source_check_ids, key=str)),
        sources=pins(snapshot.sources),
        questions=by_id(tuple(canonical_question(question) for question in snapshot.questions)),
        answers=tuple(
            sorted(
                (
                    replace(
                        answer,
                        requirement_ids=tuple(sorted(answer.requirement_ids, key=str)),
                        source_versions=tuple(
                            sorted(answer.source_versions, key=lambda item: str(item.version_id))
                        ),
                    )
                    for answer in snapshot.answers
                ),
                key=lambda item: str(item.decision_id),
            )
        ),
        risks=by_id(snapshot.risks),
        question_history=tuple(
            sorted(
                (canonical_question(question) for question in snapshot.question_history),
                key=lambda question: (str(question.id), question.revision),
            )
        ),
    )


def canonical_view(view: View) -> View:
    return replace(
        view,
        nodes=by_id(tuple(replace(node, style=attributes(node.style)) for node in view.nodes)),
        edges=by_id(tuple(replace(edge, style=attributes(edge.style)) for edge in view.edges)),
        references=by_id(view.references),
        groups=by_id(
            tuple(
                replace(group, node_ids=tuple(sorted(group.node_ids, key=str)))
                for group in view.groups
            )
        ),
    )


def canonical_model(model: ArchitectureModel) -> ArchitectureModel:
    return replace(
        model,
        objects=by_id(
            tuple(
                replace(
                    item,
                    attributes=attributes(item.attributes),
                    provenance=provenance(item.provenance),
                    quality=quality(item.quality),
                )
                for item in model.objects
            )
        ),
        relationships=by_id(
            tuple(
                replace(
                    item,
                    attributes=attributes(item.attributes),
                    provenance=provenance(item.provenance),
                    quality=quality(item.quality),
                    semantics=replace(
                        item.semantics, data_ids=tuple(sorted(item.semantics.data_ids, key=str))
                    ),
                )
                for item in model.relationships
            )
        ),
        sources=by_id(model.sources),
        analysis=canonical_analysis(model.analysis),
        decisions=by_id(
            tuple(
                replace(
                    item,
                    provenance=provenance(item.provenance),
                    subject_refs=references(item.subject_refs),
                    requirement_refs=references(item.requirement_refs),
                    rule_refs=references(item.rule_refs),
                )
                for item in model.decisions
            )
        ),
        requirements=by_id(
            tuple(
                replace(
                    item,
                    evidence=pins(item.evidence),
                    coverage=replace(
                        item.coverage,
                        subject_ids=tuple(sorted(item.coverage.subject_ids, key=str)),
                        warnings=tuple(sorted(item.coverage.warnings)),
                    ),
                )
                for item in model.requirements
            )
        ),
        rules=by_id(
            tuple(
                replace(
                    item,
                    evidence=pins(item.evidence),
                    exceptions=by_id(
                        tuple(
                            replace(
                                exception, scope_ids=tuple(sorted(exception.scope_ids, key=str))
                            )
                            for exception in item.exceptions
                        )
                    ),
                )
                for item in model.rules
            )
        ),
        checks=by_id(
            tuple(
                replace(
                    item,
                    quality=quality(item.quality),
                    subject_refs=references(item.subject_refs),
                    rule_refs=references(item.rule_refs),
                    source_ids=tuple(sorted(item.source_ids, key=str)),
                    evaluated_scope=tuple(sorted(item.evaluated_scope, key=str)),
                )
                for item in model.checks
            )
        ),
        check_report=replace(
            model.check_report, check_ids=tuple(sorted(model.check_report.check_ids, key=str))
        ),
        scope=None
        if model.scope is None
        else replace(
            model.scope,
            context=attributes(model.scope.context),
            selected_object_ids=tuple(sorted(model.scope.selected_object_ids, key=str)),
        ),
        folders=by_id(model.folders),
        views=by_id(tuple(canonical_view(view) for view in model.views)),
        selected_object_ids=tuple(sorted(model.selected_object_ids, key=str)),
    )

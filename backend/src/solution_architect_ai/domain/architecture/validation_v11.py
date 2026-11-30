from collections.abc import Iterable
from uuid import UUID

from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisRisk,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.checks import CheckOutcome, CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import (
    EntityRevision,
    Provenance,
    Quality,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    ObjectKind,
    Relationship,
    Source,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import (
    SOURCE_PIN_VALIDATOR_ID,
    SOURCE_PIN_VALIDATOR_VERSION,
    evidence_identity,
    pin_has_evidence,
    source_pin_input_digest,
)


class RuntimeValidator:
    def __init__(self, model: ArchitectureModel) -> None:
        self.model: ArchitectureModel = model
        self.issues: list[ValidationIssue] = []
        self.revisions: dict[UUID, int] = {
            item.id: item.revision
            for collection in (
                model.objects,
                model.relationships,
                model.requirements,
                model.rules,
                model.decisions,
            )
            for item in collection
        }

    def reference(
        self, owner: UUID | None, field: str, target: UUID, available: Iterable[UUID]
    ) -> None:
        if target not in available:
            self.issues.append(
                ValidationIssue(
                    "missing_reference", owner, field, f"Referenced ID {target} does not exist"
                )
            )

    def revision_refs(
        self,
        owner: UUID | None,
        field: str,
        refs: tuple[EntityRevision | SubjectRef, ...],
        available: dict[UUID, int],
        *,
        allow_historical: bool = False,
    ) -> None:
        ref: EntityRevision | SubjectRef
        for ref in refs:
            self.reference(owner, field, ref.id, available)
            current_revision: int | None = available.get(ref.id)
            if current_revision is None:
                continue
            revision_matches: bool = ref.revision > 0 and (
                ref.revision <= current_revision
                if allow_historical
                else ref.revision == current_revision
            )
            if not revision_matches:
                self.issues.append(
                    ValidationIssue(
                        "revision_mismatch",
                        owner,
                        field,
                        "Referenced revision does not match the selected record",
                    )
                )

    def subject_refs(
        self,
        owner: UUID | None,
        field: str,
        refs: tuple[SubjectRef, ...],
        *,
        allow_historical: bool = False,
    ) -> None:
        subjects: dict[SubjectKind, dict[UUID, int]] = {
            SubjectKind.OBJECT: {item.id: item.revision for item in self.model.objects},
            SubjectKind.RELATIONSHIP: {item.id: item.revision for item in self.model.relationships},
            SubjectKind.REQUIREMENT: {item.id: item.revision for item in self.model.requirements},
            SubjectKind.RULE: {item.id: item.revision for item in self.model.rules},
            SubjectKind.DECISION: {item.id: item.revision for item in self.model.decisions},
            SubjectKind.SOURCE: {item.id: 1 for item in self.model.sources},
            SubjectKind.CHECK: {item.id: 1 for item in self.model.checks},
            SubjectKind.VIEW: {item.id: 1 for item in self.model.views},
            SubjectKind.FOLDER: {item.id: 1 for item in self.model.folders},
            SubjectKind.SCOPE: {} if self.model.scope is None else {self.model.scope.task_id: 1},
        }
        ref: SubjectRef
        for ref in refs:
            self.revision_refs(
                owner, field, (ref,), subjects[ref.kind], allow_historical=allow_historical
            )

    def quality(self, owner: UUID, quality: Quality) -> None:
        check_id: UUID
        for check_id in quality.check_ids:
            self.reference(
                owner, "quality.check_ids", check_id, {check.id for check in self.model.checks}
            )

    def provenance(self, owner: UUID, provenance: Provenance) -> None:
        self.subject_refs(
            owner, "provenance.subject_refs", provenance.subject_refs, allow_historical=True
        )
        self.revision_refs(
            owner,
            "provenance.requirement_refs",
            provenance.requirement_refs,
            {item.id: item.revision for item in self.model.requirements},
            allow_historical=True,
        )
        self.revision_refs(
            owner,
            "provenance.rule_refs",
            provenance.rule_refs,
            {item.id: item.revision for item in self.model.rules},
            allow_historical=True,
        )
        self.revision_refs(
            owner,
            "provenance.decision_refs",
            provenance.decision_refs,
            {item.id: item.revision for item in self.model.decisions},
            allow_historical=True,
        )

    def catalogue(self) -> None:
        seen: set[UUID] = {
            item.id
            for collection in (
                self.model.objects,
                self.model.relationships,
                self.model.sources,
                self.model.decisions,
                self.model.folders,
                self.model.views,
            )
            for item in collection
        }
        collection: tuple[Requirement | ArchitectureRule | CheckResult, ...]
        item: Requirement | ArchitectureRule | CheckResult
        for collection in (self.model.requirements, self.model.rules, self.model.checks):
            for item in collection:
                if item.id in seen:
                    self.issues.append(
                        ValidationIssue(
                            "duplicate_id", item.id, "id", "ID is already used in this model"
                        )
                    )
                seen.add(item.id)
        record: ArchitectureObject | Relationship
        records: tuple[ArchitectureObject | Relationship, ...] = (
            *self.model.objects,
            *self.model.relationships,
        )
        for record in records:
            self.quality(record.id, record.quality)
            self.provenance(record.id, record.provenance)
            self.source_fact(record.id, record.provenance)
        source: Source | SourcePin
        for source in self.model.sources:
            if isinstance(source, SourcePin):
                self.pin(source.id, source, field_prefix="sources")
        self.platforms()
        self.requirement_evidence()

    def requirement_evidence(self) -> None:
        requirement_or_rule: Requirement | ArchitectureRule
        requirements_and_rules: tuple[Requirement | ArchitectureRule, ...] = (
            *self.model.requirements,
            *self.model.rules,
        )
        pin: SourcePin
        for requirement_or_rule in requirements_and_rules:
            if requirement_or_rule.revision < 1:
                self.issues.append(
                    ValidationIssue(
                        "invalid_revision",
                        requirement_or_rule.id,
                        "revision",
                        "Revision must be positive",
                    )
                )
            for pin in requirement_or_rule.evidence:
                self.pin(requirement_or_rule.id, pin)

    def platforms(self) -> None:
        item: ArchitectureObject
        for item in self.model.objects:
            if item.platform_id is not None:
                self.reference(
                    item.id, "platform_id", item.platform_id, {o.id for o in self.model.objects}
                )
                if any(
                    o.id == item.platform_id and o.kind != ObjectKind.PLATFORM
                    for o in self.model.objects
                ):
                    self.issues.append(
                        ValidationIssue(
                            "invalid_endpoint_type",
                            item.id,
                            "platform_id",
                            "Expected a platform object",
                        )
                    )

    def source_fact(self, owner: UUID, provenance: Provenance) -> None:
        if provenance.kind != "source_fact":
            return
        evidence_ids: set[UUID] = {
            pin.id
            for requirement in self.model.requirements
            if EntityRevision(requirement.id, requirement.revision) in provenance.requirement_refs
            for pin in requirement.evidence
        }
        historical: bool = any(
            ref.id == requirement.id and 0 < ref.revision < requirement.revision
            for ref in provenance.requirement_refs
            for requirement in self.model.requirements
        )
        if (
            not provenance.requirement_refs
            or not provenance.source_ids
            or (not historical and not set(provenance.source_ids).issubset(evidence_ids))
        ):
            self.issues.append(
                ValidationIssue(
                    "fact_evidence_missing",
                    owner,
                    "provenance",
                    "A source fact requires an explicit Requirement revision and its SourcePin",
                )
            )

    def pin(self, owner: UUID, pin: SourcePin, *, field_prefix: str = "evidence") -> None:
        self.reference(
            owner, f"{field_prefix}.id", pin.id, {source.id for source in self.model.sources}
        )
        if len(pin.sha256) != 64 or any(c not in "0123456789abcdef" for c in pin.sha256):
            self.issues.append(
                ValidationIssue(
                    "invalid_digest",
                    owner,
                    f"{field_prefix}.sha256",
                    "Expected a SHA-256 hex digest",
                )
            )
        if pin_has_evidence(pin) and pin.id != evidence_identity(
            pin.document_id, pin.version_id, pin.sha256, pin.fragment_id, pin.locator, pin.quote
        ):
            self.issues.append(
                ValidationIssue(
                    "source_identity_mismatch",
                    owner,
                    f"{field_prefix}.id",
                    "Source ID does not bind this exact fragment, locator and quote",
                )
            )
        catalogue_source: SourcePin | Source | None = next(
            (source for source in self.model.sources if source.id == pin.id), None
        )
        if catalogue_source is None:
            return
        origin_field: str
        inline_value: str
        catalogue_value: str
        for origin_field, inline_value, catalogue_value in (
            ("document_id", str(pin.document_id), str(catalogue_source.document_id)),
            ("version_id", str(pin.version_id), str(catalogue_source.version_id)),
            ("sha256", pin.sha256, catalogue_source.sha256),
        ):
            if inline_value != catalogue_value:
                self.issues.append(
                    ValidationIssue(
                        "source_origin_mismatch",
                        owner,
                        f"{field_prefix}.{origin_field}",
                        "Inline source origin contradicts the catalogue source with the same ID",
                    )
                )

        if not isinstance(catalogue_source, SourcePin):
            self.issues.append(
                ValidationIssue(
                    "source_evidence_mismatch",
                    owner,
                    field_prefix,
                    "Evidence requires a catalogue SourcePin, not a document-only source",
                )
            )
        elif (pin.fragment_id, pin.locator, pin.quote, pin.parser_version, pin.parse_digest) != (
            catalogue_source.fragment_id,
            catalogue_source.locator,
            catalogue_source.quote,
            catalogue_source.parser_version,
            catalogue_source.parse_digest,
        ):
            self.issues.append(
                ValidationIssue(
                    "source_evidence_mismatch",
                    owner,
                    field_prefix,
                    "A source ID must designate exactly one fragment, locator, quote and saved parse",
                )
            )

    def checks_and_decisions(self) -> None:
        rule_revisions: dict[UUID, int] = {item.id: item.revision for item in self.model.rules}
        requirement_revisions: dict[UUID, int] = {
            item.id: item.revision for item in self.model.requirements
        }
        check: CheckResult
        source_id: UUID
        for check in self.model.checks:
            self.quality(check.id, check.quality)
            self.source_check(check)
            self.subject_refs(
                check.id,
                "subject_refs",
                check.subject_refs,
                allow_historical=check.freshness == Freshness.STALE,
            )
            self.revision_refs(
                check.id,
                "rule_refs",
                check.rule_refs,
                rule_revisions,
                allow_historical=check.freshness == Freshness.STALE,
            )
            for source_id in check.source_ids:
                self.reference(
                    check.id, "source_ids", source_id, {s.id for s in self.model.sources}
                )
        decision: Decision
        for decision in self.model.decisions:
            self.provenance(decision.id, decision.provenance)
            self.revision_refs(
                decision.id,
                "requirement_refs",
                decision.requirement_refs,
                requirement_revisions,
                allow_historical=decision.freshness == Freshness.STALE,
            )
            self.revision_refs(
                decision.id,
                "rule_refs",
                decision.rule_refs,
                rule_revisions,
                allow_historical=decision.freshness == Freshness.STALE,
            )
            self.subject_refs(
                decision.id,
                "subject_refs",
                decision.subject_refs,
                allow_historical=decision.freshness == Freshness.STALE,
            )
        check_id: UUID
        for check_id in self.model.check_report.check_ids:
            self.reference(
                None, "check_report.check_ids", check_id, {c.id for c in self.model.checks}
            )

    def source_check(self, check: CheckResult) -> None:
        applies: bool = (
            check.validator_id == SOURCE_PIN_VALIDATOR_ID
            and check.validator_version == SOURCE_PIN_VALIDATOR_VERSION
            and check.result == CheckOutcome.PASSED
            and check.freshness == Freshness.CURRENT
        )
        if not applies:
            return
        pins: tuple[SourcePin, ...] = tuple(
            source
            for source in self.model.sources
            if isinstance(source, SourcePin) and source.id in check.source_ids
        )
        valid: bool = False
        if len(pins) == 1:
            pin: SourcePin = pins[0]
            valid = (
                pin_has_evidence(pin)
                and check.source_ids == (pin.id,)
                and check.subject_refs == (SubjectRef(SubjectKind.SOURCE, pin.id),)
                and check.evaluated_scope == (pin.id,)
                and check.input_digest == source_pin_input_digest(pin)
            )
        if not valid:
            self.issues.append(
                ValidationIssue(
                    "source_check_input_mismatch",
                    check.id,
                    "input_digest",
                    "A current source check must bind the exact catalogue evidence and evaluated scope",
                )
            )

    def scope_and_analysis(self) -> None:
        object_id: UUID
        if self.model.scope is not None:
            for object_id in self.model.scope.selected_object_ids:
                self.reference(
                    None, "scope.selected_object_ids", object_id, {o.id for o in self.model.objects}
                )
        analysis: AnalysisSnapshot | None = self.model.analysis
        if analysis is None:
            return
        self.revision_refs(
            None,
            "analysis.requirement_refs",
            analysis.requirement_refs,
            {item.id: item.revision for item in self.model.requirements},
        )
        pin: SourcePin
        for pin in analysis.sources:
            self.pin(analysis.run_id, pin, field_prefix="analysis.sources")
        check_id: UUID
        for check_id in analysis.source_check_ids:
            self.reference(
                None, "analysis.source_check_ids", check_id, {c.id for c in self.model.checks}
            )

    def snapshot_links(self, snapshot: AnalysisSnapshot) -> None:
        selected_ids: set[UUID] = {ref.id for ref in snapshot.requirement_refs}
        question: AnalysisQuestion
        requirement_id: UUID
        for question in snapshot.questions:
            for requirement_id in question.requirement_ids:
                self.reference(
                    question.id, "analysis.questions.requirement_ids", requirement_id, selected_ids
                )
        self.snapshot_answer_links(snapshot)
        self.snapshot_risk_links(snapshot)

    def snapshot_answer_links(self, snapshot: AnalysisSnapshot) -> None:
        questions: tuple[AnalysisQuestion, ...] = (*snapshot.questions, *snapshot.question_history)
        question_ids: set[UUID] = {question.id for question in questions}
        question_pairs: set[tuple[UUID, int]] = {
            (question.id, question.revision) for question in questions
        }
        risks: dict[UUID, AnalysisRisk] = {risk.id: risk for risk in snapshot.risks}
        answer: AnalysisAnswer
        for answer in snapshot.answers:
            self.snapshot_answer_question(answer, question_ids, question_pairs)
            if answer.risk_id is not None:
                self.reference(
                    answer.decision_id, "analysis.answers.risk_id", answer.risk_id, risks
                )
                risk: AnalysisRisk | None = risks.get(answer.risk_id)
                if risk is not None and risk.decision_id != answer.decision_id:
                    self.issues.append(
                        ValidationIssue(
                            "association_mismatch",
                            answer.decision_id,
                            "analysis.answers.risk_id",
                            "Risk belongs to another answer",
                        )
                    )

    def snapshot_answer_question(
        self,
        answer: AnalysisAnswer,
        question_ids: set[UUID],
        question_pairs: set[tuple[UUID, int]],
    ) -> None:
        self.reference(
            answer.decision_id, "analysis.answers.question_id", answer.question_id, question_ids
        )
        if (
            answer.question_id in question_ids
            and (answer.question_id, answer.question_revision) not in question_pairs
        ):
            self.issues.append(
                ValidationIssue(
                    "revision_mismatch",
                    answer.decision_id,
                    "analysis.answers.question_revision",
                    "Referenced question revision is absent from the frozen snapshot",
                )
            )

    def snapshot_risk_links(self, snapshot: AnalysisSnapshot) -> None:
        answers: dict[UUID, AnalysisAnswer] = {
            answer.decision_id: answer for answer in snapshot.answers
        }
        risk: AnalysisRisk
        for risk in snapshot.risks:
            self.reference(risk.id, "analysis.risks.decision_id", risk.decision_id, answers)
            answer: AnalysisAnswer | None = answers.get(risk.decision_id)
            if answer is not None and answer.risk_id != risk.id:
                self.issues.append(
                    ValidationIssue(
                        "association_mismatch",
                        risk.id,
                        "analysis.risks.decision_id",
                        "Answer does not link to this risk",
                    )
                )


def validate_v11(model: ArchitectureModel) -> tuple[ValidationIssue, ...]:
    validator: RuntimeValidator = RuntimeValidator(model)
    validator.catalogue()
    validator.checks_and_decisions()
    validator.scope_and_analysis()
    if model.analysis is not None:
        validator.snapshot_links(model.analysis)
    return tuple(validator.issues)

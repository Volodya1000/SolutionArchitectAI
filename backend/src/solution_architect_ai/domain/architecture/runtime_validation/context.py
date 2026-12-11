from collections.abc import Iterable
from uuid import UUID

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
)


class RuntimeValidationContext:
    """Frozen model indexes and explicitly accumulated diagnostics for one validation."""

    def __init__(self, model: ArchitectureModel) -> None:
        self.model: ArchitectureModel = model
        self.issues: list[ValidationIssue] = []
        self.subjects: dict[SubjectKind, dict[UUID, int]] = {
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
        ref: SubjectRef
        for ref in refs:
            self.revision_refs(
                owner, field, (ref,), self.subjects[ref.kind], allow_historical=allow_historical
            )

    def quality(self, owner: UUID, quality: Quality) -> None:
        check_id: UUID
        for check_id in quality.check_ids:
            self.reference(owner, "quality.check_ids", check_id, self.subjects[SubjectKind.CHECK])

    def provenance(self, owner: UUID, provenance: Provenance) -> None:
        self.subject_refs(
            owner, "provenance.subject_refs", provenance.subject_refs, allow_historical=True
        )
        self.revision_refs(
            owner,
            "provenance.requirement_refs",
            provenance.requirement_refs,
            self.subjects[SubjectKind.REQUIREMENT],
            allow_historical=True,
        )
        self.revision_refs(
            owner,
            "provenance.rule_refs",
            provenance.rule_refs,
            self.subjects[SubjectKind.RULE],
            allow_historical=True,
        )
        self.revision_refs(
            owner,
            "provenance.decision_refs",
            provenance.decision_refs,
            self.subjects[SubjectKind.DECISION],
            allow_historical=True,
        )

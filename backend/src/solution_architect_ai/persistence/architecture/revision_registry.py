from dataclasses import replace
from hashlib import sha256
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import Missing, StoredDataCorrupt
from solution_architect_ai.application.models.outbound.analysis_models import (
    RequirementInput,
    RuleInput,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Relationship,
)
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement
from solution_architect_ai.persistence.architecture.canonical import canonical_model
from solution_architect_ai.persistence.architecture.models import (
    RequirementRevisionRow,
    RuleRevisionRow,
)
from solution_architect_ai.persistence.models import WorkspaceRow
from solution_architect_ai.persistence.stored_data import read_stored_json_value


async def register_requirement_revision(
    session: AsyncSession, workspace_id: UUID, requirement: RequirementInput
) -> Requirement:
    await lock_workspace(session, workspace_id)
    canonical: Requirement = canonical_model(
        ArchitectureModel(workspace_id, "registry", requirements=(requirement.at_revision(1),))
    ).requirements[0]
    content: str = TypeAdapter(Requirement).dump_json(canonical).decode()
    digest: str = sha256(content.encode()).hexdigest()
    previous: RequirementRevisionRow | None = await session.scalar(
        select(RequirementRevisionRow)
        .where(
            RequirementRevisionRow.workspace_id == workspace_id,
            RequirementRevisionRow.requirement_id == requirement.id,
        )
        .order_by(RequirementRevisionRow.revision.desc())
        .limit(1)
    )
    if previous is not None and previous.content_digest == digest:
        return requirement.at_revision(previous.revision)
    revision: int = previous.revision + 1 if previous else 1
    session.add(
        RequirementRevisionRow(
            workspace_id=workspace_id,
            requirement_id=requirement.id,
            revision=revision,
            content_digest=digest,
            canonical_content=content,
        )
    )
    await session.flush()
    return requirement.at_revision(revision)


async def register_rule_revision(
    session: AsyncSession, workspace_id: UUID, rule: RuleInput
) -> ArchitectureRule:
    await lock_workspace(session, workspace_id)
    canonical: ArchitectureRule = canonical_model(
        ArchitectureModel(workspace_id, "registry", rules=(rule.at_revision(1),))
    ).rules[0]
    content: str = TypeAdapter(ArchitectureRule).dump_json(canonical).decode()
    digest: str = sha256(content.encode()).hexdigest()
    previous: RuleRevisionRow | None = await session.scalar(
        select(RuleRevisionRow)
        .where(RuleRevisionRow.workspace_id == workspace_id, RuleRevisionRow.rule_id == rule.id)
        .order_by(RuleRevisionRow.revision.desc())
        .limit(1)
    )
    if previous is not None and previous.content_digest == digest:
        return rule.at_revision(previous.revision)
    revision: int = previous.revision + 1 if previous else 1
    session.add(
        RuleRevisionRow(
            workspace_id=workspace_id,
            rule_id=rule.id,
            revision=revision,
            content_digest=digest,
            canonical_content=content,
        )
    )
    await session.flush()
    return rule.at_revision(revision)


async def lock_workspace(session: AsyncSession, workspace_id: UUID) -> None:
    if (
        await session.scalar(
            select(WorkspaceRow).where(WorkspaceRow.id == workspace_id).with_for_update()
        )
        is None
    ):
        raise Missing("workspace")


async def validate_registered_revisions(
    session: AsyncSession, workspace_id: UUID, model: ArchitectureModel, *, allow_next: bool = False
) -> tuple[ValidationIssue, ...]:
    canonical: ArchitectureModel = canonical_model(model)
    issues: list[ValidationIssue] = []
    requirement: Requirement
    for requirement in canonical.requirements:
        issue: ValidationIssue | None = await requirement_revision_issue(
            session, workspace_id, requirement, allow_next=allow_next
        )
        if issue is not None:
            issues.append(issue)
    rule: ArchitectureRule
    for rule in canonical.rules:
        issue = await rule_revision_issue(session, workspace_id, rule, allow_next=allow_next)
        if issue is not None:
            issues.append(issue)
    issues.extend(await source_fact_revision_issues(session, workspace_id, canonical))
    return tuple(issues)


async def source_fact_revision_issues(
    session: AsyncSession, workspace_id: UUID, model: ArchitectureModel
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    fact: ArchitectureObject | Relationship
    records: tuple[ArchitectureObject | Relationship, ...] = (*model.objects, *model.relationships)
    for fact in records:
        if fact.provenance.kind != "source_fact":
            continue
        evidence_ids: set[UUID] = set()
        reference: EntityRevision
        for reference in fact.provenance.requirement_refs:
            evidence_ids.update(
                await requirement_evidence_ids(session, workspace_id, model, reference)
            )
        if (
            not fact.provenance.requirement_refs
            or not fact.provenance.source_ids
            or not set(fact.provenance.source_ids).issubset(evidence_ids)
        ):
            issues.append(
                ValidationIssue(
                    "fact_evidence_mismatch",
                    fact.id,
                    "provenance.source_ids",
                    "Fact sources must belong to the exact referenced Requirement revisions",
                )
            )
    return tuple(issues)


async def requirement_evidence_ids(
    session: AsyncSession, workspace_id: UUID, model: ArchitectureModel, reference: EntityRevision
) -> set[UUID]:
    current: Requirement | None = next(
        (
            item
            for item in model.requirements
            if item.id == reference.id and item.revision == reference.revision
        ),
        None,
    )
    if current is not None:
        return {pin.id for pin in current.evidence}
    row: RequirementRevisionRow | None = await session.get(
        RequirementRevisionRow, (workspace_id, reference.id, reference.revision)
    )
    if row is None:
        return set()
    historical: Requirement = read_stored_json_value(
        TypeAdapter(Requirement),
        row.canonical_content,
        failure=StoredDataCorrupt("stored_requirement_revision_corrupt"),
    )
    return {pin.id for pin in historical.evidence}


async def requirement_revision_issue(
    session: AsyncSession, workspace_id: UUID, requirement: Requirement, *, allow_next: bool = False
) -> ValidationIssue | None:
    row: RequirementRevisionRow | None = await session.get(
        RequirementRevisionRow, (workspace_id, requirement.id, requirement.revision)
    )
    content: str = TypeAdapter(Requirement).dump_json(replace(requirement, revision=1)).decode()
    if row is not None:
        if row.canonical_content == content:
            return None
    else:
        latest: RequirementRevisionRow | None = await session.scalar(
            select(RequirementRevisionRow)
            .where(
                RequirementRevisionRow.workspace_id == workspace_id,
                RequirementRevisionRow.requirement_id == requirement.id,
            )
            .order_by(RequirementRevisionRow.revision.desc())
            .limit(1)
        )
        if permitted_new_revision(requirement.revision, content, latest, allow_next=allow_next):
            return None
    return ValidationIssue(
        "registered_revision_conflict",
        requirement.id,
        "revision",
        "Registered requirement revision has different content or the declared revision is absent",
    )


async def rule_revision_issue(
    session: AsyncSession, workspace_id: UUID, rule: ArchitectureRule, *, allow_next: bool = False
) -> ValidationIssue | None:
    row: RuleRevisionRow | None = await session.get(
        RuleRevisionRow, (workspace_id, rule.id, rule.revision)
    )
    content: str = TypeAdapter(ArchitectureRule).dump_json(replace(rule, revision=1)).decode()
    if row is not None:
        if row.canonical_content == content:
            return None
    else:
        latest: RuleRevisionRow | None = await session.scalar(
            select(RuleRevisionRow)
            .where(RuleRevisionRow.workspace_id == workspace_id, RuleRevisionRow.rule_id == rule.id)
            .order_by(RuleRevisionRow.revision.desc())
            .limit(1)
        )
        if permitted_new_revision(rule.revision, content, latest, allow_next=allow_next):
            return None
    return ValidationIssue(
        "registered_revision_conflict",
        rule.id,
        "revision",
        "Registered rule revision has different content or the declared revision is absent",
    )


def permitted_new_revision(
    revision: int,
    content: str,
    latest: RequirementRevisionRow | RuleRevisionRow | None,
    *,
    allow_next: bool,
) -> bool:
    if latest is None:
        return revision == 1
    return allow_next and revision == latest.revision + 1 and latest.canonical_content != content


async def register_model_revisions(
    session: AsyncSession, workspace_id: UUID, model: ArchitectureModel
) -> tuple[ValidationIssue, ...]:
    """Register only a consistent accepted model, preserving declared historical revisions."""
    await lock_workspace(session, workspace_id)
    canonical: ArchitectureModel = canonical_model(model)
    issues: tuple[ValidationIssue, ...] = await validate_registered_revisions(
        session, workspace_id, canonical, allow_next=True
    )
    if issues:
        return issues
    requirement: Requirement
    for requirement in canonical.requirements:
        if (
            await session.get(
                RequirementRevisionRow, (workspace_id, requirement.id, requirement.revision)
            )
            is None
        ):
            content: str = (
                TypeAdapter(Requirement).dump_json(replace(requirement, revision=1)).decode()
            )
            session.add(
                RequirementRevisionRow(
                    workspace_id=workspace_id,
                    requirement_id=requirement.id,
                    revision=requirement.revision,
                    content_digest=sha256(content.encode()).hexdigest(),
                    canonical_content=content,
                )
            )
    rule: ArchitectureRule
    for rule in canonical.rules:
        if await session.get(RuleRevisionRow, (workspace_id, rule.id, rule.revision)) is None:
            content = TypeAdapter(ArchitectureRule).dump_json(replace(rule, revision=1)).decode()
            session.add(
                RuleRevisionRow(
                    workspace_id=workspace_id,
                    rule_id=rule.id,
                    revision=rule.revision,
                    content_digest=sha256(content.encode()).hexdigest(),
                    canonical_content=content,
                )
            )
    await session.flush()
    return ()

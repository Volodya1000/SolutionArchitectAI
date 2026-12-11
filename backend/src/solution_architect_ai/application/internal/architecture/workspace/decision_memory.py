"""Resolve immutable acceptance evidence, never provenance inferred from similar prose."""

from dataclasses import dataclass, replace
from uuid import UUID

from solution_architect_ai.application.models.inbound.decision_memory_models import (
    DecisionMemoryEntry,
    DecisionOrigin,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.checks import Freshness
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.dependency_graph import (
    SubjectKey,
    Subjects,
    subject_inputs,
    subject_records,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    DecisionStatus,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.semantic_comparison import semantic_content
from solution_architect_ai.domain.requirements import EvidenceStatus


@dataclass(frozen=True)
class RecordedDecision:
    decision: Decision
    origin: DecisionOrigin
    subjects: Subjects


type OriginIndex = dict[EntityRevision, list[RecordedDecision]]


def origin_index(
    records: tuple[ProposalRecord, ...], version: int, codec: ArchitectureCodec
) -> OriginIndex:
    index: OriginIndex = {}
    record: ProposalRecord
    for record in records:
        for entry in _introduced_decisions(record, version, codec):
            index.setdefault(EntityRevision(entry.decision.id, entry.decision.revision), []).append(
                entry
            )
    return index


def _introduced_decisions(
    record: ProposalRecord, version: int, codec: ArchitectureCodec
) -> tuple[RecordedDecision, ...]:
    origin: DecisionOrigin | None = _receipt_origin(record, version)
    if origin is None:
        return ()
    candidate: ArchitectureModel | None = codec.decode(record.candidate_json or "").model
    base: ArchitectureModel | None = codec.decode(record.base_json).model
    if candidate is None or base is None:
        return ()
    previous_ids: set[UUID] = {item.id for item in base.decisions}
    subjects: Subjects = subject_records(candidate)
    return tuple(
        RecordedDecision(decision, origin, subjects)
        for decision in candidate.decisions
        if decision.id not in previous_ids
    )


def _receipt_origin(record: ProposalRecord, version: int) -> DecisionOrigin | None:
    if (
        record.view.accepted_version is None
        or record.view.accepted_version > version
        or record.view.decided_at is None
        or record.view.decision_actor_name is None
        or record.candidate_json is None
    ):
        return None
    return DecisionOrigin(
        proposal_id=record.view.proposal_id,
        chat_id=record.view.chat_id,
        message_id=record.view.message_id,
        request_text=record.view.request_text,
        created_at=record.view.created_at,
        decided_at=record.view.decided_at,
        actor_name=record.view.decision_actor_name,
    )


def recorded_decision(decision: Decision, index: OriginIndex) -> RecordedDecision | None:
    matches: list[RecordedDecision] = [
        entry
        for entry in index.get(EntityRevision(decision.id, decision.revision), [])
        if replace(
            decision,
            status=entry.decision.status,
            approval=entry.decision.approval,
            freshness=entry.decision.freshness,
        )
        == entry.decision
    ]
    return matches[0] if len(matches) == 1 else None


def _unchanged_dependencies(decision: Decision, current: Subjects, accepted: Subjects) -> bool:
    # Existing accepted candidates default to stale control status. Their receipt can
    # establish applicable grounds only while every transitive input remains identical.
    pending: list[SubjectKey] = list(subject_inputs(decision, accepted))
    seen: set[SubjectKey] = set()
    while pending:
        key: SubjectKey = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        if key not in current or key not in accepted:
            return False
        if semantic_content(current[key]) != semantic_content(accepted[key]):
            return False
        pending.extend(subject_inputs(accepted[key], accepted) - seen)
    return True


def decision_entry(
    model: ArchitectureModel, decision: Decision, recorded: RecordedDecision | None
) -> DecisionMemoryEntry:
    previous: Subjects = recorded.subjects if recorded else {}
    requirements: tuple[Requirement, ...] = _linked_revisions(
        model.requirements,
        tuple(value for value in previous.values() if isinstance(value, Requirement)),
        decision.requirement_refs,
    )
    rules: tuple[ArchitectureRule, ...] = _linked_revisions(
        model.rules,
        tuple(value for value in previous.values() if isinstance(value, ArchitectureRule)),
        decision.rule_refs,
    )
    known_sources: tuple[SourcePin, ...] = tuple(
        value for value in previous.values() if isinstance(value, SourcePin)
    )
    pins: dict[str, SourcePin] = {
        str(pin.id): pin
        for pin in (*model.sources, *known_sources)
        if isinstance(pin, SourcePin) and pin.id in decision.provenance.source_ids
    }
    linked: tuple[Requirement | ArchitectureRule, ...] = (*requirements, *rules)
    for value in linked:
        for pin in value.evidence:
            pins[str(pin.id)] = pin
    missing: list[str] = _missing_dependencies(model, decision, requirements, rules, pins)
    if recorded is None:
        missing.insert(0, "original_message_unrecorded")
    elif not _unchanged_dependencies(decision, subject_records(model), recorded.subjects):
        missing.append("accepted_dependencies_changed")
    display: DecisionDisplay = _decision_display(model, decision, requirements)
    return DecisionMemoryEntry(
        decision=decision,
        display_title=display.title,
        rationale=display.rationale,
        origin=recorded.origin if recorded else None,
        requirements=requirements,
        rules=rules,
        sources=tuple(pins[key] for key in sorted(pins)),
        missing_links=tuple(missing),
        applicable=decision.status == DecisionStatus.ACCEPTED
        and (decision.freshness == Freshness.CURRENT or recorded is not None)
        and not any(code != "original_message_unrecorded" for code in missing),
    )


def _linked_revisions[RecordT: Requirement | ArchitectureRule](
    current: tuple[RecordT, ...],
    previous: tuple[RecordT, ...],
    references: tuple[EntityRevision, ...],
) -> tuple[RecordT, ...]:
    records: dict[EntityRevision, RecordT] = {
        EntityRevision(value.id, value.revision): value for value in (*current, *previous)
    }
    return tuple(records[ref] for ref in references if ref in records)


def _missing_dependencies(
    model: ArchitectureModel,
    decision: Decision,
    requirements: tuple[Requirement, ...],
    rules: tuple[ArchitectureRule, ...],
    pins: dict[str, SourcePin],
) -> list[str]:
    missing: list[str] = []
    if len(requirements) != len(set(decision.requirement_refs)):
        missing.append("requirement_revision_unavailable")
    if len(rules) != len(set(decision.rule_refs)):
        missing.append("rule_revision_unavailable")
    if any(str(identifier) not in pins for identifier in decision.provenance.source_ids):
        missing.append("source_unavailable")
    records: Subjects = subject_records(model)
    if any(
        (ref.kind, ref.id) not in records
        or getattr(records[(ref.kind, ref.id)], "revision", 1) != ref.revision
        for ref in decision.subject_refs
    ):
        missing.append("subject_revision_unavailable")
    if not pins or any(
        pin.fragment_id is None
        or pin.quote is None
        or pin.evidence_status != EvidenceStatus.VERIFIED
        for pin in pins.values()
    ):
        missing.append("source_fragment_unavailable")
    return missing


@dataclass(frozen=True)
class DecisionDisplay:
    title: str
    rationale: str


def _decision_display(
    model: ArchitectureModel, decision: Decision, requirements: tuple[Requirement, ...]
) -> DecisionDisplay:
    if len(requirements) == 1 and len(decision.subject_refs) == 1:
        requirement: Requirement = requirements[0]
        ref: SubjectRef = decision.subject_refs[0]
        component: ArchitectureObject | None = next(
            (value for value in model.objects if value.id == ref.id), None
        )
        expected: str = (
            f"Component [{ref.id}] is responsible for requirement "
            f"[{requirement.id}] revision {requirement.revision}: {requirement.normalized_text}\n"
        )
        if ref.kind == SubjectKind.OBJECT and component and decision.proposal.startswith(expected):
            return DecisionDisplay(
                f"{component.name}: {requirement.code or requirement.normalized_text}",
                decision.proposal.removeprefix(expected),
            )
    if requirements:
        prefix: str = f"{requirements[0].code}: " if requirements[0].code else ""
        return DecisionDisplay(prefix + requirements[0].normalized_text, decision.proposal)
    return DecisionDisplay((decision.proposal.splitlines() or ["Решение"])[0], decision.proposal)

"""Only the active snapshot is rendered. The full model stays server-side for the diff."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import JsonValue

from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.serialization import (
    canonical_json,
    digest_text,
)
from solution_architect_ai.application.internal.architecture.sources.proposal_source import (
    source_view,
)
from solution_architect_ai.application.models.inbound.clarification_models import RiskView
from solution_architect_ai.application.models.inbound.first_design import PriorDesign
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAnalysisRef,
    ProposalEvidence,
)
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin


@dataclass(frozen=True)
class Ground:
    evidence: ProposalEvidence
    requirements: tuple[EntityRevision, ...]


@dataclass(frozen=True)
class FirstDesignContext:
    model: ArchitectureModel
    manifest_json: str
    grounds: dict[str, Ground]
    coverage: tuple[str, ...]

    @property
    def input_digest(self) -> str:
        return digest_text(self.manifest_json)


def active_requirements(model: ArchitectureModel) -> tuple[Requirement, ...]:
    snapshot: AnalysisSnapshot | None = model.analysis
    if not snapshot or not snapshot.requirement_refs or not snapshot.completed_at:
        raise ProposalBaseChanged()
    requirements: dict[EntityRevision, Requirement] = {
        EntityRevision(r.id, r.revision): r for r in model.requirements
    }
    sources: set[UUID] = {p.id for p in snapshot.sources}
    selected: list[Requirement] = []
    for ref in snapshot.requirement_refs:
        item: Requirement | None = requirements.get(ref)
        if not item or not item.evidence or any(pin.id not in sources for pin in item.evidence):
            raise ProposalBaseChanged()
        selected.append(item)
    return tuple(selected)


def effective_answers(snapshot: AnalysisSnapshot) -> tuple[AnalysisAnswer, ...]:
    current: set[tuple[UUID, int]] = {
        (q.id, q.revision) for q in snapshot.questions if q.status in {"answered", "assumed"}
    }
    return tuple(
        a
        for a in snapshot.answers
        if (a.question_id, a.question_revision) in current and a.resolution != "rejected"
    )


def _answer_ground(alias: str, answer: AnalysisAnswer, snapshot: AnalysisSnapshot) -> Ground:
    question: AnalysisQuestion = next(q for q in snapshot.questions if q.id == answer.question_id)
    refs: tuple[EntityRevision, ...] = tuple(
        r for r in snapshot.requirement_refs if r.id in answer.requirement_ids
    )
    pins: tuple[SourcePin, ...] = tuple(
        p
        for p in snapshot.sources
        if any(
            p.version_id == s.version_id
            and str(p.fragment_id) == s.fragment_id
            and p.quote == s.quote
            for s in question.sources
        )
    )
    reference: ProposalAnalysisRef = ProposalAnalysisRef(
        kind="answer",
        id=answer.operation_id,
        revision=answer.revision,
        run_id=snapshot.run_id,
        cycle=snapshot.cycle,
        question_id=question.id,
        question_revision=question.revision,
        decision_id=answer.decision_id,
        source_versions=answer.source_versions,
        answer_kind=answer.kind,
        status=answer.resolution,
        author=answer.author,
        created_at=answer.created_at,
        unverified_assumption=answer.assumption is not None and answer.resolution != "confirmed",
    )
    return Ground(
        ProposalEvidence(
            claim=question.text,
            ref=alias,
            kind="answer",
            entity_id=answer.operation_id,
            revision=answer.revision,
            quote=answer.text,
            sources=tuple(source_view(pin) for pin in pins),
            analysis_ref=reference,
            context_text=answer.basis,
        ),
        refs,
    )


def decision_manifest(
    answer: AnalysisAnswer, ground: Ground, aliases: dict[UUID, str]
) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = {
        "kind": answer.kind,
        "status": answer.resolution,
        "answer": answer.text,
        "basis": answer.basis,
        "question": ground.evidence.claim,
        "refs": [aliases[r.id] for r in ground.requirements],
        "verification": answer.assumption.verification_condition if answer.assumption else None,
    }
    if answer.scope is not None:
        payload["scope"] = answer.scope
    if answer.residual_question_id is not None:
        payload["open_remainder_question"] = str(answer.residual_question_id)
    return payload


def ordered_pins(item: Requirement) -> tuple[SourcePin, ...]:
    # Evidence is stored in identity order. Keep original lines together in the
    # verified reading order, including multi-line conditions in PDF tables.
    def position(pin: SourcePin) -> int:
        index: int = item.original_text.find(pin.quote or "")
        return index if index >= 0 else len(item.original_text)

    return tuple(sorted(item.evidence, key=position))


def _risk_manifest(
    snapshot: AnalysisSnapshot, mitigations: tuple[RiskView, ...]
) -> list[JsonValue]:
    updates: dict[UUID, str] = {r.id: r.mitigation for r in mitigations}
    return [
        [r.status, r.consequences, updates.get(r.id, r.mitigation)]
        for r in snapshot.risks
        if r.status == "open"
    ]


def first_context(
    model: ArchitectureModel,
    mitigations: tuple[RiskView, ...] = (),
    previous: PriorDesign | None = None,
) -> FirstDesignContext:
    snapshot: AnalysisSnapshot | None = model.analysis
    if snapshot is None:
        raise ProposalBaseChanged()
    selected: tuple[Requirement, ...] = active_requirements(model)
    grounds: dict[str, Ground] = {}
    facts: dict[str, JsonValue] = {}
    aliases: dict[UUID, str] = {}
    for index, item in enumerate(selected, 1):
        alias: str = f"R{index}"
        aliases[item.id] = alias
        grounds[alias] = Ground(
            ProposalEvidence(
                claim=item.normalized_text,
                ref=alias,
                kind="requirement",
                entity_id=item.id,
                revision=item.revision,
                quote=item.original_text,
                context_text=item.normalized_text,
                sources=tuple(source_view(pin) for pin in ordered_pins(item)),
            ),
            (EntityRevision(item.id, item.revision),),
        )
        facts[alias] = {
            "quotes": [p.quote for p in ordered_pins(item)],
            "revision": item.revision,
            "versions": list(dict.fromkeys(str(p.version_id) for p in item.evidence)),
            "analysis": item.normalized_text
            if item.normalized_text != item.original_text
            else None,
        }
    decisions: dict[str, JsonValue] = {}
    for index, answer in enumerate(effective_answers(snapshot), 1):
        alias = f"A{index}"
        grounds[alias] = _answer_ground(alias, answer, snapshot)
        decisions[alias] = decision_manifest(answer, grounds[alias], aliases)
    warnings: tuple[str, ...] = tuple(
        dict.fromkeys(w for r in selected for w in r.coverage.warnings)
    )
    warnings += tuple(
        f"Меры уточнены после импорта (редакция №{r.revision}). {r.consequences} — {r.mitigation}"
        for r in mitigations
    )
    manifest: str = canonical_json(
        {
            "contract": "initial-design/v1",
            **({"previous_design": previous.model_dump(mode="json")} if previous else {}),
            "analysis": snapshot.digest,
            "versions": {
                str(p.version_id): {
                    "document": p.original_name,
                    "sha256": p.sha256,
                    "parser": p.parser_version,
                    "parse": p.parse_digest,
                }
                for p in snapshot.sources
            },
            "requirements": facts,
            "decisions": decisions,
            "warnings": list(warnings),
            "risks": _risk_manifest(snapshot, mitigations),
            "open": [q.text for q in snapshot.questions if q.status == "open"],
            "rules": [
                {"text": rule.text, "exceptions": [e.text for e in rule.exceptions]}
                for rule in model.rules
            ],
        }
    )
    return FirstDesignContext(model, manifest, grounds, warnings)

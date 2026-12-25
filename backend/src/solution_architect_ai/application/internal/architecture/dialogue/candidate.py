"""Resolve scoped local keys and apply a single validated set of catalogue operations."""

import re
from dataclasses import dataclass, replace
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    merged_attributes,
)
from solution_architect_ai.application.internal.architecture.data.data_design import (
    put_flow_in_views,
)
from solution_architect_ai.application.internal.architecture.dialogue.connection_edit import (
    apply_connection_edit,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import DialogueContext
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    Ground,
)
from solution_architect_ai.application.internal.architecture.initial.validation import (
    require,
    unique,
)
from solution_architect_ai.application.internal.architecture.review.candidate_diff import (
    describe_candidate,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.internal.models.dialogue import (
    Change,
    ChangeResponse,
    DialogueResponse,
    DialogueReview,
    Explanation,
    ExplanationResponse,
    FlowEdit,
)
from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignQuestion,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.first_design import (
    DesignCall,
    DesignData,
    DesignItem,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.commands import PutObject
from solution_architect_ai.domain.architecture.common import Provenance, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    DecisionStatus,
    ObjectKind,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
)
from solution_architect_ai.domain.architecture.operations import apply_command, insert_decision


@dataclass(frozen=True)
class Operations:
    context: DialogueContext
    ids: dict[str, UUID]
    participants: set[str]
    datasets: set[str]
    calls: dict[str, set[str]]

    def provenance(
        self, refs: tuple[str, ...], purpose: str, author: UUID | None = None
    ) -> Provenance:
        grounds: tuple[Ground, ...] = tuple(self.context.grounds[k] for k in refs)
        return Provenance(
            "manual" if author else "ai",
            str(author) if author else "ArchitectureDesignAgent",
            source_ids=tuple(dict.fromkeys(s.id for g in grounds for s in g.evidence.sources)),
            requirement_refs=tuple(dict.fromkeys(r for g in grounds for r in g.requirements)),
            basis=(purpose, *(g.evidence.quote for g in grounds if g.evidence.analysis_ref)),
        )

    def object(self, item: DesignItem) -> ArchitectureObject:
        identifier: UUID = self.ids[item.key]
        old: ArchitectureObject | None = next(
            (o for o in self.context.model.objects if o.id == identifier), None
        )
        if isinstance(item, DesignData):
            require(
                item.owner in self.participants
                and (not item.storage or item.storage in self.participants),
                item.key,
                "Unknown owner or storage",
            )
            value: ArchitectureObject = old or ArchitectureObject(
                identifier,
                item.name,
                ObjectKind.DATA,
                self.provenance(item.refs, item.purpose),
                revision=0,
            )
            return replace(
                value,
                name=item.name,
                revision=value.revision + 1,
                owner_id=self.ids[item.owner],
                storage_id=self.ids[item.storage] if item.storage else None,
                attributes=merged_attributes(value.attributes, {"description": item.purpose}),
            )
        if old is None or old.name != item.name:
            raise EvidenceValidationFailure(
                item.key, "Participants must already exist and retain their names"
            )
        return replace(
            old,
            revision=old.revision + 1,
            attributes=merged_attributes(old.attributes, {"responsibility": item.purpose}),
        )

    def link(self, item: DesignCall | FlowEdit) -> Relationship:
        source: str = item.caller if isinstance(item, DesignCall) else item.source
        pair: set[str] = {source, item.target}
        require(
            len(pair) == 2 and pair <= self.participants,
            item.key,
            "Expected two distinct participant keys",
        )
        identifier: UUID = self.ids[item.key]
        old: Relationship | None = next(
            (r for r in self.context.model.relationships if r.id == identifier), None
        )
        kind: RelationshipKind = (
            RelationshipKind.INTERACTION
            if isinstance(item, DesignCall)
            else RelationshipKind.DATA_FLOW
        )
        link: Relationship = old or Relationship(
            identifier,
            item.name,
            kind,
            self.ids[source],
            self.ids[item.target],
            self.provenance(item.refs, item.purpose),
            revision=0,
        )
        require(
            (link.source_id, link.target_id) == (self.ids[source], self.ids[item.target]),
            item.key,
            "Preserve endpoints",
        )
        attrs: dict[str, str | None] = {"purpose": item.purpose}
        semantics: RelationshipSemantics = link.semantics
        if isinstance(item, FlowEdit):
            unique(item.data, item.key)
            require(set(item.data) <= self.datasets, item.key, "Unknown data")
            require(
                not item.call or self.calls.get(item.call) == pair,
                item.key,
                "Call must use the same two endpoints",
            )
            call_id: UUID | None = self.ids[item.call] if item.call else None
            require(
                semantics.interaction_id in {None, call_id},
                item.key,
                "Preserve the linked invocation",
            )
            semantics = replace(
                semantics,
                data_ids=tuple(self.ids[d] for d in item.data),
                access_mode=AccessMode(item.access),
                interaction_id=call_id,
            )
            if item.readiness:
                attrs["readiness"] = item.readiness
        return replace(
            link,
            name=item.name,
            revision=link.revision + 1,
            semantics=semantics,
            attributes=merged_attributes(link.attributes, attrs),
        )


def operations(context: DialogueContext, change: Change, namespace: UUID) -> Operations:
    model: ArchitectureModel = context.model
    keys: dict[UUID, str] = context.keys
    ids: dict[str, UUID] = {k: i for i, k in keys.items()}
    participants: set[str] = {
        keys[o.id] for o in model.objects if o.kind not in {ObjectKind.DATA, ObjectKind.INTERFACE}
    }
    datasets: set[str] = {keys[o.id] for o in model.objects if o.kind == ObjectKind.DATA}
    calls: dict[str, set[str]] = {
        keys[r.id]: {keys[r.source_id], keys[r.target_id]}
        for r in model.relationships
        if r.kind == RelationshipKind.INTERACTION
    }
    flows: set[str] = {
        keys[r.id] for r in model.relationships if r.kind == RelationshipKind.DATA_FLOW
    }
    allowed: dict[type[DesignItem], set[str]] = {
        DesignItem: participants,
        DesignData: datasets,
        DesignCall: set(calls),
        FlowEdit: flows,
    }
    unique(tuple(i.key for i in change.items()), "keys")
    for item in change.items():
        unique(item.refs, item.key)
        valid: set[str] = allowed[type(item)]
        if item.key not in ids and valid is not participants:
            require(item.key.startswith("new_"), item.key, "Unknown key. Prefix new keys with new_")
            ids[item.key] = uuid5(namespace, "dialogue/v1/" + item.key)
        else:
            require(item.key in valid, item.key, "Unknown key or wrong element type")
    datasets.update(d.key for d in change.datasets)
    calls.update({c.key: {c.caller, c.target} for c in change.calls})
    return Operations(context, ids, participants, datasets, calls)


def touched_keys(change: Change) -> set[str]:
    touched: set[str] = {i.key for i in change.items()}
    for c in change.calls:
        touched.update((c.caller, c.target))
    for f in change.flows:
        touched.update((f.source, f.target, *f.data))
        if f.call:
            touched.add(f.call)
    for d in change.datasets:
        touched.add(d.owner)
        if d.storage:
            touched.add(d.storage)
    return touched


def check_scope(context: DialogueContext, change: Change) -> None:
    selected: str = context.keys[context.command.subject_id]
    touched: set[str] = touched_keys(change)
    for link in context.model.relationships:
        if (
            link.id == context.command.subject_id
            and link.semantics.interaction_id
            and context.keys[link.semantics.interaction_id] in touched
        ):
            touched.add(selected)
    require(selected in touched, "subject", "The change must address the selected element")
    for d in change.datasets:
        require(
            not d.key.startswith("new_") or any(d.key in f.data for f in change.flows),
            d.key,
            "Unused data",
        )


def explanation_text(context: FirstDesignContext, answer: Explanation) -> str:
    """Render only known aliases. Keep the provider response intact for the audit."""
    names: dict[UUID, str] = {o.id: o.name for o in context.model.objects}
    names.update({r.id: r.name for r in context.model.relationships})
    labels: dict[str, str] = {}
    if isinstance(context, DialogueContext):
        labels.update({key: names[identifier] for identifier, key in context.keys.items()})
    for index, ref in enumerate(answer.refs, 1):
        code: re.Match[str] | None = re.match(
            r"\s*([A-Z]+-\d+)\b", context.grounds[ref].evidence.quote
        )
        labels[ref] = code[1] if code else f"основание №{index}"

    def label(match: re.Match[str]) -> str:
        key: str = match[0]
        require(key in labels, "answer", "Use participant names and cited evidence only")
        return labels[key]

    return re.sub(r"\b[odcfRA][1-9][0-9]*\b", label, answer.answer + "\n\n" + answer.limitation)


def validate_reply(
    response: DialogueResponse | ExplanationResponse | ChangeResponse, context: DialogueContext
) -> None:
    result: Change | Explanation | FirstDesignQuestion = response.result
    if isinstance(result, FirstDesignQuestion):
        return
    refs: tuple[str, ...] = result.references() if isinstance(result, Change) else result.refs
    require(
        bool(refs) and set(refs) <= context.grounds.keys(),
        "refs",
        "Expected active requirement or decision aliases",
    )
    require(
        isinstance(result, Explanation) == (context.command.intent == "explain"),
        "intent",
        "Wrong response for requested intent",
    )
    if isinstance(result, Explanation):
        explanation_text(context, result)
    if isinstance(result, Change):
        check_scope(context, result)
        ops: Operations = operations(context, result, context.command.operation_id)
        for item in (*result.participants, *result.datasets):
            ops.object(item)
        for link in result.links():
            ops.link(link)


def candidate(
    context: DialogueContext, change: Change, namespace: UUID, review: DialogueReview
) -> ArchitectureModel:
    ops: Operations = operations(context, change, namespace)
    model: ArchitectureModel = context.model
    subjects: list[SubjectRef] = []
    for item in (*change.participants, *change.datasets):
        obj: ArchitectureObject = ops.object(item)
        model = apply_command(model, PutObject(obj))
        subjects.append(SubjectRef(SubjectKind.OBJECT, obj.id, obj.revision))
    for operation in change.links():
        link: Relationship = ops.link(operation)
        model = put_flow_in_views(model, link, context.command.view_id, namespace)
        subjects.append(SubjectRef(SubjectKind.RELATIONSHIP, link.id, link.revision))
    # PutObject/PutRelationship protect original provenance from client edits. Only the
    # server can bind a new revision to verified active citations, never a model-provided ID.
    citations: dict[UUID, Provenance] = {
        ops.ids[item.key]: ops.provenance(item.refs, item.purpose, review.authors.get(item.key))
        for item in change.items()
    }
    model = replace(
        model,
        objects=tuple(
            replace(o, provenance=citations[o.id]) if o.id in citations else o
            for o in model.objects
        ),
        relationships=tuple(
            replace(r, provenance=citations[r.id]) if r.id in citations else r
            for r in model.relationships
        ),
    )
    provenance: Provenance = ops.provenance(
        change.references(), change.rationale, review.decision_author
    )
    if context.command.connection_edit is not None:
        model, contract = apply_connection_edit(context, model, review, provenance)
        if contract:
            subjects.append(SubjectRef(SubjectKind.OBJECT, contract.id, contract.revision))
    return insert_decision(
        model,
        Decision(
            uuid5(namespace, "dialogue/v1/decision"),
            "\n".join(
                (
                    change.rationale,
                    *(f"Допущение — {a}" for a in change.assumptions),
                    *(f"Открыто — {u}" for u in change.unknowns),
                )
            ),
            f"{change.alternative} {change.consequences}",
            provenance,
            status=DecisionStatus.ACCEPTED,
            requirement_refs=provenance.requirement_refs,
            subject_refs=tuple(subjects),
        ),
    )


def dialogue_preview(
    context: DialogueContext, response: DialogueResponse, namespace: UUID, codec: ArchitectureCodec
) -> DesignPreview:
    validate_reply(response, context)
    if isinstance(response.result, FirstDesignQuestion):
        return DesignPreview(DesignPreviewStatus.NEEDS_INPUT)
    if isinstance(response.result, Explanation):
        return DesignPreview(DesignPreviewStatus.ALREADY_ACCOUNTED)
    review: DialogueReview = (
        response if isinstance(response, DialogueReview) else DialogueReview(result=response.result)
    )
    return describe_candidate(
        context, candidate(context, response.result, namespace, review), namespace, codec, ()
    )

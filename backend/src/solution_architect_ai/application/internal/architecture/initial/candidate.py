"""Build the complete logical view without writing a catalogue or reserving revisions."""

from dataclasses import dataclass, replace
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    Ground,
)
from solution_architect_ai.application.internal.architecture.initial.validation import (
    validate_design,
)
from solution_architect_ai.application.internal.architecture.interactions.connection_settings import (
    configure_call,
)
from solution_architect_ai.application.internal.architecture.review.candidate_diff import (
    describe_candidate,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignBinding,
    DesignPreview,
)
from solution_architect_ai.application.models.inbound.first_design import (
    DesignItem,
    FirstDesign,
    FirstDesignBasis,
    FirstReview,
    Participant,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalView
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.common import Provenance, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    DecisionStatus,
    ObjectKind,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
    TaskArchitectureScope,
    View,
    ViewEdge,
    ViewFolder,
    ViewNode,
)


def allocate(namespace: UUID, key: str) -> UUID:
    return uuid5(namespace, f"initial-design/v1/{key}")


@dataclass(frozen=True)
class Assembly:
    context: FirstDesignContext
    review: FirstReview
    namespace: UUID
    ids: dict[str, UUID]

    def provenance(self, item: DesignItem) -> Provenance:
        grounds: tuple[Ground, ...] = tuple(self.context.grounds[r] for r in item.refs)
        edited: bool = item.key in self.review.edited
        return Provenance(
            "manual" if edited else "ai",
            str(self.review.author_id) if edited else "ArchitectureDesignAgent",
            source_ids=tuple(dict.fromkeys(s.id for g in grounds for s in g.evidence.sources)),
            requirement_refs=tuple(dict.fromkeys(r for g in grounds for r in g.requirements)),
            basis=(
                item.purpose,
                *(
                    f"{g.evidence.entity_id}: {g.evidence.quote}"
                    for g in grounds
                    if g.evidence.analysis_ref
                ),
            ),
        )

    def participant(self, item: Participant) -> ArchitectureObject:
        internal: bool = item.kind == "component"
        return ArchitectureObject(
            self.ids[item.key],
            item.name,
            ObjectKind.SYSTEM if item.kind == "external" else ObjectKind(item.kind),
            self.provenance(item),
            attributes=(
                Attribute("responsibility", item.purpose),
                Attribute("design_origin", item.origin),
            ),
            owner_id=self.ids[self.review.design.system.key] if internal else None,
        )

    def objects(self) -> tuple[ArchitectureObject, ...]:
        design: FirstDesign = self.review.design
        system: DesignItem = design.system
        return (
            ArchitectureObject(
                self.ids[system.key],
                system.name,
                ObjectKind.SYSTEM,
                self.provenance(system),
                attributes=(
                    Attribute("responsibility", system.purpose),
                    Attribute("design_origin", "proposed_new"),
                    Attribute("exclusions", design.exclusions),
                    Attribute("constraints", design.constraints),
                    Attribute("unknowns", design.unknowns),
                ),
            ),
            *(self.participant(p) for p in design.participants),
            *(
                ArchitectureObject(
                    self.ids[d.key],
                    d.name,
                    ObjectKind.DATA,
                    self.provenance(d),
                    attributes=(
                        Attribute("description", d.purpose),
                        Attribute("design_origin", "proposed_new"),
                    ),
                    owner_id=self.ids[d.owner],
                    storage_id=self.ids[d.storage] if d.storage else None,
                )
                for d in design.datasets
            ),
        )

    def relationships(self) -> tuple[Relationship, ...]:
        design: FirstDesign = self.review.design
        return (
            *(
                Relationship(
                    self.ids[c.key],
                    c.name,
                    RelationshipKind.INTERACTION,
                    self.ids[c.caller],
                    self.ids[c.target],
                    self.provenance(c),
                    attributes=(Attribute("purpose", c.purpose),),
                )
                for c in design.calls
            ),
            *(
                Relationship(
                    self.ids[f.key],
                    f.name,
                    RelationshipKind.DATA_FLOW,
                    self.ids[f.source],
                    self.ids[f.target],
                    self.provenance(f),
                    RelationshipSemantics(
                        data_ids=tuple(self.ids[k] for k in f.data),
                        access_mode=AccessMode(f.access),
                        interaction_id=self.ids[f.call] if f.call else None,
                    ),
                    attributes=(Attribute("purpose", f.purpose),),
                )
                for f in design.flows
            ),
        )

    def decisions(self) -> tuple[Decision, ...]:
        design: FirstDesign = self.review.design
        links: set[str] = {link.key for link in (*design.flows, *design.calls)}
        refs: dict[str, SubjectRef] = {
            k: SubjectRef(SubjectKind.RELATIONSHIP if k in links else SubjectKind.OBJECT, v)
            for k, v in self.ids.items()
        }
        provenance: Provenance = self.provenance(design.system)
        return (
            Decision(
                allocate(self.namespace, "decision/main"),
                design.rationale,
                f"{design.alternative} {design.consequences}",
                provenance,
                status=DecisionStatus.ACCEPTED,
                subject_refs=tuple(refs.values()),
                requirement_refs=provenance.requirement_refs,
            ),
            *(
                Decision(
                    allocate(self.namespace, f"assumption/{a.text}"),
                    f"Допущение: {a.text} Проверяет {a.responsible}. {a.verify} Риск: {a.risk}",
                    a.mitigation,
                    provenance,
                    status=DecisionStatus.ACCEPTED,
                    subject_refs=tuple(refs[k] for k in a.depends_on),
                )
                for a in design.assumptions
            ),
        )


def logical_view(
    view_id: UUID,
    folder_id: UUID,
    name: str,
    objects: tuple[ArchitectureObject, ...],
    links: tuple[Relationship, ...],
) -> View:
    nodes: dict[UUID, ViewNode] = {
        o.id: ViewNode(
            uuid5(view_id, str(o.id)),
            o.id,
            float(i % 3 * 320),
            float(i // 3 * 180),
            wrap_label=True,
        )
        for i, o in enumerate(objects)
    }
    return View(
        view_id,
        name,
        folder_id,
        "logical",
        nodes=tuple(nodes.values()),
        edges=tuple(
            ViewEdge(
                uuid5(view_id, str(r.id)),
                r.id,
                nodes[r.source_id].id,
                nodes[r.target_id].id,
                access_mode=r.semantics.access_mode,
            )
            for r in links
        ),
    )


def initial_preview(
    context: FirstDesignContext, view: ProposalView, review: FirstReview, codec: ArchitectureCodec
) -> DesignPreview:
    if not isinstance(view.requirement, FirstDesignBasis):
        raise ValueError("Initial design requires the full analysis")
    basis: FirstDesignBasis = view.requirement
    design: FirstDesign = review.design
    validate_design(design, context)
    ids: dict[str, UUID] = {
        i.key: allocate(basis.namespace, "item/" + i.key) for i in design.items()
    }
    assembly: Assembly = Assembly(context, review, basis.namespace, ids)
    objects: tuple[ArchitectureObject, ...] = assembly.objects()
    links: tuple[Relationship, ...] = assembly.relationships()
    selected: tuple[UUID, ...] = tuple(o.id for o in objects)
    folder: ViewFolder = ViewFolder(allocate(basis.namespace, "folder"), "Логические виды")
    projection: View = logical_view(
        allocate(basis.namespace, "view"), folder.id, design.system.name, objects, links
    )
    candidate: ArchitectureModel = replace(
        context.model,
        name=design.system.name,
        objects=objects,
        relationships=links,
        decisions=assembly.decisions()
        if context.model.objects
        else (*context.model.decisions, *assembly.decisions()),
        selected_object_ids=selected,
        scope=TaskArchitectureScope(
            view.task_id,
            design.system.name,
            context=context.model.scope.context if context.model.scope else (),
            selected_object_ids=selected,
        ),
        views=(projection,),
        folders=(folder,),
        tree_order=(folder.id, projection.id),
    )
    for settings in review.connections:
        candidate, _ = configure_call(candidate, ids[settings.call_key], settings)
    return describe_candidate(
        context,
        invalidate_changes(context.model, candidate),
        view.proposal_id,
        codec,
        tuple(DesignBinding(k, v) for k, v in ids.items()),
    )

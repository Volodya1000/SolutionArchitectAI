"""Synthetic exact review records; source I/O is tested separately from acceptance SQL."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from backend.test_helpers.proposals import running_record
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_selection import (
    focus_data_subject,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    preview_view,
    requirement_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_revision import (
    attach_previous_proposal,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.architecture.sketches.sketch_proposal_context import (
    attach_sketch,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    DesignAlternative,
    DesignCitation,
    DesignClaim,
    DesignProposal,
    DesignResponse,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
    PreviousProposal,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEdgeKind,
    SketchEvidence,
    SketchGraph,
    SketchKind,
    SketchNode,
    SketchNodeKind,
    SketchSource,
)
from solution_architect_ai.application.models.inbound.sketch_models import SketchView
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance, SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    TaskArchitectureScope,
    View,
    ViewFolder,
)
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


def acceptance_record(
    workspace_id: UUID, task_id: UUID, chat_id: UUID, head: str
) -> tuple[ProposalRecord, VerifiedProposalBase]:
    locator: SourceLocator = SourceLocator(LocatorKind.LINES, 1, 1)
    document_id: UUID = uuid4()
    version_id: UUID = uuid4()
    fragment_id: UUID = uuid4()
    pin: SourcePin = SourcePin(
        id=evidence_identity(
            document_id, version_id, "a" * 64, fragment_id, locator, "Load daily."
        ),
        document_id=document_id,
        version_id=version_id,
        sha256="a" * 64,
        fragment_id=fragment_id,
        locator=locator,
        quote="Load daily.",
        parser_version="test-1",
        parse_digest="b" * 64,
        evidence_status=EvidenceStatus.VERIFIED,
    )
    requirement: Requirement = Requirement(
        uuid4(),
        1,
        "R-01",
        RequirementCategory.FUNCTIONAL,
        "Load daily.",
        "Load daily.",
        "needs_review",
        evidence=(pin,),
    )
    owner: ArchitectureObject = ArchitectureObject(
        uuid4(), "Reporting", ObjectKind.SYSTEM, Provenance("manual", "architect")
    )
    component: ArchitectureObject = ArchitectureObject(
        uuid4(),
        "Loader",
        ObjectKind.COMPONENT,
        Provenance("manual", "architect", source_ids=(pin.id,), basis=("Load daily.",)),
        owner_id=owner.id,
        attributes=(Attribute("responsibility", "Load daily."),),
    )
    folder: ViewFolder = ViewFolder(uuid4(), "Logical")
    view: View = View(uuid4(), "Daily reporting", folder.id, "logical")
    model: ArchitectureModel = ArchitectureModel(
        workspace_id,
        "Reporting",
        objects=(owner, component),
        sources=(pin,),
        requirements=(requirement,),
        folders=(folder,),
        views=(view,),
        tree_order=(folder.id, view.id),
        scope=TaskArchitectureScope(task_id, "Task"),
    )
    return reviewed_record(model, requirement, view, component, chat_id, head)


def reviewed_record(
    model: ArchitectureModel,
    requirement: Requirement,
    view: View,
    component: ArchitectureObject,
    chat_id: UUID,
    head: str,
) -> tuple[ProposalRecord, VerifiedProposalBase]:
    assert model.scope is not None
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    context: DesignContext = build_context(
        model,
        EntityRevision(requirement.id, requirement.revision),
        view.id,
        "Assign daily loading.",
    )
    response: DesignResponse = acceptance_response(context, component.id)
    command: StartProposal = StartProposal(
        operation_id=uuid4(),
        request_text="Assign daily loading.",
        expected_version=1,
        expected_digest=sha256(codec.encode(model).encode()).hexdigest(),
        requirement_id=requirement.id,
        requirement_revision=requirement.revision,
        view_id=view.id,
        confirm_evidence=True,
    )
    pins: ProposalBasePins = ProposalBasePins(
        1,
        command.expected_digest,
        head,
        head,
        head,
        head,
        head,
        (EntityRevision(requirement.id, requirement.revision),),
    )
    pins_json: str = TypeAdapter(ProposalBasePins).dump_json(pins).decode()
    proposal_id: UUID = uuid4()
    candidate: DesignPreview = preview(context, response, proposal_id, codec)
    assert candidate.status == "ready"
    assert candidate.candidate is not None
    initial: ProposalView = ProposalView(
        proposal_id=proposal_id,
        message_id=proposal_id,
        task_id=model.scope.task_id,
        chat_id=chat_id,
        parent_proposal_id=None,
        request_text=command.request_text,
        status=ProposalStatus.RUNNING,
        base_version=1,
        base_digest=command.expected_digest,
        base_head=head,
        observed_head=head,
        input_digest=context.input_digest,
        requirement=requirement_view(requirement),
        view_id=view.id,
        author_name="Architect",
        created_at=datetime.now(UTC),
    )
    return ProposalRecord(
        ProposalState.from_view(preview_view(initial, response, candidate, pins_json, context)),
        command,
        codec.encode(model),
        pins_json,
        context.manifest_json,
        "{}",
        datetime.now(UTC) + timedelta(seconds=30),
        codec.encode(candidate.candidate),
        response.model_dump_json(),
    ), VerifiedProposalBase(model, pins)


def acceptance_response(context: DesignContext, component_id: UUID) -> DesignResponse:
    selected: str = next(a.alias for a in context.aliases if a.ref.kind == SubjectKind.REQUIREMENT)
    target: str = next(a.alias for a in context.aliases if a.ref.id == component_id)
    claim: DesignClaim = DesignClaim(
        statement="The loader owns daily loading.",
        evidence=(
            DesignCitation(ref=selected, quote="Load daily."),
            DesignCitation(ref=target, quote="Load daily."),
        ),
    )
    return DesignResponse(
        result=DesignProposal(
            tag="propose",
            requirement_ref=selected,
            choice=ReuseComponent(tag="reuse_component", existing_ref=target),
            rationale=claim,
            considered_candidates=(CandidateAssessment(existing_ref=target, reason=claim),),
            alternative=DesignAlternative(
                description="Create an independent loader.",
                consequences="Extra maintenance.",
                boundaries="Internal processing only.",
                evidence=tuple(claim.evidence),
            ),
            unknown_conditions=(),
        )
    )


def review_sketch(record: ProposalRecord, base: VerifiedProposalBase) -> SketchView:
    pin: SourcePin = base.model.requirements[0].evidence[0]
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S1", quote="Load daily."),)
    graph: SketchGraph = SketchGraph(
        kind=SketchKind.DATA_FLOW,
        title="Daily loading suggestion",
        nodes=(
            SketchNode(
                id="reporting",
                kind=SketchNodeKind.SYSTEM,
                label="Reporting",
                description="Reporting system",
                existing_object_id=base.model.objects[0].id,
                evidence=evidence,
            ),
            SketchNode(
                id="loader",
                kind=SketchNodeKind.COMPONENT,
                label="Loader",
                description="Daily loader",
                existing_object_id=base.model.objects[1].id,
                evidence=evidence,
            ),
        ),
        edges=(
            SketchEdge(
                id="load",
                source="reporting",
                target="loader",
                kind=SketchEdgeKind.FLOW,
                label="Daily data",
                evidence=evidence,
            ),
        ),
        sources=(SketchSource(ref="S1", text="Load daily.", pin=pin),),
    )
    identifier: UUID = uuid4()
    return SketchView(
        sketch_id=identifier,
        message_id=identifier,
        task_id=record.view.task_id,
        chat_id=record.view.chat_id,
        parent_sketch_id=None,
        version=1,
        source=DraftDiagramSource(version=base.pins.version, digest=base.pins.digest),
        revision_label="Frozen review source",
        model_digest=base.pins.digest,
        kind=SketchKind.DATA_FLOW,
        instruction="Discuss daily loading",
        graph=graph,
        puml="@startuml\nreporting --> loader\n@enduml",
        svg_digest=sha256(b"<svg/>").hexdigest(),
        created_at=record.view.created_at,
    )


def sketch_reviewed_record(
    record: ProposalRecord, base: VerifiedProposalBase, *, revised: bool
) -> tuple[ProposalRecord, SketchView]:
    sketch: SketchView = review_sketch(record, base)
    command: StartProposal = StartProposal.model_validate(
        record.command.model_dump()
        | {
            "operation_id": uuid4(),
            "source_sketch_id": sketch.sketch_id,
            "parent_proposal_id": record.view.proposal_id if revised else None,
            "feedback": "Keep the documented loader." if revised else None,
        }
    )
    context: DesignContext = build_context(
        base.model,
        EntityRevision(command.requirement_id, command.requirement_revision),
        command.view_id,
        command.request_text,
        command.feedback,
        command.design_scope,
    )
    context = focus_data_subject(context, command.data_subject_id)
    if revised:
        context = attach_previous_proposal(
            context,
            PreviousProposal(
                record.view.status,
                command.feedback or "",
                None,
                record.view.rationale,
                record.view.alternative,
                None,
                (),
                (),
            ),
        )
    context = attach_sketch(context, sketch, record.view.chat_id, base.pins.digest)
    identifier: UUID = uuid4()
    initial: ProposalView = ProposalView.model_validate(
        running_record(record).view.model_dump()
        | {
            "proposal_id": identifier,
            "message_id": identifier,
            "parent_proposal_id": command.parent_proposal_id,
            "feedback": command.feedback,
            "source_sketch_id": sketch.sketch_id,
            "input_digest": context.input_digest,
            "status": ProposalStatus.RUNNING,
        }
    )
    response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
    candidate: DesignPreview = preview(context, response, identifier, JsonArchitectureCodec())
    return replace(
        record,
        command=command,
        context_json=context.manifest_json,
        candidate_json=(
            JsonArchitectureCodec().encode(candidate.candidate)
            if candidate.candidate is not None
            else None
        ),
        state=ProposalState.from_view(
            preview_view(initial, response, candidate, record.pins_json, context)
        ),
    ), sketch


def add_unrelated_obligation(
    record: ProposalRecord, base: VerifiedProposalBase
) -> tuple[ProposalRecord, VerifiedProposalBase]:
    original: Requirement = base.model.requirements[0]
    old_pin: SourcePin = original.evidence[0]
    text: str = "Payroll records must be retained for seven years."
    pin: SourcePin = replace(
        old_pin,
        quote=text,
        id=evidence_identity(
            old_pin.document_id,
            old_pin.version_id,
            old_pin.sha256,
            old_pin.fragment_id,
            old_pin.locator,
            text,
        ),
    )
    unrelated: Requirement = replace(
        original,
        id=UUID(int=(1 << 128) - 1),
        code="Payroll retention",
        category=RequirementCategory.CONSTRAINT,
        original_text=text,
        normalized_text=text,
        evidence=(pin,),
    )
    model: ArchitectureModel = replace(
        base.model,
        requirements=(*base.model.requirements, unrelated),
        sources=(*base.model.sources, pin),
    )
    encoded: str = JsonArchitectureCodec().encode(model)
    pins: ProposalBasePins = replace(
        base.pins, version=base.pins.version + 1, digest=sha256(encoded.encode()).hexdigest()
    )
    return replace(
        record,
        base_json=encoded,
        pins_json=TypeAdapter(ProposalBasePins).dump_json(pins).decode(),
        command=StartProposal.model_validate(
            record.command.model_dump()
            | {"expected_version": pins.version, "expected_digest": pins.digest}
        ),
        state=ProposalState.from_view(
            ProposalView.model_validate(
                record.view.model_dump()
                | {"base_version": pins.version, "base_digest": pins.digest}
            )
        ),
    ), VerifiedProposalBase(model, pins)

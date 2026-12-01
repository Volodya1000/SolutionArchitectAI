"""Synthetic exact review records; source I/O is tested separately from acceptance SQL."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from solution_architect_ai.application.internal.architecture.design_context import build_context
from solution_architect_ai.application.internal.architecture.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposal_mapping import (
    preview_view,
    requirement_view,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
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
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
    StartProposal,
)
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
        status="running",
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
        preview_view(initial, response, candidate, pins_json, context),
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
        evidence=[
            DesignCitation(ref=selected, quote="Load daily."),
            DesignCitation(ref=target, quote="Load daily."),
        ],
    )
    return DesignResponse(
        result=DesignProposal(
            tag="propose",
            requirement_ref=selected,
            choice=ReuseComponent(tag="reuse_component", existing_ref=target),
            rationale=claim,
            considered_candidates=[CandidateAssessment(existing_ref=target, reason=claim)],
            alternative=DesignAlternative(
                description="Create an independent loader.",
                consequences="Extra maintenance.",
                boundaries="Internal processing only.",
                evidence=claim.evidence,
            ),
            unknown_conditions=[],
        )
    )

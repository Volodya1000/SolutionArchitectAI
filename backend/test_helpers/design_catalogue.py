from typing import Final
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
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
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Provenance,
    TaskArchitectureScope,
    View,
    ViewFolder,
    ViewNode,
)
from solution_architect_ai.domain.architecture.requirements import (
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory

NAMESPACE: Final[UUID] = UUID("3558519b-3116-4586-ad62-8532b62df208")


def identifier(name: str) -> UUID:
    return uuid5(NAMESPACE, name)


def model_fixture() -> ArchitectureModel:
    locator: SourceLocator = SourceLocator(LocatorKind.LINES, 1, 1)
    pin: SourcePin = SourcePin(
        id=evidence_identity(
            identifier("doc"),
            identifier("version"),
            "a" * 64,
            identifier("fragment"),
            locator,
            "Load sales daily.",
        ),
        document_id=identifier("doc"),
        version_id=identifier("version"),
        sha256="a" * 64,
        fragment_id=identifier("fragment"),
        locator=locator,
        quote="Load sales daily.",
        parser_version="test-1",
        parse_digest="b" * 64,
        evidence_status=EvidenceStatus.VERIFIED,
    )
    requirement: Requirement = Requirement(
        identifier("req"),
        3,
        "R-X",
        RequirementCategory.FUNCTIONAL,
        "Load sales daily.",
        "Load sales daily.",
        "needs_review",
        evidence=(pin,),
    )
    owner: ArchitectureObject = ArchitectureObject(
        identifier("owner"), "Reporting", ObjectKind.SYSTEM, Provenance("manual", "architect")
    )
    component: ArchitectureObject = ArchitectureObject(
        identifier("component"),
        "Neutral A",
        ObjectKind.COMPONENT,
        Provenance("manual", "architect", source_ids=(pin.id,), basis=("Scheduled ingestion",)),
        attributes=(Attribute("responsibility", "Load sales daily."),),
        owner_id=owner.id,
    )
    other: ArchitectureObject = ArchitectureObject(
        identifier("other"),
        "Neutral B",
        ObjectKind.COMPONENT,
        Provenance("manual", "architect"),
        owner_id=owner.id,
        attributes=(Attribute("role", "user_query_serving"),),
    )
    folder: ViewFolder = ViewFolder(identifier("folder"), "Logical")
    view: View = View(
        identifier("view"),
        "Daily reporting",
        folder.id,
        "logical",
        nodes=(ViewNode(identifier("manual-node"), other.id, 67, 89, "Manual label"),),
    )
    return ArchitectureModel(
        identifier("workspace"),
        "Synthetic reporting",
        objects=(owner, component, other),
        sources=(pin,),
        requirements=(requirement,),
        folders=(folder,),
        views=(view,),
        tree_order=(folder.id, view.id),
        scope=TaskArchitectureScope(identifier("task"), "Task"),
    )


def context_fixture(model: ArchitectureModel | None = None) -> DesignContext:
    return build_context(
        model or model_fixture(),
        EntityRevision(identifier("req"), 3),
        identifier("view"),
        "Assign daily sales ingestion.",
    )


def alias_for(context: DesignContext, kind: SubjectKind, name: str) -> str:
    return next(
        item.alias
        for item in context.aliases
        if item.ref.kind == kind and item.ref.id == identifier(name)
    )


def response_fixture(context: DesignContext) -> DesignResponse:
    selected: str = alias_for(context, SubjectKind.REQUIREMENT, "req")
    component: str = alias_for(context, SubjectKind.OBJECT, "component")
    claim: DesignClaim = DesignClaim(
        statement="Existing component has the documented responsibility.",
        evidence=(
            DesignCitation(ref=selected, quote="Load sales daily."),
            DesignCitation(ref=component, quote="Load sales daily."),
        ),
    )
    return DesignResponse(
        result=DesignProposal(
            tag="propose",
            requirement_ref=selected,
            choice=ReuseComponent(tag="reuse_component", existing_ref=component),
            rationale=claim,
            considered_candidates=(CandidateAssessment(existing_ref=component, reason=claim),),
            alternative=DesignAlternative(
                description="Create a separately operated internal loader.",
                consequences="Adds an independently deployed component and maintenance cost.",
                boundaries="No external systems or interfaces are added.",
                evidence=tuple(claim.evidence),
            ),
            unknown_conditions=(),
        )
    )

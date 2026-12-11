from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from solution_architect_ai.application.internal.architecture.analysis.analysis_mapping import (
    requirement_input,
    snapshot_model,
    source_catalogue,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationView,
    CompletedCycle,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    CoverageView,
    ExtractionProgress,
    ExtractionView,
    LocatorView,
    RequirementView,
    SourceRef,
    StoredModelProfile,
)
from solution_architect_ai.application.models.outbound.analysis_models import AnalysisSnapshotInput
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.domain.runs import RunStatus


@pytest.fixture(name="selection")
def selection_fixture() -> AnalysisSnapshotInput:
    locator: SourceLocator = SourceLocator(LocatorKind.LINES, 1, 1)
    pin: SourcePin = SourcePin(
        evidence_identity(UUID(int=1), UUID(int=2), "a" * 64, UUID(int=3), locator, "Retain sales"),
        UUID(int=1),
        UUID(int=2),
        "a" * 64,
        fragment_id=UUID(int=3),
        locator=locator,
        quote="Retain sales",
        parser_version="documents-v1",
        parse_digest="b" * 64,
        media_type="text/plain",
        original_name="sales.txt",
        size_bytes=12,
    )
    requirement: RequirementView = RequirementView(
        id=UUID(int=4),
        category=RequirementCategory.FUNCTIONAL,
        original_text="Original requirement",
        normalized_text="Normalized requirement",
        sources=[
            SourceRef(
                file_id=pin.document_id,
                version_id=pin.version_id,
                sha256=pin.sha256,
                fragment_id=str(pin.fragment_id),
                quote="Retain sales",
                status=EvidenceStatus.VERIFIED,
                reason=None,
                locator=LocatorView(kind="lines", start=1, end=1, section="", path=""),
            )
        ],
    )
    profile: StoredModelProfile = StoredModelProfile.model_validate(
        LLMSettings().model_dump(mode="json", exclude={"api_key"})
    )
    extraction: ExtractionView = ExtractionView(
        id=UUID(int=5),
        status=RunStatus.COMPLETED,
        progress=ExtractionProgress(),
        error_code=None,
        created_at=datetime(2026, 11, 29, tzinfo=UTC),
        model=profile.model,
        model_profile=profile,
        coverage=CoverageView(complete=True, total_fragments=1, processed_fragments=1),
        requirements=[requirement],
        contract_version="extraction-1",
        prompt_version="test",
    )
    clarification: ClarificationView = ClarificationView(
        run_id=extraction.id,
        history_id=UUID(int=6),
        initialized=True,
        requirements=[requirement],
        completed_cycles=[
            CompletedCycle(
                cycle=0,
                completed_at=extraction.created_at,
                decision_ids=[],
                requirements=[requirement],
            )
        ],
    )
    return AnalysisSnapshotInput(extraction, clarification, (pin,), "c" * 64)


def selected_requirements(
    selection: AnalysisSnapshotInput, requirements: list[RequirementView], cycle: int
) -> AnalysisSnapshotInput:
    completion: CompletedCycle = CompletedCycle(
        cycle=cycle,
        completed_at=selection.extraction.created_at + timedelta(seconds=cycle),
        decision_ids=[],
        requirements=requirements,
    )
    clarification: ClarificationView = selection.clarification.model_copy(
        update={
            "cycle": cycle,
            "requirements": requirements,
            "completed_cycles": [
                item for item in selection.clarification.completed_cycles if item.cycle != cycle
            ]
            + [completion],
        }
    )
    return replace(
        selection,
        extraction=selection.extraction.model_copy(update={"requirements": requirements}),
        clarification=clarification,
    )


@pytest.mark.parametrize(
    ("category", "new_category"),
    [
        (RequirementCategory.DATA, RequirementCategory.FUNCTIONAL),
        (RequirementCategory.STAKEHOLDER, RequirementCategory.FUNCTIONAL),
        (RequirementCategory.SYSTEM_BOUNDARY, RequirementCategory.FUNCTIONAL),
        (RequirementCategory.FUNCTIONAL, RequirementCategory.DATA),
        (RequirementCategory.FUNCTIONAL, RequirementCategory.STAKEHOLDER),
        (RequirementCategory.FUNCTIONAL, RequirementCategory.SYSTEM_BOUNDARY),
    ],
)
def test_category_changes_preserve_requirement_identity_evidence_and_model_role(
    selection: AnalysisSnapshotInput,
    category: RequirementCategory,
    new_category: RequirementCategory,
) -> None:
    original: RequirementView = selection.clarification.requirements[0].model_copy(
        update={"category": category}, deep=True
    )
    selection = selected_requirements(selection, [original], 0)
    first: Requirement = requirement_input(original, selection).at_revision(1)
    base: ArchitectureModel = ArchitectureModel(UUID(int=10), "Accepted analysis")
    initial: ArchitectureModel = snapshot_model(base, selection, (first,), ())
    changed: RequirementView = original.model_copy(update={"category": new_category})
    selection = selected_requirements(selection, [changed], 1)
    second: Requirement = requirement_input(changed, selection).at_revision(2)
    current: ArchitectureModel = snapshot_model(initial, selection, (second,), ())
    assert first == replace(second, revision=1, category=category)
    assert (second.id, second.revision, second.category) == (original.id, 2, new_category)
    assert (second.original_text, second.normalized_text) == (
        "Original requirement",
        "Normalized requirement",
    )
    assert len(second.evidence) == 1
    assert second.evidence[0].id == selection.sources[0].id
    assert second.evidence[0].quote == "Retain sales"
    assert second.evidence[0].evidence_status == EvidenceStatus.VERIFIED
    assert current.requirements == (second,)
    assert initial.requirements == (first,)
    assert current.objects == initial.objects == ()
    assert current.analysis is not None
    assert [(ref.id, ref.revision) for ref in current.analysis.requirement_refs] == [
        (original.id, 2)
    ]


@pytest.mark.parametrize("reverse", [False, True])
def test_shared_pin_keeps_each_requirements_own_verification_annotation(
    selection: AnalysisSnapshotInput, reverse: bool
) -> None:
    unverified: RequirementView = selection.clarification.requirements[0].model_copy(deep=True)
    unverified.sources[0].status = EvidenceStatus.UNVERIFIED
    unverified.sources[0].reason = "Review pending"
    verified: RequirementView = selection.clarification.requirements[0].model_copy(
        update={"id": UUID(int=7)}, deep=True
    )
    inputs: list[RequirementView] = [verified, unverified] if reverse else [unverified, verified]
    pins: tuple[SourcePin, ...] = tuple(
        replace(
            selection.sources[0],
            evidence_status=item.sources[0].status,
            evidence_reason=item.sources[0].reason,
        )
        for item in inputs
    )
    catalogue: tuple[SourcePin, ...] = source_catalogue(pins)
    assert len(catalogue) == 1
    assert catalogue[0].evidence_status == EvidenceStatus.UNVERIFIED
    assert catalogue[0].evidence_reason == "Review pending"
    selection = selected_requirements(replace(selection, sources=catalogue), inputs, 0)
    requirements: tuple[Requirement, ...] = tuple(
        requirement_input(item, selection).at_revision(1) for item in inputs
    )
    model: ArchitectureModel = snapshot_model(
        ArchitectureModel(UUID(int=10), "Accepted"), selection, requirements, ()
    )
    records: dict[UUID, Requirement] = {item.id: item for item in model.requirements}
    assert set(records) == {unverified.id, verified.id}
    assert records[unverified.id].evidence[0].evidence_status == EvidenceStatus.UNVERIFIED
    assert records[unverified.id].evidence[0].evidence_reason == "Review pending"
    assert records[verified.id].evidence[0].evidence_status == EvidenceStatus.VERIFIED
    assert records[verified.id].evidence[0].evidence_reason is None
    assert records[unverified.id].evidence[0].id == records[verified.id].evidence[0].id
    assert model.sources == selection.sources

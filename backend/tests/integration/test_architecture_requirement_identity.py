from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import TypeAdapter
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
)

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from solution_architect_ai.application.models.analysis_models import (
    AnalysisArtifactView,
)
from solution_architect_ai.application.models.architecture_dto import DraftView
from solution_architect_ai.application.models.clarification_models import (
    CompletedCycle,
)
from solution_architect_ai.application.models.extraction_models import (
    ExtractionView,
    RequirementView,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
)
from solution_architect_ai.domain.architecture.requirements import (
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.persistence.architecture.models import (
    RequirementRevisionRow,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
)
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
WORKSPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000004")
TASK: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")
DRAFT_URL: Final[str] = f"/api/tasks/{TASK}/architecture-draft"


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
async def test_all_accepted_categories_remain_requirements_across_category_change(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
    category: RequirementCategory,
    new_category: RequirementCategory,
) -> None:
    selected: ExtractionView = (await complete_reporting_analysis(analysis_client))[1]
    # An accepted selection with just this category, independent of the ten-item fixture.
    requirement: RequirementView = selected.requirements[0].model_copy(deep=True)
    requirement.category = category
    selected.requirements = [requirement]
    await save_category_selection(analysis_sessions, selected, 0)
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_version": 0,
        "run_id": str(selected.id),
        "expected_cycle": 0,
        "expected_resume_version": 0,
    }
    first_response: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis", json=command
    )
    assert first_response.status_code == 200, first_response.text
    first: DraftView = DraftView.model_validate_json(first_response.content)
    assert first.model is not None
    assert len(first.model.requirements) == 1
    retained: Requirement = first.model.requirements[0]
    assert (
        retained.id,
        retained.revision,
        retained.category,
        retained.original_text,
        retained.normalized_text,
    ) == (requirement.id, 1, category, requirement.original_text, requirement.normalized_text)
    assert len(retained.evidence) == len(requirement.sources) == 1
    assert retained.evidence[0].quote == requirement.sources[0].quote
    assert first.model.objects == ()
    # Simulate a second genuinely completed accepted cycle, with the same requirement UUID.
    requirement = requirement.model_copy(update={"category": new_category})
    selected.requirements = [requirement]
    await save_category_selection(analysis_sessions, selected, 1)
    second_response: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis",
        json={**command, "operation_id": str(uuid4()), "expected_version": 1, "expected_cycle": 1},
    )
    assert second_response.status_code == 200, second_response.text
    second: DraftView = DraftView.model_validate_json(second_response.content)
    assert second.model is not None
    assert len(second.model.requirements) == 1
    assert (
        second.model.requirements[0].id,
        second.model.requirements[0].revision,
        second.model.requirements[0].category,
    ) == (requirement.id, 2, new_category)
    assert second.model.requirements[0].evidence == retained.evidence
    old: httpx.Response = await analysis_client.get(
        f"/api/tasks/{TASK}/architecture/analyses/{selected.id}/artifacts/A-01?cycle=0"
    )
    assert old.status_code == 200, old.text
    assert AnalysisArtifactView.model_validate_json(old.content).model.requirements == (retained,)
    session: AsyncSession
    async with analysis_sessions() as session:
        assert list(
            await session.scalars(
                select(RequirementRevisionRow.revision)
                .where(RequirementRevisionRow.requirement_id == requirement.id)
                .order_by(RequirementRevisionRow.revision)
            )
        ) == [1, 2]

    await assert_explicit_source_fact(analysis_client, second.model)


async def assert_explicit_source_fact(client: httpx.AsyncClient, model: ArchitectureModel) -> None:
    fact: ArchitectureObject = ArchitectureObject(
        uuid4(),
        "Explicit source fact",
        ObjectKind.DATA,
        Provenance(
            "source_fact",
            "Architect",
            source_ids=(model.requirements[0].evidence[0].id,),
            requirement_refs=(EntityRevision(model.requirements[0].id, 2),),
        ),
    )
    created: httpx.Response = await client.post(
        f"{DRAFT_URL}/commands",
        json={
            "expected_version": 2,
            "commands": [
                {
                    "kind": "put_object",
                    "architecture_object": TypeAdapter(ArchitectureObject).dump_python(
                        fact, mode="json"
                    ),
                }
            ],
        },
    )
    assert created.status_code == 200, created.text
    explicit: DraftView = DraftView.model_validate_json(created.content)
    assert explicit.validation.valid, explicit.validation
    assert explicit.model is not None
    assert explicit.model.requirements == model.requirements
    assert explicit.model.objects[0].id != model.requirements[0].id
    assert explicit.model.objects[0].provenance == fact.provenance


async def save_category_selection(
    sessions: async_sessionmaker[AsyncSession], selected: ExtractionView, cycle: int
) -> None:
    session: AsyncSession
    async with sessions() as session, session.begin():
        run: ClarificationRunRow | None = await session.get(ClarificationRunRow, selected.id)
        assert run is not None
        completed: list[CompletedCycle] = TypeAdapter(list[CompletedCycle]).validate_json(
            run.completed_json
        )
        accepted: CompletedCycle = completed[0].model_copy(
            update={"cycle": cycle, "requirements": selected.requirements}
        )
        run.completed_json = (
            TypeAdapter(list[CompletedCycle])
            .dump_json([item for item in completed if item.cycle != cycle] + [accepted])
            .decode()
        )
        run.cycle = cycle
        await session.execute(
            update(ExtractionRow)
            .where(ExtractionRow.id == selected.id)
            .values(snapshot_json=selected.model_dump_json())
        )


@pytest.mark.parametrize("reverse", [False, True])
async def test_shared_evidence_identity_does_not_promote_unverified_requirement_annotation(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
    reverse: bool,
) -> None:
    selected: ExtractionView = (await complete_reporting_analysis(analysis_client))[1]
    unverified: RequirementView = selected.requirements[0].model_copy(deep=True)
    unverified.sources[0].status = EvidenceStatus.UNVERIFIED
    unverified.sources[0].reason = "Review pending"
    verified: RequirementView = selected.requirements[0].model_copy(deep=True)
    verified.id = uuid4()
    verified.sources[0].status = EvidenceStatus.VERIFIED
    verified.sources[0].reason = None
    selected.requirements = [verified, unverified] if reverse else [unverified, verified]
    await save_category_selection(analysis_sessions, selected, 0)
    response: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(selected.id),
            "expected_cycle": 0,
            "expected_resume_version": 0,
        },
    )
    assert response.status_code == 200, response.text
    draft: DraftView = DraftView.model_validate_json(response.content)
    assert draft.model is not None
    records: dict[UUID, Requirement] = {item.id: item for item in draft.model.requirements}
    assert set(records) == {unverified.id, verified.id}
    assert records[unverified.id].evidence[0].id == records[verified.id].evidence[0].id
    assert records[unverified.id].evidence[0].evidence_status == EvidenceStatus.UNVERIFIED
    assert records[unverified.id].evidence[0].evidence_reason == "Review pending"
    assert records[verified.id].evidence[0].evidence_status == EvidenceStatus.VERIFIED
    assert len(draft.model.sources) == 1
    assert isinstance(draft.model.sources[0], SourcePin)
    assert draft.model.sources[0].evidence_status == EvidenceStatus.UNVERIFIED

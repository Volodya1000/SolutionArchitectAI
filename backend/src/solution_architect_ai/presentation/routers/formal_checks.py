from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka, inject
from fastapi import APIRouter, Depends, Request

from solution_architect_ai.application.models.inbound.formal_check_models import (
    CheckEvidenceSource,
    CheckJournal,
    CheckJournalSelection,
    ConfirmManualCoverage,
    ConfirmRiskVerification,
    FormalCheckReceipt,
    FormalCheckRun,
    ManualCoverageView,
    RiskVerificationView,
    StartFormalChecks,
)
from solution_architect_ai.application.protocols.inbound.formal_check_protocols import (
    ArchitectureChecks,
    TaskArchitectureCheckFactory,
)


@inject
async def checks_service(
    task_id: UUID, request: Request, factory: FromDishka[TaskArchitectureCheckFactory]
) -> ArchitectureChecks:
    return await factory.for_task(
        task_id,
        write=request.url.path.endswith(("/runs", "/manual-coverage", "/risk-verifications"))
        and request.method == "POST",
    )


Checks = Annotated[ArchitectureChecks, Depends(checks_service)]
router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}/architecture-checks",
    tags=["Architecture checks"],
    route_class=DishkaRoute,
)


@router.post("/runs", status_code=202)
async def start(body: StartFormalChecks, service: Checks) -> FormalCheckReceipt:
    return await service.start(body)


@router.get("/runs")
async def runs(service: Checks) -> tuple[FormalCheckRun, ...]:
    return await service.runs()


@router.get("/runs/{run_id}")
async def run(run_id: UUID, service: Checks) -> FormalCheckRun:
    return await service.run(run_id)


@router.post("/journal")
async def journal(body: CheckJournalSelection, service: Checks) -> CheckJournal:
    return await service.journal(body)


@router.post("/manual-coverage")
async def confirm(body: ConfirmManualCoverage, service: Checks) -> ManualCoverageView:
    return await service.confirm(body)


@router.post("/risk-verifications")
async def verify_risk(body: ConfirmRiskVerification, service: Checks) -> RiskVerificationView:
    return await service.verify_risk(body)


@router.get("/evidence-sources")
async def evidence_sources(version_id: UUID, service: Checks) -> tuple[CheckEvidenceSource, ...]:
    return await service.evidence_sources(version_id)

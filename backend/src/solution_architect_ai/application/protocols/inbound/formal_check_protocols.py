from typing import Protocol
from uuid import UUID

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


class ArchitectureChecks(Protocol):
    async def start(self, command: StartFormalChecks) -> FormalCheckReceipt: ...
    async def runs(self) -> tuple[FormalCheckRun, ...]: ...
    async def run(self, run_id: UUID) -> FormalCheckRun: ...
    async def journal(self, selection: CheckJournalSelection) -> CheckJournal: ...
    async def confirm(self, command: ConfirmManualCoverage) -> ManualCoverageView: ...
    async def verify_risk(self, command: ConfirmRiskVerification) -> RiskVerificationView: ...
    async def evidence_sources(self, version_id: UUID) -> tuple[CheckEvidenceSource, ...]: ...


class TaskArchitectureCheckFactory(Protocol):
    async def for_task(self, task_id: UUID, *, write: bool = False) -> ArchitectureChecks: ...

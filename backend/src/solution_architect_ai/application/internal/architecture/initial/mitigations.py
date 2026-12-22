"""Separate live mitigation revisions from the immutable imported analysis."""

from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.analysis.analysis_mapping import (
    snapshot_input_digest,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationView,
    RiskView,
)
from solution_architect_ai.application.models.outbound.analysis_models import AnalysisSnapshotInput
from solution_architect_ai.domain.architecture.analysis import AnalysisRisk, AnalysisSnapshot


def current_mitigations(
    snapshot: AnalysisSnapshot, current: AnalysisSnapshotInput
) -> tuple[RiskView, ...]:
    if current.input_digest == snapshot.digest:
        return ()
    frozen: dict[UUID, AnalysisRisk] = {risk.id: risk for risk in snapshot.risks}
    changes: list[RiskView] = []
    original: list[RiskView] = []
    for risk in current.clarification.risks:
        before: AnalysisRisk | None = frozen.get(risk.id)
        if before is None or risk.revision == 1 or risk.status != "open":
            original.append(risk)
            continue
        changes.append(risk)
        # The historical wire record has no risk revision. Only the initial
        # revision can be reconstructed unambiguously. Verify the entire digest.
        original.append(
            RiskView(
                id=risk.id,
                decision_id=risk.decision_id,
                consequences=risk.consequences,
                mitigation=before.mitigation,
                status=risk.status,
                resolution_reason=risk.resolution_reason,
            )
        )
    restored: ClarificationView = ClarificationView.model_validate(
        {**current.clarification.model_dump(), "risks": original}
    )
    recovered: AnalysisSnapshotInput = replace(current, clarification=restored, input_digest="")
    if not changes or snapshot_input_digest(recovered) != snapshot.digest:
        raise ProposalBaseChanged()
    return tuple(changes)

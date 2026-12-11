"""Reproduce immutable server acceptances before composing their proofs."""

from dataclasses import dataclass
from uuid import UUID, uuid5

from pydantic import TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design.component_candidate import (
    chosen_component,
)
from solution_architect_ai.application.internal.architecture.design.design_serialization import (
    digest_text,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_review_context import (
    proposal_context,
    saved_applicability,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.models.inbound.proposal_models import ProposalStatus
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


@dataclass(frozen=True)
class AcceptedAssignment:
    record: ProposalRecord
    base: ArchitectureModel
    candidate: ArchitectureModel
    context: DesignContext
    proposal: DesignProposal
    review: ApplicabilityReview | None

    @property
    def decision_id(self) -> UUID:
        return uuid5(
            self.record.view.task_id,
            f"component-responsibility/v1/{self.record.command.requirement_id}",
        )

    @property
    def component_id(self) -> UUID:
        return chosen_component(self.context, self.proposal, self.record.view.proposal_id).id


def accepted_assignment(record: ProposalRecord, codec: ArchitectureCodec) -> AcceptedAssignment:
    base: ArchitectureModel | None = codec.decode(record.base_json).model
    response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
    if (
        record.view.status != ProposalStatus.ACCEPTED
        or base is None
        or not isinstance(response.result, DesignProposal)
        or record.view.accepted_version != record.view.base_version + 1
    ):
        raise ArchitectureFailure(
            "applicability_review_untrusted", "Нет точного серверного принятия решения"
        )
    if base.scope is None or base.scope.task_id != record.view.task_id:
        raise ArchitectureFailure(
            "applicability_review_untrusted", "Область принятого решения изменилась"
        )
    candidate: ArchitectureModel = validated_candidate(
        record,
        VerifiedProposalBase(base, TypeAdapter(ProposalBasePins).validate_json(record.pins_json)),
        codec,
    )
    if digest_text(codec.encode(candidate)) != record.view.accepted_digest:
        raise ArchitectureFailure(
            "applicability_review_untrusted", "Digest принятого решения изменился"
        )
    return AcceptedAssignment(
        record,
        base,
        candidate,
        proposal_context(record, base),
        response.result,
        saved_applicability(record),
    )

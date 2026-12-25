from datetime import UTC, datetime
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.check_inputs import (
    CheckInputs,
)
from solution_architect_ai.application.models.inbound.check_models import CheckCommand, DeadlineRule
from solution_architect_ai.application.models.inbound.timeout_measurement import (
    HttpObservation,
    RequestMeasurement,
    TimeoutPlan,
)
from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.architecture.deadline import deadline_outcome
from solution_architect_ai.domain.architecture.model import AccessMode, Relationship
from solution_architect_ai.domain.architecture.request_timeout import (
    mentions_timeout,
    request_outcome,
)


def readiness_outcome(
    rule: DeadlineRule, inputs: CheckInputs, actual: str | None, *, verified: bool
) -> CheckOutcome:
    if mentions_timeout(inputs.pin.quote or "") or mentions_timeout(
        inputs.requirement.original_text
    ):
        raise ArchitectureFailure(
            "check_timeout_required", "Для тайм-аута вызова нужен отдельный замер."
        )
    return deadline_outcome(
        actual,
        rule.limit,
        rule.zone,
        inputs.flow.semantics.access_mode,
        AccessMode(rule.applies_to) if rule.applies_to else None,
        verified=verified,
    )


def timeout_plan(command: CheckCommand, inputs: CheckInputs, *, verified: bool) -> TimeoutPlan:
    call: Relationship | None = inputs.interaction
    if not verified or not inputs.pin.quote or not call or inputs.timeout_ms is None:
        raise ArchitectureFailure(
            "source_pin_unverifiable", "Не удалось подтвердить источник вызова."
        )
    names: dict[UUID, str] = {obj.id: obj.name for obj in inputs.objects}
    return TimeoutPlan(
        schema_version="request-timeout/1",
        task_id=command.task_id,
        requirement_id=inputs.requirement.id,
        revision=inputs.requirement.revision,
        source_id=inputs.pin.id,
        version_id=inputs.pin.version_id,
        document_sha256=inputs.pin.sha256,
        quote=inputs.pin.quote,
        flow_id=inputs.flow.id,
        interaction_id=call.id,
        caller_id=call.source_id,
        receiver_id=call.target_id,
        caller=names[call.source_id],
        receiver=names[call.target_id],
        dependency_digest=inputs.digest(),
        limit_ms=inputs.timeout_ms,
    )


def measured_outcome(
    plan: TimeoutPlan, sample: RequestMeasurement | None, operation_id: UUID
) -> CheckOutcome:
    if sample is None:
        return CheckOutcome.NOT_RUN
    if sample.plan != plan:
        raise ArchitectureFailure(
            "check_timeout_changed", "Привязка замера изменилась. Подготовьте новый план."
        )
    if sample.run_id != operation_id or sample.measured_at > datetime.now(UTC):
        raise ArchitectureFailure(
            "check_measurement_invalid", "Проверьте идентификатор и дату замера."
        )
    return request_outcome(
        plan.limit_ms,
        sample.elapsed_us,
        timed_out=sample.result.kind == "timeout",
        status_code=sample.result.status_code
        if isinstance(sample.result, HttpObservation)
        else None,
    )

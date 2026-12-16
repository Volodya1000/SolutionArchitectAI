from uuid import UUID

from solution_architect_ai.application.errors.brd_addendum_errors import BrdAddendumConflict
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    AddendumDecisionPin,
    AddendumRefinementBasis,
    AddendumRefinementPin,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView


def eligible_basis(item: AddendumBasis, version: DocumentVersionView) -> bool:
    return (
        item.decision.resolution != "rejected"
        and any(
            source.version_id == version.version_id and source.sha256 == version.sha256
            for source in item.question.sources
        )
        and any(
            source.version_id == version.version_id and source.sha256 == version.sha256
            for source in item.decision.source_versions
        )
    )


def select_basis(
    available: list[AddendumBasis],
    pins: list[AddendumDecisionPin],
    version: DocumentVersionView,
) -> list[AddendumBasis]:
    by_id: dict[UUID, AddendumBasis] = {item.decision.decision_id: item for item in available}
    selected: list[AddendumBasis] = []
    pin: AddendumDecisionPin
    for pin in sorted(pins, key=lambda item: str(item.decision_id)):
        basis: AddendumBasis | None = by_id.get(pin.decision_id)
        if basis is None or not eligible_basis(basis, version):
            raise BrdAddendumConflict("addendum_source_mismatch")
        if basis.decision.revision != pin.revision:
            raise BrdAddendumConflict("addendum_decision_changed")
        selected.append(basis)
    return selected


def prepare_text(basis: list[AddendumBasis], filename: str) -> str:
    sections: list[str] = [f"Дополнение к {filename}"]
    item: AddendumBasis
    for item in basis:
        decision: DecisionResult = item.decision
        label: str = "Допущение" if decision.kind == "assumption" else "Ответ архитектора"
        explanation: str = f"Основание: {decision.basis}"
        sections.append(f"{item.question.text}\n\n{label}: {decision.text}\n{explanation}")
        if decision.assumption is not None:
            details: AssumptionDetails = decision.assumption
            sections.append(
                f"Ответственный: {details.responsible}\n"
                f"Условие проверки: {details.verification_condition}\n"
                f"Последствия: {details.consequences}\n"
                f"Меры: {details.mitigation}"
            )
    return "\n\n".join(sections)


def select_refinements(
    available: list[AddendumRefinementBasis],
    pins: list[AddendumRefinementPin],
    version: DocumentVersionView,
) -> list[AddendumRefinementBasis]:
    by_id: dict[UUID, AddendumRefinementBasis] = {item.refinement.id: item for item in available}
    selected: list[AddendumRefinementBasis] = []
    for pin in sorted(pins, key=lambda item: str(item.refinement_id)):
        item: AddendumRefinementBasis | None = by_id.get(pin.refinement_id)
        if (
            item is None
            or item.refinement.revision != pin.revision
            or not eligible_refinement(item, version)
        ):
            raise BrdAddendumConflict("addendum_refinement_changed")
        selected.append(item)
    return selected


def eligible_refinement(item: AddendumRefinementBasis, version: DocumentVersionView) -> bool:
    return any(
        source.version_id == version.version_id and source.sha256 == version.sha256
        for source in item.refinement.basis.sources
    )


def refinement_text(basis: list[AddendumRefinementBasis]) -> str:
    return "\n\n".join(
        f"Согласованное уточнение (не цитата BRD): {item.refinement.content.text}\n"
        f"Причина: {item.refinement.content.reason}\n"
        f"Область: {item.refinement.content.scope}\n"
        f"Условия: {item.refinement.content.conditions}\n"
        f"Расхождение: {item.refinement.content.divergence}\n"
        f"Остаётся открытым: {item.refinement.content.open_remainder}"
        for item in basis
    )

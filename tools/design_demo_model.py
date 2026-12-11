"""Synthetic catalogue built from the application's genuinely imported analysis."""

from dataclasses import replace
from typing import Final
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.design.design_rules import (
    ROLE_VALIDATOR,
)
from solution_architect_ai.domain.architecture.common import (
    EntityRevision,
    Provenance,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    DecisionStatus,
    ObjectKind,
    SubjectKind,
    TaskArchitectureScope,
    View,
    ViewFolder,
    ViewNode,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    RuleFormalization,
    SourcePin,
)
from solution_architect_ai.domain.requirements import EvidenceStatus

DEMO_NAMESPACE: Final[UUID] = UUID("60000000-0000-4000-8000-000000000001")
DEMO_VERSION: Final[str] = "design-reporting-demo-v1"
DEMO_TITLE: Final[str] = "Предложение изменения — синтетическая отчётность"
VIEW_NAME: Final[str] = "Компоненты отчётности"


def demo_id(name: str) -> UUID:
    return uuid5(DEMO_NAMESPACE, name)


def is_demo_model(model: ArchitectureModel) -> bool:
    return model.scope is not None and Attribute("design_demo", DEMO_VERSION) in model.scope.context


def fact_requirement(model: ArchitectureModel, code: str) -> Requirement:
    matches: tuple[Requirement, ...] = tuple(
        requirement
        for requirement in model.requirements
        if any(
            pin.quote is not None
            and pin.quote.startswith(f"| {code} |")
            and pin.evidence_status == EvidenceStatus.VERIFIED
            for pin in requirement.evidence
        )
    )
    if len(matches) != 1:
        raise RuntimeError(
            f"Imported analysis must contain exactly one verified fact for {code}; "
            "use the documented deterministic fake profile or review the extraction result"
        )
    return matches[0]


def fact_pin(requirement: Requirement, code: str) -> SourcePin:
    return next(
        pin
        for pin in requirement.evidence
        if pin.quote is not None and pin.quote.startswith(f"| {code} |")
    )


def fact_provenance(requirement: Requirement, code: str) -> Provenance:
    pin: SourcePin = fact_pin(requirement, code)
    return Provenance(
        "source_fact",
        "Синтетический каталог демонстрации",
        source_ids=(pin.id,),
        basis=(pin.quote or "",),
        requirement_refs=(EntityRevision(requirement.id, requirement.revision),),
    )


def catalogue_objects(model: ArchitectureModel) -> tuple[ArchitectureObject, ...]:
    system: Requirement = fact_requirement(model, "CAT-SYSTEM")
    query: Requirement = fact_requirement(model, "CAT-QUERY")
    loader: Requirement = fact_requirement(model, "CAT-LOADER")
    return (
        ArchitectureObject(
            demo_id("system"),
            "Отчётность",
            ObjectKind.SYSTEM,
            fact_provenance(system, "CAT-SYSTEM"),
        ),
        ArchitectureObject(
            demo_id("query-service"),
            "Сервис запросов",
            ObjectKind.COMPONENT,
            fact_provenance(query, "CAT-QUERY"),
            owner_id=demo_id("system"),
            attributes=(
                Attribute("role", "user_query_serving"),
                Attribute(
                    "responsibility",
                    "Обслуживать запросы к готовым отчётам; не загружать продажи",
                ),
            ),
        ),
        ArchitectureObject(
            demo_id("sales-loader"),
            "Загрузчик продаж",
            ObjectKind.COMPONENT,
            fact_provenance(loader, "CAT-LOADER"),
            owner_id=demo_id("system"),
            attributes=(
                Attribute("role", "sales_ingestion"),
                Attribute(
                    "responsibility",
                    "Дневная загрузка продаж и догоняющая загрузка после сбоя",
                ),
                Attribute("deployment", "Независимое развёртывание и сопровождение"),
            ),
        ),
    )


def separation_rule(model: ArchitectureModel) -> ArchitectureRule:
    requirement: Requirement = fact_requirement(model, "ARCH-02")
    pin: SourcePin = fact_pin(requirement, "ARCH-02")
    return ArchitectureRule(
        demo_id("separation-rule"),
        1,
        "ARCH-02",
        pin.quote or "",
        "Разделить загрузку продаж и обслуживание запросов",
        True,
        evidence=(pin,),
        formalization=RuleFormalization(
            "formalized",
            "responsibility-roles/v1",
            "sales_ingestion|user_query_serving",
            ROLE_VALIDATOR,
            "1",
        ),
    )


def legacy_decision(model: ArchitectureModel) -> Decision:
    requirement: Requirement = fact_requirement(model, "R-06")
    pin: SourcePin = fact_pin(requirement, "R-06")
    return Decision(
        demo_id("legacy-recovery-decision"),
        "После восстановления источника догрузить пропущенные продажи без потерь.",
        "Отказаться от пропущенных продаж; этот вариант не сохраняет полноту отчётности.",
        Provenance(
            "manual",
            "Архитектор демонстрации",
            source_ids=(pin.id,),
            requirement_refs=(EntityRevision(requirement.id, requirement.revision),),
        ),
        status=DecisionStatus.ACCEPTED,
        requirement_refs=(EntityRevision(requirement.id, requirement.revision),),
        subject_refs=(SubjectRef(SubjectKind.OBJECT, demo_id("sales-loader")),),
    )


def build_demo_model(model: ArchitectureModel, task_id: UUID) -> ArchitectureModel:
    if is_demo_model(model):
        return model
    if model.analysis is None or model.objects or model.views or model.rules or model.decisions:
        raise RuntimeError(
            "Demo requires its imported analysis without an existing architecture catalogue"
        )
    selected: Requirement = fact_requirement(model, "R-01")
    return replace(
        model,
        name=DEMO_TITLE,
        objects=catalogue_objects(model),
        rules=(separation_rule(model),),
        decisions=(legacy_decision(model),),
        folders=(ViewFolder(demo_id("folder"), "Отчётность"),),
        views=(
            View(
                demo_id("view"),
                VIEW_NAME,
                demo_id("folder"),
                "logical",
                nodes=(
                    ViewNode(demo_id("system-visual"), demo_id("system"), 40, 40),
                    ViewNode(demo_id("query-visual"), demo_id("query-service"), 100, 120),
                ),
            ),
        ),
        tree_order=(demo_id("folder"), demo_id("view")),
        scope=TaskArchitectureScope(
            task_id,
            DEMO_TITLE,
            context=(
                Attribute("design_demo", DEMO_VERSION),
                Attribute(f"responsibility_role:{selected.id}", "sales_ingestion"),
            ),
        ),
    )

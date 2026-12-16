"""Deterministic design responses from the actual production context manifest.

This stdlib-only adapter is an engineering fixture, not a semantic acceptance
oracle. It uses explicit responsibility/role facts and asks when they do not
establish a unique choice. Names, requirement codes and fixed IDs are irrelevant.
"""

import json
import re
from dataclasses import dataclass
from typing import Literal, TypedDict

from tools.fake_llm.initial import initial_answer


@dataclass(frozen=True)
class CatalogFact:
    alias: str
    id: str
    kind: str
    text: str
    roles: tuple[str, ...]
    responsibilities: tuple[str, ...]


@dataclass(frozen=True)
class CatalogBasis:
    alias: str
    text: str


@dataclass(frozen=True)
class DesignManifest:
    requirement_alias: str
    requirement_text: str
    desired_role: str | None
    forbidden_roles: frozenset[str]
    components: tuple[CatalogFact, ...]
    owners: tuple[CatalogFact, ...]
    basis: tuple[CatalogBasis, ...]


class Citation(TypedDict):
    ref: str
    quote: str


class Claim(TypedDict):
    statement: str
    evidence: list[Citation]


class NeedsInput(TypedDict):
    tag: Literal["needs_input"]
    question: str
    gap: str
    dependent_decision: str
    available_evidence: list[Citation]


class ReuseComponent(TypedDict):
    tag: Literal["reuse_component"]
    existing_ref: str


class CreateComponent(TypedDict):
    tag: Literal["create_internal_component"]
    local_key: str
    name: str
    owner_ref: str
    responsibility: str
    necessity: str


class Assessment(TypedDict):
    existing_ref: str
    reason: Claim


class Alternative(TypedDict):
    description: str
    consequences: str
    boundaries: str
    evidence: list[Citation]


class Proposal(TypedDict):
    tag: Literal["propose"]
    requirement_ref: str
    choice: ReuseComponent | CreateComponent
    rationale: Claim
    considered_candidates: list[Assessment]
    alternative: Alternative
    unknown_conditions: list[str]


class FlowOperation(TypedDict):
    tag: Literal["upsert_data_flow"]
    local_key: str
    existing_ref: str | None
    name: str
    source_ref: str
    target_ref: str
    data_refs: list[str]
    access_mode: Literal["not_applicable", "read", "write", "read_write"]
    periodicity: str
    transfer_window: str
    readiness: str
    evidence: list[Citation]


class SetOperation(TypedDict):
    tag: Literal["upsert_data_set"]
    local_key: str
    existing_ref: None
    name: str
    owner_ref: str
    storage_ref: None
    periodicity: str
    readiness: str
    evidence: list[Citation]


class DataProposal(TypedDict):
    tag: Literal["propose_data_flow"]
    requirement_ref: str
    operations: list[FlowOperation | SetOperation]
    rationale: Claim
    alternative: Alternative
    unknown_conditions: list[str]


class DesignAnswer(TypedDict):
    result: Proposal | DataProposal | NeedsInput


def record(value: object) -> dict[str, object]:
    return (
        {key: item for key, item in value.items() if isinstance(key, str)}
        if isinstance(value, dict)
        else {}
    )


def records(value: object) -> tuple[dict[str, object], ...]:
    return tuple(record(item) for item in value) if isinstance(value, list) else ()


def strings(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value.strip() else ()
    return (
        tuple(item for item in value if isinstance(item, str) and item.strip())
        if isinstance(value, list)
        else ()
    )


def request_manifest(body: object) -> dict[str, object] | None:
    message: dict[str, object]
    for message in records(record(body).get("messages")):
        content: object = message.get("content")
        if not isinstance(content, str):
            continue
        try:
            payload: object = json.loads(content)
        except ValueError:
            continue
        candidate: dict[str, object] = record(payload)
        if candidate.get("context_version", candidate.get("contract")) in (
            "architecture-dialogue/v3",
            "initial-design/v1",
            "design-context-1",
            "design-context-revision-1",
            "design-context-data-1",
        ):
            return candidate
    return None


def declared_role(model: dict[str, object], requirement_id: str) -> str | None:
    values: set[str] = {
        str(item["value"])
        for item in records(record(model.get("scope")).get("context"))
        if item.get("name") == f"responsibility_role:{requirement_id}"
        and isinstance(item.get("value"), str)
    }
    return next(iter(values)) if len(values) == 1 else None


def forbidden_roles(model: dict[str, object], role: str | None) -> frozenset[str]:
    forbidden: set[str] = set()
    rule: dict[str, object]
    for rule in records(model.get("rules")):
        formalization: dict[str, object] = record(rule.get("formalization"))
        expression: object = formalization.get("expression")
        if (
            rule.get("mandatory") is True
            and formalization.get("validator_id") == "component-responsibility-separation/v1"
            and isinstance(expression, str)
        ):
            roles: set[str] = {item.strip() for item in expression.split("|") if item.strip()}
            if role in roles:
                forbidden.update(roles - {role})
    return frozenset(forbidden)


def catalog_fact(alias: dict[str, object], value: dict[str, object]) -> CatalogFact:
    responsibilities: tuple[str, ...] = tuple(
        fact
        for item in records(value.get("attributes"))
        if item.get("name") in {"responsibility", "responsibilities"}
        for fact in strings(item.get("value"))
    )
    responsibilities = (
        *responsibilities,
        *strings(record(value.get("provenance")).get("basis")),
    )
    return CatalogFact(
        str(alias["alias"]),
        str(value["id"]),
        str(value["kind"]),
        str(alias.get("text", "")),
        strings(alias.get("roles")),
        responsibilities,
    )


def parse_manifest(payload: dict[str, object]) -> DesignManifest | None:
    model: dict[str, object] = record(payload.get("model"))
    selected: dict[str, object] = record(payload.get("requirement_ref"))
    requirement_id: str = str(selected.get("id", ""))
    aliases: tuple[dict[str, object], ...] = records(payload.get("aliases"))
    requirement_alias: str = next(
        (
            str(item["alias"])
            for item in aliases
            if record(item.get("ref")).get("id") == requirement_id
            and record(item.get("ref")).get("kind") == "requirement"
            and item.get("analysis_ref") is None
        ),
        "",
    )
    requirement: dict[str, object] = next(
        (
            item
            for item in records(model.get("requirements"))
            if item.get("id") == requirement_id and item.get("revision") == selected.get("revision")
        ),
        {},
    )
    text: object = requirement.get("original_text")
    if not requirement_alias or not isinstance(text, str) or not text.strip():
        return None
    by_id: dict[str, dict[str, object]] = {
        str(item["id"]): item for item in records(model.get("objects"))
    }
    catalog: tuple[CatalogFact, ...] = tuple(
        catalog_fact(item, by_id[str(record(item.get("ref"))["id"])])
        for item in aliases
        if record(item.get("ref")).get("kind") == "object"
        and str(record(item.get("ref")).get("id")) in by_id
    )
    role: str | None = declared_role(model, requirement_id)
    return DesignManifest(
        requirement_alias,
        text,
        role,
        forbidden_roles(model, role),
        tuple(item for item in catalog if item.kind == "component"),
        tuple(item for item in catalog if item.kind == "system"),
        supporting_basis(model, aliases, requirement_id, text),
    )


def code_mentioned(text: str, code: str) -> bool:
    """Codes are whole identifiers: LIMIT-7 is neither LIMIT-70 nor LIMIT-7-extra."""
    return (
        bool(code.strip()) and re.search(rf"(?<![\w-]){re.escape(code)}(?![\w-])", text) is not None
    )


def supporting_basis(
    model: dict[str, object],
    aliases: tuple[dict[str, object], ...],
    selected_id: str,
    text: str,
) -> tuple[CatalogBasis, ...]:
    related: tuple[dict[str, object], ...] = tuple(
        item
        for item in records(model.get("requirements"))
        if item.get("id") != selected_id
        and isinstance(item.get("code"), str)
        and code_mentioned(text, str(item["code"]))
    )
    mandatory: tuple[dict[str, object], ...] = tuple(
        item for item in records(model.get("rules")) if item.get("mandatory") is True
    )
    basis: list[CatalogBasis] = []
    kind: str
    field: str
    values: tuple[dict[str, object], ...]
    for kind, field, values in (
        ("requirement", "original_text", related),
        ("rule", "text", mandatory),
    ):
        for value in values:
            found: CatalogBasis | None = basis_fact(aliases, value, kind, field)
            if found is not None:
                basis.append(found)
    return tuple(sorted(basis, key=lambda item: item.alias))


def basis_fact(
    aliases: tuple[dict[str, object], ...],
    value: dict[str, object],
    kind: str,
    field: str,
) -> CatalogBasis | None:
    text: object = value.get(field)
    alias: str = next(
        (
            str(item["alias"])
            for item in aliases
            if record(item.get("ref")).get("id") == value.get("id")
            and record(item.get("ref")).get("revision") == value.get("revision")
            and record(item.get("ref")).get("kind") == kind
            and item.get("analysis_ref") is None
        ),
        "",
    )
    return CatalogBasis(alias, text) if alias and isinstance(text, str) and text.strip() else None


def normalized(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip(".")


def suitable(fact: CatalogFact, manifest: DesignManifest) -> bool:
    if not fact.responsibilities or manifest.forbidden_roles.intersection(fact.roles):
        return False
    return (manifest.desired_role is not None and manifest.desired_role in fact.roles) or any(
        normalized(item) == normalized(manifest.requirement_text) for item in fact.responsibilities
    )


def citation(alias: str, quote: str) -> Citation:
    return {"ref": alias, "quote": quote[:2000]}


def needs_input(manifest: DesignManifest | None) -> DesignAnswer:
    evidence: list[Citation] = (
        []
        if manifest is None
        else [citation(manifest.requirement_alias, manifest.requirement_text)]
    )
    return {
        "result": {
            "tag": "needs_input",
            "question": "Какой компонент имеет подтверждённую ответственность за эту операцию?",
            "gap": "Предоставленные факты не устанавливают единственного исполнителя или внутреннего владельца.",
            "dependent_decision": "Выбрать компонент без дублирования и нарушения обязательного разделения.",
            "available_evidence": evidence,
        }
    }


def can_create(manifest: DesignManifest) -> bool:
    return len(manifest.owners) == 1 and (
        not manifest.components
        or (
            manifest.desired_role is not None
            and all(
                item.roles and item.responsibilities and manifest.desired_role not in item.roles
                for item in manifest.components
            )
        )
    )


def component_choice(
    manifest: DesignManifest, chosen: CatalogFact | None
) -> ReuseComponent | CreateComponent:
    if chosen is not None:
        return {"tag": "reuse_component", "existing_ref": chosen.alias}
    return {
        "tag": "create_internal_component",
        "local_key": "responsibility-component",
        "name": "Внутренний компонент ответственности",
        "owner_ref": manifest.owners[0].alias,
        "responsibility": manifest.requirement_text[:2000],
        "necessity": "Полный переданный каталог не содержит компонент нужной подтверждённой ответственности.",
    }


def proposed_result(manifest: DesignManifest, chosen: CatalogFact | None) -> DesignAnswer:
    evidence: list[Citation] = [
        citation(manifest.requirement_alias, manifest.requirement_text),
        *(citation(item.alias, item.text) for item in manifest.basis),
    ]
    if chosen is not None:
        evidence.append(citation(chosen.alias, chosen.responsibilities[0]))
    candidates: tuple[CatalogFact, ...] = tuple(
        sorted(manifest.components, key=lambda item: (item != chosen, item.alias))
    )[:30]
    assessments: list[Assessment] = [
        {
            "existing_ref": item.alias,
            "reason": {
                "statement": "Ответственность подтверждена фактами каталога."
                if item == chosen
                else "Предоставленные факты не подтверждают выбор этого компонента для операции.",
                "evidence": [
                    citation(
                        item.alias,
                        item.responsibilities[0] if item.responsibilities else item.text,
                    )
                ],
            },
        }
        for item in candidates
    ]
    return {
        "result": {
            "tag": "propose",
            "requirement_ref": manifest.requirement_alias,
            "choice": component_choice(manifest, chosen),
            "rationale": {
                "statement": rationale_statement(manifest, chosen),
                "evidence": evidence,
            },
            "considered_candidates": assessments,
            "alternative": {
                "description": "Выделить отдельно развёртываемый внутренний компонент."
                if chosen is not None
                else "Отложить автоматизацию и выполнять загрузку вручную.",
                "consequences": "Потребуются отдельное развёртывание и сопровождение; увеличится эксплуатационная нагрузка."
                if chosen is not None
                else "Потребуется регулярная работа оператора; автоматическая цель не гарантируется.",
                "boundaries": "Изменение ограничено внутренней ответственностью; внешние интерфейсы не добавляются.",
                "evidence": evidence,
            },
            "unknown_conditions": [],
        }
    }


def rationale_statement(manifest: DesignManifest, chosen: CatalogFact | None) -> str:
    statement: str = (
        "Подтверждённая обязанность выбранного компонента: " + chosen.responsibilities[0][:800]
        if chosen is not None
        else "Для отсутствующей обязанности нужен один внутренний компонент."
    )
    if manifest.basis:
        statement += " Учтены обязательные правила и явно указанные связанные основания."
    if manifest.forbidden_roles:
        statement += (
            " Обязательное разделение исключает совмещение ролей: "
            + ", ".join(sorted(manifest.forbidden_roles))
            + "."
        )
    return statement


def design_answer(body: object) -> str | None:
    payload: dict[str, object] | None = request_manifest(body)
    if payload is None:
        return None
    if payload.get("contract") == "architecture-dialogue/v3":
        return json.dumps({"result": dialogue_answer(payload)}, ensure_ascii=False)
    if payload.get("contract") == "initial-design/v1":
        return json.dumps(initial_answer(routed=True), ensure_ascii=False)
    return design_from_manifest(payload)


def design_from_manifest(payload: dict[str, object]) -> str:
    manifest: DesignManifest | None = parse_manifest(payload)
    if manifest is None:
        return json.dumps(needs_input(None), ensure_ascii=False)
    if payload.get("design_scope") == "data_flows":
        return json.dumps(data_answer(payload, manifest), ensure_ascii=False)
    if len(manifest.basis) > 14:
        return json.dumps(needs_input(manifest), ensure_ascii=False)
    matches: tuple[CatalogFact, ...] = tuple(
        item for item in manifest.components if suitable(item, manifest)
    )
    result: DesignAnswer = needs_input(manifest)
    if len(matches) == 1:
        result = proposed_result(manifest, matches[0])
    elif not matches and can_create(manifest):
        result = proposed_result(manifest, None)
    return json.dumps(result, ensure_ascii=False)


def data_basis(payload: dict[str, object], manifest: DesignManifest) -> list[Citation]:
    model: dict[str, object] = record(payload.get("model"))
    aliases: tuple[dict[str, object], ...] = records(payload.get("aliases"))
    evidence: list[Citation] = [citation(manifest.requirement_alias, manifest.requirement_text)]
    kind: str
    field: str
    values: tuple[dict[str, object], ...]
    for kind, field, values in (
        (
            "requirement",
            "original_text",
            tuple(
                item
                for item in records(model.get("requirements"))
                if item.get("category") in {"constraint", "non_functional"}
            ),
        ),
        (
            "rule",
            "text",
            tuple(item for item in records(model.get("rules")) if item.get("mandatory") is True),
        ),
    ):
        for value in values:
            basis: CatalogBasis | None = basis_fact(aliases, value, kind, field)
            if basis is not None and basis.alias != manifest.requirement_alias:
                evidence.append(citation(basis.alias, basis.text))
    return evidence


def data_answer(payload: dict[str, object], manifest: DesignManifest) -> DesignAnswer:
    """Engineering fixture: fixed 08:00 window/readiness, never a semantic model result."""
    model: dict[str, object] = record(payload.get("model"))
    selected: object = payload.get("data_subject_id")
    selected_view: dict[str, object] = next(
        (item for item in records(model.get("views")) if item.get("id") == payload.get("view_id")),
        {},
    )
    viewed: set[object] = {
        item.get("relationship_id") for item in records(selected_view.get("edges"))
    }
    flows: tuple[dict[str, object], ...] = tuple(
        item
        for item in records(model.get("relationships"))
        if item.get("kind") == "data_flow"
        and (
            (selected is None and item.get("id") in viewed)
            or item.get("id") == selected
            or selected in strings(record(item.get("semantics")).get("data_ids"))
        )
    )
    aliases: dict[str, str] = {
        str(record(item.get("ref")).get("id")): str(item.get("alias"))
        for item in records(payload.get("aliases"))
        if item.get("analysis_ref") is None
    }
    evidence: list[Citation] = data_basis(payload, manifest)
    if len(evidence) > 14:
        return needs_input(manifest)
    if not flows:
        return new_data_answer(manifest, evidence)
    flow: dict[str, object] = min(flows, key=lambda item: str(item.get("id")))
    semantics: dict[str, object] = record(flow.get("semantics"))
    data_ids: tuple[str, ...] = strings(semantics.get("data_ids"))
    access: object = semantics.get("access_mode")
    if not data_ids or access not in {"not_applicable", "read", "write", "read_write"}:
        return needs_input(manifest)
    periodicity: str = flow_periodicity(flow)
    return {
        "result": {
            "tag": "propose_data_flow",
            "requirement_ref": manifest.requirement_alias,
            "operations": [
                {
                    "tag": "upsert_data_flow",
                    "local_key": "selected-flow",
                    "existing_ref": aliases[str(flow["id"])],
                    "name": str(flow["name"]),
                    "source_ref": aliases[str(flow["source_id"])],
                    "target_ref": aliases[str(flow["target_id"])],
                    "data_refs": [aliases[identifier] for identifier in data_ids],
                    "access_mode": flow_access(access),
                    "periodicity": periodicity,
                    "transfer_window": "08:00-09:00",
                    "readiness": "Справочник должен быть готов до обработки продаж.",
                    "evidence": evidence,
                }
            ],
            "rationale": {
                "statement": "Синтетический проверочный вариант: окно 08:00-09:00 и явная готовность справочника; остальные свойства сохранены.",
                "evidence": evidence,
            },
            "alternative": {
                "description": "Сохранить прежнее окно передачи.",
                "consequences": "Условие готовности требует отдельной проверки архитектором.",
                "boundaries": "Другие потоки, данные и кодировка сохраняются.",
                "evidence": evidence,
            },
            "unknown_conditions": [],
        }
    }


def new_data_answer(manifest: DesignManifest, evidence: list[Citation]) -> DesignAnswer:
    producers: tuple[CatalogFact, ...] = tuple(
        item for item in manifest.components if "data_source" in item.roles
    )
    consumers: tuple[CatalogFact, ...] = tuple(
        item for item in manifest.components if "data_target" in item.roles
    )
    if len(producers) != 1 or len(consumers) != 1 or producers[0].id == consumers[0].id:
        return needs_input(manifest)
    producer: CatalogFact = producers[0]
    consumer: CatalogFact = consumers[0]
    evidence = [
        *evidence,
        citation(producer.alias, producer.text[:2000]),
        citation(consumer.alias, consumer.text[:2000]),
    ]
    return {
        "result": {
            "tag": "propose_data_flow",
            "requirement_ref": manifest.requirement_alias,
            "operations": [
                {
                    "tag": "upsert_data_set",
                    "local_key": "reference-data",
                    "existing_ref": None,
                    "name": "Справочные данные тестового сценария",
                    "owner_ref": consumer.alias,
                    "storage_ref": None,
                    "periodicity": "Ежедневно",
                    "readiness": "Справочник должен быть готов до обработки продаж.",
                    "evidence": evidence,
                },
                {
                    "tag": "upsert_data_flow",
                    "local_key": "reference-flow",
                    "existing_ref": None,
                    "name": "Передача справочных данных",
                    "source_ref": producer.alias,
                    "target_ref": consumer.alias,
                    "data_refs": ["reference-data"],
                    "access_mode": "not_applicable",
                    "periodicity": "Ежедневно",
                    "transfer_window": "08:00-09:00",
                    "readiness": "Справочник должен быть готов до обработки продаж.",
                    "evidence": evidence,
                },
            ],
            "rationale": {
                "statement": "Синтетический проверочный вариант: временный справочник передаётся от источника к обработчику ежедневно в окне 08:00-09:00.",
                "evidence": evidence,
            },
            "alternative": {
                "description": "Сохранить ручную передачу справочника.",
                "consequences": "Потребуется оператор; готовность перед обработкой проверяется отдельно.",
                "boundaries": "Существующие потоки и данные остаются без изменений.",
                "evidence": evidence,
            },
            "unknown_conditions": [],
        }
    }


def flow_periodicity(flow: dict[str, object]) -> str:
    return next(
        (
            str(item["value"])
            for item in records(flow.get("attributes"))
            if item.get("name") in {"periodicity", "периодичность", "когда"}
            and isinstance(item.get("value"), str)
        ),
        "По подтверждённому расписанию",
    )


def flow_access(
    value: object,
) -> Literal["not_applicable", "read", "write", "read_write"]:
    if value == "read":
        return "read"
    if value == "write":
        return "write"
    if value == "read_write":
        return "read_write"
    return "not_applicable"


def dialogue_answer(payload: dict[str, object]) -> dict[str, object]:
    """Exercise a linked flow from an actual manifest, including a rejected attempt."""
    links: dict[str, object] = record(payload.get("links"))
    subject: str = str(payload.get("subject"))
    flow: dict[str, object] = record(links.get(subject))
    call_key: str = str(flow.get("call"))
    call: dict[str, object] = record(links.get(call_key))
    if not call or flow.get("kind") != "data_flow":
        return {
            "tag": "needs_input",
            "gap": "Нет связанного вызова",
            "question": "Какой поток нужно уточнить?",
            "dependent_decision": "Подтверждение передачи",
        }
    if payload.get("intent") == "explain":
        return {
            "tag": "explain",
            "answer": f"Поток «{flow['name']}» относится к вызову «{call['name']}».",
            "limitation": "Синтетический пример для проверки маршрута.",
            "refs": ["R1"],
        }
    feedback: str = str(payload.get("previous") or "").rsplit("Замечание — ", maxsplit=1)[-1]
    timing: str = feedback or "При передаче"
    return {
        "tag": "change",
        "rationale": "Уточняем подтверждение передачи.",
        "alternative": "Проверка отдельным сообщением.",
        "consequences": "Потребуется контроль результата.",
        "unknowns": [],
        "assumptions": [],
        "datasets": [],
        "participants": [],
        "calls": [
            {
                "key": call_key,
                "name": call["name"],
                "caller": call["source"],
                "target": call["target"],
                "purpose": f"Запрос подтверждения. {timing}",
                "refs": ["R1"],
            }
        ],
        "flows": [
            {
                "key": subject,
                "name": flow["name"],
                "source": flow["source"],
                "target": flow["target"],
                "data": flow["data"],
                "access": flow["access"],
                "call": call_key,
                "readiness": timing,
                "purpose": "Передача для проверки",
                "refs": ["R1"],
            }
        ],
    }

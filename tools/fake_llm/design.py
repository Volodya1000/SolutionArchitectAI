"""Deterministic design responses from the actual production context manifest.

This stdlib-only adapter is an engineering fixture, not a semantic acceptance
oracle. It uses explicit responsibility/role facts and asks when they do not
establish a unique choice. Names, requirement codes and fixed IDs are irrelevant.
"""

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogFact:
    alias: str
    id: str
    kind: str
    text: str
    roles: tuple[str, ...]
    responsibilities: tuple[str, ...]


@dataclass(frozen=True)
class DesignManifest:
    requirement_alias: str
    requirement_text: str
    desired_role: str | None
    forbidden_roles: frozenset[str]
    components: tuple[CatalogFact, ...]
    owners: tuple[CatalogFact, ...]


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
        if candidate.get("context_version") == "design-context-1":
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
    responsibilities = (*responsibilities, *strings(record(value.get("provenance")).get("basis")))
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
    )


def normalized(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip(".")


def suitable(fact: CatalogFact, manifest: DesignManifest) -> bool:
    if not fact.responsibilities or manifest.forbidden_roles.intersection(fact.roles):
        return False
    return (manifest.desired_role is not None and manifest.desired_role in fact.roles) or any(
        normalized(item) == normalized(manifest.requirement_text) for item in fact.responsibilities
    )


def citation(alias: str, quote: str) -> dict[str, str]:
    return {"ref": alias, "quote": quote[:2000]}


def needs_input(manifest: DesignManifest | None) -> dict[str, object]:
    evidence: list[dict[str, str]] = (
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


def component_choice(manifest: DesignManifest, chosen: CatalogFact | None) -> dict[str, object]:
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


def proposed_result(manifest: DesignManifest, chosen: CatalogFact | None) -> dict[str, object]:
    evidence: list[dict[str, str]] = [
        citation(manifest.requirement_alias, manifest.requirement_text)
    ]
    if chosen is not None:
        evidence.append(citation(chosen.alias, chosen.responsibilities[0]))
    candidates: tuple[CatalogFact, ...] = tuple(
        sorted(manifest.components, key=lambda item: (item != chosen, item.alias))
    )[:30]
    assessments: list[dict[str, object]] = [
        {
            "existing_ref": item.alias,
            "reason": {
                "statement": "Ответственность подтверждена фактами каталога."
                if item == chosen
                else "Предоставленные факты не подтверждают выбор этого компонента для операции.",
                "evidence": [
                    citation(
                        item.alias, item.responsibilities[0] if item.responsibilities else item.text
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
                "statement": "Назначение использует подтверждённую обязанность существующего компонента."
                if chosen is not None
                else "Для отсутствующей обязанности нужен один внутренний компонент.",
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


def design_answer(body: object) -> str | None:
    payload: dict[str, object] | None = request_manifest(body)
    if payload is None:
        return None
    manifest: DesignManifest | None = parse_manifest(payload)
    if manifest is None:
        return json.dumps(needs_input(None), ensure_ascii=False)
    matches: tuple[CatalogFact, ...] = tuple(
        item for item in manifest.components if suitable(item, manifest)
    )
    result: dict[str, object] = needs_input(manifest)
    if len(matches) == 1:
        result = proposed_result(manifest, matches[0])
    elif not matches and can_create(manifest):
        result = proposed_result(manifest, None)
    return json.dumps(result, ensure_ascii=False)

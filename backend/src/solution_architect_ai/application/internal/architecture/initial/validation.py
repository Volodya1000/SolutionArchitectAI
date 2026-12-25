from itertools import groupby
from typing import LiteralString

from pydantic import ValidationError

from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.initial.connection_evidence import (
    DirectedCall,
    directed_bindings,
    missing_binding_field,
    paired_call_refs,
    proven_connections,
)
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    active_requirements,
    ordered_pins,
)
from solution_architect_ai.application.internal.models.design_routes import (
    RoutedPacket,
    RoutedResponse,
)
from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignQuestion,
    FirstDesignResponse,
)
from solution_architect_ai.application.internal.validation.requirement_mentions import (
    MENTION,
    unknown_requirement_codes,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
    MissingDecisionReferences,
)
from solution_architect_ai.application.models.inbound.first_design import (
    DesignItem,
    FirstDesign,
    FirstSelection,
    ItemEdit,
    Participant,
    ProjectAssumption,
)


def require(
    condition: bool,
    field: str,
    message: str,
    *,
    feedback: str | None = None,
    rule: LiteralString | None = None,
) -> None:
    if not condition:
        raise EvidenceValidationFailure(field, message, feedback=feedback, rule=rule)


def unique(values: tuple[str, ...], field: str) -> None:
    require(
        len(values) == len(set(values)),
        field,
        "Повтор элемента или ссылки",
        rule="duplicate",
        feedback="Remove duplicate items or references.",
    )


def _quote_feedback(item: Participant, context: FirstDesignContext) -> str:
    quote: str = item.existence_quote or ""
    matches: list[str] = [
        alias
        for alias, ground in context.grounds.items()
        if alias.startswith("R")
        and len(quote.strip()) >= 3
        and any(quote in pin.quote for pin in ground.evidence.sources)
    ]
    if matches:
        return f"Quote found under {', '.join(matches)}. Cite the correct R for this participant if it proves existence. Recheck all quotes."
    return "Quote not found. Copy a short exact phrase from cited R quotes, including capitalization and inflection. Check ALL participants."


def _participant(item: Participant, context: FirstDesignContext, *, exact_quotes: bool) -> None:
    if item.kind == "component":
        require(
            item.origin == "proposed_new",
            item.key,
            "Внутренний компонент — проектное предложение",
            rule="component_origin",
            feedback="Use proposed_new for internal components.",
        )
    if item.origin != "documented_existing":
        require(
            item.existence_quote is None,
            item.key,
            "Подтверждающая цитата допустима только для существующей системы",
            rule="unexpected_quote",
            feedback="Only documented_existing participants can have an existence_quote.",
        )
        return

    # Existing proposals predate strict whitespace matching. Do not invalidate
    # a saved selection while validating a new model response more strictly.
    def comparable(text: str) -> str:
        return text if exact_quotes else " ".join(text.split())

    quote: str = comparable(item.existence_quote or "")
    require(
        len(quote.strip()) >= 3
        and any(
            quote in comparable(source.quote)
            for ref in item.refs
            if ref.startswith("R")
            for source in context.grounds[ref].evidence.sources
        ),
        item.key,
        "Нужна точная цитата из указанного источника, подтверждающая наличие системы",
        rule="existence_quote",
        feedback=_quote_feedback(item, context),
    )


def _check_participation(design: FirstDesign) -> None:
    # A named system with no declared relationship or data role is not an
    # integration. A person may be named solely to clarify the boundary.
    used: set[str] = {key for link in design.calls for key in (link.caller, link.target)}
    used.update(key for flow in design.flows for key in (flow.source, flow.target))
    used.update(d.owner for d in design.datasets)
    used.update(d.storage for d in design.datasets if d.storage is not None)
    missing: tuple[str, ...] = tuple(
        p.key for p in design.participants if p.kind != "actor" and p.key not in used
    )
    require(
        not missing,
        "participants",
        "Обнаружены системы без связей. Укажите операции этих участников: " + ", ".join(missing),
        rule="disconnected_participant",
        feedback=(
            "Unconnected: "
            + ", ".join(missing)
            + ". Use each key in a supported route.call_path, dataset.owner or dataset.storage. "
            "Remove unused speculative participants."
        ),
    )


def _links(design: FirstDesign) -> None:
    endpoints: set[str] = {p.key for p in design.participants}
    stores: set[str] = {p.key for p in design.participants if p.kind != "actor"}
    data: set[str] = {d.key for d in design.datasets}
    calls: dict[str, set[str]] = {c.key: {c.caller, c.target} for c in design.calls}
    require(
        any(p.kind == "component" for p in design.participants),
        "participants",
        "Добавьте внутренние компоненты kind=component. Для связей, owner и storage используйте участников, не ключ system.",
        rule="missing_component",
        feedback="Add a component. Use participant keys for endpoints, owner and storage.",
    )
    for dataset in design.datasets:
        require(
            dataset.owner in endpoints and (dataset.storage is None or dataset.storage in stores),
            dataset.key,
            "Проверьте владельца данных и хранилище",
            rule="dataset_owner_or_storage",
            feedback="Use a participant for owner and a non-actor participant or null for storage.",
        )
    for call in design.calls:
        require(
            len(calls[call.key]) == 2 and calls[call.key] <= endpoints,
            call.key,
            "Нужны два разных участника вызова",
            rule="call_endpoints",
            feedback="Use two distinct participants in the call.",
        )
    for flow in design.flows:
        pair: set[str] = {flow.source, flow.target}
        require(
            len(pair) == 2 and pair <= endpoints,
            flow.key,
            "Проверьте отправителя и получателя потока",
            rule="flow_endpoints",
            feedback="Use two distinct participants as flow endpoints.",
        )
        unique(flow.data, flow.key)
        require(
            set(flow.data) <= data,
            flow.key,
            "Нет данных потока",
            rule="flow_dataset",
            feedback="Use existing dataset keys for flow data.",
        )
        require(
            flow.call is None or calls.get(flow.call) == pair,
            flow.key,
            "Связанный вызов должен соединять тех же участников",
            rule="flow_call",
            feedback="Use a call connecting the same participants.",
        )
    connected: set[str] = {key for flow in design.flows for key in (flow.source, flow.target)}
    require(
        any(p.kind == "component" and p.key in connected for p in design.participants),
        "participants",
        "Нужен внутренний компонент, участвующий в обмене данными",
        rule="disconnected_component",
        feedback="Connect an internal component to a data flow.",
    )


def validate_design(
    design: FirstDesign, context: FirstDesignContext, *, exact_quotes: bool = False
) -> None:
    keys: tuple[str, ...] = tuple(item.key for item in design.items())
    unique(keys, "keys")
    for group in (design.participants, design.datasets, design.calls, design.flows):
        unique(tuple(" ".join(item.name.casefold().split()) for item in group), "names")
    for item in design.items():
        unique(item.refs, item.key)
        require(
            set(item.refs) <= context.grounds.keys(),
            item.key,
            "Ссылка вне принятого анализа",
            rule="unknown_reference",
            feedback="Use only active requirement or decision references.",
        )
    used: set[str] = {ref for item in design.items() for ref in item.refs}
    missing: set[str] = {alias for alias in context.grounds if alias.startswith("A")} - used
    if missing:
        raise MissingDecisionReferences(missing)
    for participant in design.participants:
        _participant(participant, context, exact_quotes=exact_quotes)
    unique(tuple(a.text.casefold() for a in design.assumptions), "assumptions")
    for assumption in design.assumptions:
        unique(assumption.depends_on, "depends_on")
        require(
            set(assumption.depends_on) <= set(keys),
            "depends_on",
            "Неизвестная зависимость допущения",
            rule="assumption_dependency",
            feedback="Use only design keys in depends_on.",
        )
    _links(design)
    _check_participation(design)


def _validate_requested_data(design: FirstDesign) -> None:
    """Check the returned payload convention for newly generated request/response pairs."""
    callers: dict[str, str] = {call.key: call.caller for call in design.calls}
    grounds: dict[str, set[str]] = {dataset.key: set(dataset.refs) for dataset in design.datasets}
    for flow in design.flows:
        if flow.access != "read" or flow.call is None:
            continue
        require(
            callers[flow.call] == flow.target,
            flow.key,
            "Получатель запрошенных данных должен инициировать чтение",
            rule="read_direction",
            feedback="For requested data use provider to requester and initiator=target. Send query inputs separately with access=not_applicable.",
        )
        for key in flow.data:
            require(
                not grounds[key].isdisjoint(flow.refs),
                flow.key,
                "Для чтения и возвращаемых данных нужно общее основание",
                rule="read_dataset_evidence",
                feedback=(
                    f"route.refs={sorted(flow.refs)} has NO overlap with "
                    f"dataset {key}.refs={sorted(grounds[key])}. "
                    "Fix route.refs (not invocation) to cite a common governing R/A, "
                    "or correct the returned dataset. Check ALL reads."
                ),
            )


def _explanations(result: FirstDesign | FirstDesignQuestion) -> str:
    if isinstance(result, FirstDesignQuestion):
        return "\n".join((result.question, result.gap, result.dependent_decision))
    lines: list[str] = [
        result.exclusions,
        result.rationale,
        result.alternative,
        result.consequences,
        *result.constraints,
        *result.unknowns,
    ]
    for item in result.items():
        lines.extend((item.name, item.purpose))
    for assumption in result.assumptions:
        lines.extend((assumption.text, assumption.risk, assumption.verify, assumption.mitigation))
    return "\n".join(lines)


def _validate_mentions(
    result: FirstDesign | FirstDesignQuestion, context: FirstDesignContext
) -> None:
    # Manifest aliases and public document numbers have separate namespaces.
    # A generated sentence is not evidence for another requirement.
    text: str = _explanations(result)
    missing_alias: bool = any(
        not match["dash"] and match[0].upper() not in context.grounds
        for match in MENTION.finditer(text)
    )
    quotes: tuple[str, ...] = tuple(
        pin.quote or "" for item in active_requirements(context.model) for pin in ordered_pins(item)
    )
    require(
        not missing_alias and not unknown_requirement_codes(text, quotes, compact=False),
        "result",
        "unknown_requirement_reference",
        rule="unknown_reference",
        feedback="Remove unsupported requirement numbers from prose. Use only supplied keys in refs.",
    )


def _mirrors_read(design: FirstDesign, pair: set[str], directed: set[str]) -> bool:
    # A reply carries the original read's payload. An independent reverse API
    # can be legitimate when the active evidence actually names that direction.
    reversed_returns: set[tuple[str, str, frozenset[str]]] = {
        (flow.target, flow.source, frozenset(flow.data))
        for flow in design.flows
        if flow.access == "read" and flow.call in pair
    }
    return any(
        flow.access == "read"
        and flow.call not in directed
        and (flow.source, flow.target, frozenset(flow.data)) in reversed_returns
        for flow in design.flows
    )


def _contract_calls(
    design: FirstDesign, pairs: tuple[str, ...], bindings: dict[DirectedCall, tuple[str, ...]]
) -> dict[str, set[str]]:
    by_ref: dict[str, set[str]] = {}
    index: int
    contract: DirectedCall
    for index, contract in enumerate(bindings):
        if not bindings[contract]:
            field: str = missing_binding_field(contract, design)
            raise EvidenceValidationFailure(
                f"directed_calls[{index}].{field}",
                "missing_explicit_call",
                rule="missing_explicit_call",
                feedback=(
                    f"{contract.ref}: copy call_bindings.participants keys AND names exactly. "
                    f"Include hops[{index}].call_path in order and cite {contract.ref} in "
                    "invocation.refs. Check all hops."
                ),
            )
        by_ref.setdefault(contract.ref, set()).update(bindings[contract])
    ref: str
    for ref in pairs:
        pair: set[str] = {call.key for call in design.calls if ref in call.refs}
        require(
            len(pair) == 2,
            "calls",
            "Для общего контракта необходимы два вызова.",
            rule="paired_call_count",
            feedback=(
                f"{ref} requires exactly 2 call hops citing it in invocation.refs, got {len(pair)}. "
                "A read X->B->Y already returns data Y->B->X. Remove reverse routes. "
                "Keep independent calls separate."
            ),
        )
        by_ref[ref] = pair
    return by_ref


def _validate_call_contracts(design: FirstDesign, context: FirstDesignContext) -> None:
    bindings: dict[DirectedCall, tuple[str, ...]] = directed_bindings(context, design)
    pairs: tuple[str, ...] = paired_call_refs(context)
    by_ref: dict[str, set[str]] = _contract_calls(design, pairs, bindings)
    if not by_ref:
        return
    directed: set[str] = {key for keys in bindings.values() for key in keys}
    contracted: set[str] = {key for keys in by_ref.values() for key in keys}
    known: set[str] = {row.call_key for row in proven_connections(context, design)}
    ref: str
    required: set[str]
    for ref, required in by_ref.items():
        # A pair may mirror itself. An independently named reverse API may coexist
        # with that pair and must not reject its calls when checked from the other end.
        require(
            not _mirrors_read(design, required, directed if ref in pairs else contracted),
            "calls",
            "Для ответа на чтение не нужен встречный вызов.",
            rule="mirrored_read",
            feedback=(
                f"{ref} has a reverse read of the same data. Keep requester-to-provider "
                "call_path. The server builds each return. Name invocation for the request, route for the result."
            ),
        )
        require(
            required <= known,
            "calls",
            "Нельзя однозначно установить параметры вызовов.",
            rule="ambiguous_call_contract",
            feedback=(
                f"{ref}: cite the exact contract on each invocation. Remove conflicting or "
                "unrelated refs. If current sources conflict, ask for clarification via needs_input."
            ),
        )


def validate_response(
    response: FirstDesignResponse | RoutedResponse, context: FirstDesignContext
) -> None:
    design: FirstDesign | FirstDesignQuestion = response.unpack()
    _validate_mentions(design, context)
    if isinstance(design, FirstDesign):
        validate_design(design, context, exact_quotes=True)
        _validate_call_contracts(design, context)
        _validate_requested_data(design)
        if isinstance(response.result, RoutedPacket):
            _check_fields(response.result, context)
            _check_external_transit(response.result)


def _check_fields(packet: RoutedPacket, context: FirstDesignContext) -> None:
    # A field name can wrap at a line break. Keep evidence boundaries between
    # requirements and versions and leave the original source pins untouched.
    texts: dict[str, list[str]] = {
        f"R{index}": [
            " ".join((pin.quote or "").strip() for pin in pins)
            for _, pins in groupby(ordered_pins(requirement), key=lambda p: p.version_id)
        ]
        for index, requirement in enumerate(active_requirements(context.model), 1)
    }
    invalid: dict[str, list[int]] = {}
    for dataset in packet.datasets:
        quotes: list[str] = [text for ref in dataset.refs for text in texts.get(ref, [])]
        unique(dataset.specified_fields, dataset.key)
        indices: list[int] = [
            index
            for index, field in enumerate(dataset.specified_fields)
            if not any(field in quote for quote in quotes)
        ]
        if indices:
            invalid[dataset.key] = indices
    if invalid:
        locations: str = ", ".join(f"{key}{indices}" for key, indices in invalid.items())
        raise EvidenceValidationFailure(
            next(iter(invalid)),
            "Поле данных отсутствует в источнике",
            rule="dataset_fields",
            feedback=(
                "Fix specified_fields (zero-based): " + locations + ". Copy exact substrings "
                "from cited R including grammatical endings. Omit fields without exact evidence."
            ),
        )


def _check_external_transit(packet: RoutedPacket) -> None:
    """A broad route reference alone cannot justify exposing data to a third party."""
    external: dict[str, Participant] = {
        p.key: p for p in packet.participants if p.kind == "external"
    }
    data: dict[str, tuple[str, ...]] = {d.key: d.refs for d in packet.datasets}
    for route in packet.routes:
        if not route.invocation:
            continue
        for key in sorted(external.keys() & set(route.call_path[1:-1])):
            grounds: set[str] = set(external[key].refs)
            require(
                not grounds.isdisjoint(route.invocation.refs)
                or all(not grounds.isdisjoint(data[ref]) for ref in route.data),
                key,
                "Не подтверждена роль внешнего посредника в передаче данных",
                rule="external_transit",
                feedback="External intermediary must share grounds with the invocation or its payload. Separate independent operations and their results.",
            )


def _retained_assumptions(
    design: FirstDesign, selection: FirstSelection
) -> tuple[ProjectAssumption, ...]:
    require(
        len(selection.consent) == len(design.assumptions), "consent", "Рассмотрите каждое допущение"
    )
    retained: list[ProjectAssumption] = []
    for assumption, accepted in zip(design.assumptions, selection.consent, strict=True):
        keys: tuple[str, ...] = tuple(k for k in assumption.depends_on if k in selection.keep)
        require(
            not keys or accepted,
            "consent",
            "Исключите все элементы отклонённого допущения",
        )
        if keys:
            retained.append(assumption.model_copy(update={"depends_on": keys}))
    return tuple(retained)


def _selected(design: FirstDesign, selection: FirstSelection) -> FirstDesign:
    unique(selection.keep, "keep")
    unique(tuple(e.key for e in selection.edits), "edits")
    edits: dict[str, ItemEdit] = {e.key: e for e in selection.edits}
    require(
        edits.keys() <= set(selection.keep) <= {i.key for i in design.items()}
        and design.system.key in selection.keep,
        "keep",
        "Выберите систему и только элементы этого предложения",
    )

    names: dict[str, str] = {item.key: item.name for item in design.items()}
    dependencies: dict[str, tuple[str | None, ...]] = {
        **{f.key: (f.source, f.target, f.call, *f.data) for f in design.flows},
        **{c.key: (c.caller, c.target) for c in design.calls},
        **{d.key: (d.owner, d.storage) for d in design.datasets},
    }
    missing: list[str] = [
        f"«{names[key]}» требует «{names[dependency]}»"
        for key, targets in dependencies.items()
        if key in selection.keep
        for dependency in dict.fromkeys(targets)
        if dependency and dependency not in selection.keep
    ]
    require(not missing, "keep", ". ".join(missing))

    def edited[T: DesignItem](item: T) -> T:
        edit: ItemEdit | None = edits.get(item.key)
        if not edit:
            return item
        require(
            not isinstance(item, Participant) or item.origin != "documented_existing",
            item.key,
            "Нельзя менять описание существующей системы",
        )
        return item.model_copy(update={"name": edit.name, "purpose": edit.purpose})

    return design.model_copy(
        update={
            "system": edited(design.system),
            "participants": tuple(
                edited(p) for p in design.participants if p.key in selection.keep
            ),
            "datasets": tuple(edited(d) for d in design.datasets if d.key in selection.keep),
            "flows": tuple(edited(f) for f in design.flows if f.key in selection.keep),
            "calls": tuple(edited(c) for c in design.calls if c.key in selection.keep),
            "assumptions": _retained_assumptions(design, selection),
        }
    )


def selected_design(
    design: FirstDesign, selection: FirstSelection, context: FirstDesignContext
) -> FirstDesign:
    try:
        result: FirstDesign = _selected(design, selection)
        validate_design(result, context)
        return result
    except EvidenceValidationFailure as error:
        raise ProposalFailure(ProposalErrorCode.INVALID_SELECTION, error.reason) from None
    except ValidationError:
        raise ProposalFailure(
            ProposalErrorCode.INVALID_SELECTION, "Нужны компоненты, данные, потоки и вызовы"
        ) from None

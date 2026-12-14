"""Architect edits to one pinned proposal. IDs and endpoints stay server-owned."""

from uuid import UUID

from pydantic import ValidationError

from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
)
from solution_architect_ai.application.internal.architecture.dialogue.candidate import (
    touched_keys,
    validate_reply,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import DialogueContext
from solution_architect_ai.application.internal.models.dialogue import (
    Change,
    DialogueResponse,
    DialogueReview,
    FlowEdit,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.first_design import (
    DesignCall,
    DesignData,
    DesignItem,
    DialogueAdjustment,
    DialogueEdit,
    DialogueLine,
    DialogueOption,
    DialoguePlan,
    DialogueReasoning,
)
from solution_architect_ai.domain.architecture.model import (
    ObjectKind,
    Relationship,
    RelationshipKind,
)


def adjacent(r: Relationship, keys: dict[UUID, str], involved: set[str]) -> bool:
    return (
        r.kind == RelationshipKind.INTERACTION
        and keys[r.id] not in involved
        and bool({keys[r.source_id], keys[r.target_id]} & involved)
    )


def adjacent_calls(context: DialogueContext, change: Change) -> tuple[DesignCall, ...]:
    # A flow can refer to an existing invocation without editing the invocation.
    involved: set[str] = touched_keys(change) - {f.call for f in change.flows if f.call}
    involved.update(c.key for c in change.calls)
    keys: dict[UUID, str] = context.keys
    values: list[DesignCall] = []
    for r in context.model.relationships:
        if not adjacent(r, keys, involved):
            continue
        refs: tuple[str, ...] = call_refs(context, r)
        if refs:
            values.append(
                DesignCall(
                    key=keys[r.id],
                    name=r.name,
                    caller=keys[r.source_id],
                    target=keys[r.target_id],
                    purpose=attribute_text(r.attributes, "purpose") or r.name,
                    refs=refs,
                )
            )
    return tuple(values)


def line(item: DesignItem, included: bool) -> DialogueLine:
    kind: str = {
        DesignItem: "participant",
        FlowEdit: "flow",
        DesignCall: "call",
        DesignData: "dataset",
    }[type(item)]
    return DialogueLine.model_validate(
        {
            "key": item.key,
            "name": item.name,
            "purpose": item.purpose,
            "refs": item.refs,
            "included": included,
            "kind": kind,
            "transient": isinstance(item, DesignData) and not item.storage,
            "data": item.data if isinstance(item, FlowEdit) else (),
        }
    )


def review_plan(context: DialogueContext, change: Change) -> DialoguePlan:
    options: list[DialogueOption] = [
        DialogueOption(key=context.keys[o.id], label=o.name)
        for o in context.model.objects
        if o.kind == ObjectKind.DATA
    ]
    known: set[str] = {o.key for o in options}
    options.extend(
        DialogueOption(key=i.key, label=i.name) for i in change.datasets if i.key not in known
    )
    return DialoguePlan(
        rationale=change.rationale,
        alternative=change.alternative,
        consequences=change.consequences,
        assumptions=change.assumptions,
        unknowns=change.unknowns,
        items=tuple(line(i, True) for i in change.items())
        + tuple(line(c, False) for c in adjacent_calls(context, change)),
        grounds=tuple(
            DialogueOption(key=k, label=g.evidence.quote) for k, g in context.grounds.items()
        ),
        datasets=tuple(options),
    )


def invalid(reason: str) -> ProposalFailure:
    return ProposalFailure(ProposalErrorCode.INVALID_SELECTION, reason)


def updated[T: DesignItem](item: T, edit: DialogueEdit) -> T:
    if (edit.transient and not isinstance(item, DesignData)) or (
        (edit.message or edit.extra_data) and not isinstance(item, FlowEdit)
    ):
        raise invalid("Параметры не соответствуют типу элемента")
    # Checkboxes submit in display order, which need not match the model response.
    refs: tuple[str, ...] = item.refs if sorted(item.refs) == sorted(edit.refs) else edit.refs
    return item.model_copy(update={"purpose": edit.purpose, "refs": refs})


def edited_flow(
    flow: FlowEdit, edit: DialogueEdit, datasets: list[DesignData], index: int
) -> FlowEdit:
    result: FlowEdit = updated(flow, edit)
    if edit.message:
        if edit.extra_data:
            raise invalid("Для отдельного сообщения снимите дополнительные наборы данных")
        key: str = f"new_message_{index}"
        datasets.append(
            DesignData(
                key=key,
                name=edit.message,
                purpose=edit.purpose,
                owner=flow.source,
                storage=None,
                refs=edit.refs,
            )
        )
        return result.model_copy(update={"data": (key,)})
    return result.model_copy(update={"data": flow.data + edit.extra_data})


def revised(
    change: Change, calls: tuple[DesignCall, ...], adjustment: DialogueAdjustment
) -> Change:
    edits: dict[str, DialogueEdit] = {e.key: e for e in adjustment.edits}
    allowed: set[str] = {i.key for i in (*change.items(), *calls)}
    if len(edits) != len(adjustment.edits) or not edits.keys() <= allowed:
        raise invalid("Неизвестный или повторный элемент предложения")
    data: list[DesignData] = []
    for d in change.datasets:
        if d.key in edits:
            value: DesignData = updated(d, edits[d.key])
            data.append(
                value.model_copy(update={"storage": None}) if edits[d.key].transient else value
            )
    flows: tuple[FlowEdit, ...] = tuple(
        edited_flow(f, edits[f.key], data, i)
        for i, f in enumerate(change.flows, 1)
        if f.key in edits
    )
    return Change(
        tag="change",
        rationale=adjustment.rationale,
        alternative=adjustment.alternative,
        consequences=adjustment.consequences,
        assumptions=adjustment.assumptions,
        unknowns=adjustment.unknowns,
        participants=tuple(updated(p, edits[p.key]) for p in change.participants if p.key in edits),
        datasets=tuple(data),
        calls=tuple(updated(c, edits[c.key]) for c in (*change.calls, *calls) if c.key in edits),
        flows=flows,
    )


def amend(context: DialogueContext, change: Change, adjustment: DialogueAdjustment) -> Change:
    try:
        result: Change = revised(change, adjacent_calls(context, change), adjustment)
        check_dependencies(result, change)
        validate_reply(DialogueResponse(result=result), context)
        return result
    except (ValidationError, EvidenceValidationFailure) as exc:
        raise invalid("Проверьте заполнение, источники и зависимости выбранных элементов") from exc


def call_refs(context: DialogueContext, r: Relationship) -> tuple[str, ...]:
    return tuple(
        alias
        for alias, g in context.grounds.items()
        if alias.startswith("R") and set(g.requirements).intersection(r.provenance.requirement_refs)
    )


def check_dependencies(result: Change, change: Change) -> None:
    chosen: set[str] = {i.key for i in result.items()}
    missing: dict[str, str] = {
        i.key: i.name for i in change.items() if i.key.startswith("new_") and i.key not in chosen
    }
    for flow in result.flows:
        for key in missing.keys() & {*flow.data, flow.call}:
            raise invalid(f"«{flow.name}» требует «{missing[key]}»")


def amended_review(
    context: DialogueContext, parent: DialogueReview, adjustment: DialogueAdjustment, author: UUID
) -> DialogueReview:
    if not isinstance(parent.result, Change):
        raise invalid("Уточнить можно только предложение изменения")
    result: Change = amend(context, parent.result, adjustment)
    original: dict[str, DesignItem] = {i.key: i for i in parent.result.items()}
    authors: dict[str, UUID] = {}
    for item in result.items():
        if item != original.get(item.key):
            authors[item.key] = author
        elif item.key in parent.authors:
            authors[item.key] = parent.authors[item.key]
    changed: bool = DialogueReasoning.model_validate(result) != DialogueReasoning.model_validate(
        parent.result
    )
    return DialogueReview(
        result=result,
        authors=authors,
        decision_author=author if changed else parent.decision_author,
    )

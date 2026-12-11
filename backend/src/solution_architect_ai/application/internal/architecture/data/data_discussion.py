"""A pinned, bounded discussion selection over the shared A-02/A-03 snapshot."""

import json
from urllib.parse import urlencode
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.inbound.data_models import (
    DataFlowRow,
    DataSetRow,
    ModelData,
    ModelDataDiscussion,
)
from solution_architect_ai.application.models.inbound.discussion_models import ModelDataSubject
from solution_architect_ai.domain.architecture.model import View
from solution_architect_ai.domain.architecture.requirements import SourcePin


def data_discussion(
    data: ModelData, subject: ModelDataSubject, pins: tuple[SourcePin, ...], view: View
) -> ModelDataDiscussion:
    selected_data: DataSetRow | None = next(
        (item for item in data.data_sets if item.id == subject.subject_id), None
    )
    flows: tuple[DataFlowRow, ...] = _discussion_flows(data, subject)
    if view.id != subject.view_id or (
        selected_data is None and not flows and subject.subject_id != view.id
    ):
        raise Missing("model_data_subject")
    linked_ids: set[UUID] = {value.id for flow in flows for value in flow.data_sets}
    if subject.subject_id == view.id:
        linked_ids.update(node.object_id for node in view.nodes)
    data_sets: tuple[DataSetRow, ...] = tuple(
        item for item in data.data_sets if item.id in linked_ids or item.id == subject.subject_id
    )
    source_ids: set[UUID] = {
        identifier for item in data_sets for identifier in item.provenance.source_ids
    } | {identifier for flow in flows for identifier in flow.provenance.source_ids}
    result: ModelDataDiscussion = ModelDataDiscussion(
        source=data.source,
        model_digest=data.model_digest,
        revision_label=data.revision_label,
        subject_id=subject.subject_id,
        view_id=subject.view_id,
        title=selected_data.name
        if selected_data
        else flows[0].name
        if subject.subject_id != subject.view_id
        else view.name,
        data_sets=data_sets,
        flows=flows,
        sources=tuple(pin for pin in pins if pin.id in source_ids),
    )
    if len(result.model_dump_json()) > 32000:
        raise ArchitectureFailure(
            "discussion_context_too_large", "Выберите отдельные данные или поток для обсуждения"
        )
    return result


def _discussion_flows(data: ModelData, subject: ModelDataSubject) -> tuple[DataFlowRow, ...]:
    return tuple(
        item
        for item in data.flows
        if (
            any(usage.view_id == subject.view_id for usage in item.usages)
            if subject.subject_id == subject.view_id
            else item.id == subject.subject_id
            or any(value.id == subject.subject_id for value in item.data_sets)
        )
    )


def discussion_backlink(subject: ModelDataSubject, context: ModelDataDiscussion) -> str:
    query: dict[str, str] = {
        "snapshot": json.dumps(subject.source.model_dump(mode="json"), separators=(",", ":")),
        "view": str(subject.view_id),
        "tab": "matrix",
    }
    if subject.design_scope == "interactions":
        query["section"] = "interactions"
        if subject.subject_id != subject.view_id:
            query[
                "interface"
                if any(item.id == subject.subject_id for item in context.interfaces)
                else "interaction"
            ] = str(subject.subject_id)
    elif subject.subject_id != subject.view_id:
        if any(item.id == subject.subject_id for item in context.data_sets):
            query.update(tab="catalog", data=str(subject.subject_id))
        else:
            query["relation"] = str(subject.subject_id)
    return f"/model?{urlencode(query)}"

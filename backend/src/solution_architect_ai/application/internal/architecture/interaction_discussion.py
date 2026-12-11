"""Pinned calls and linked data retained as separate discussion facts."""

from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.inbound.data_models import (
    DataFlowRow,
    DataSetRow,
    InteractionRow,
    InterfaceRow,
    ModelData,
    ModelDataDiscussion,
)
from solution_architect_ai.application.models.inbound.discussion_models import ModelDataSubject
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.domain.architecture.model import View
from solution_architect_ai.domain.architecture.requirements import SourcePin


def interaction_discussion(
    data: ModelInteractions,
    catalog: ModelData,
    subject: ModelDataSubject,
    pins: tuple[SourcePin, ...],
    view: View,
) -> ModelDataDiscussion:
    interactions: tuple[InteractionRow, ...] = tuple(
        item
        for item in data.interactions
        if (
            any(usage.view_id == view.id for usage in item.usages)
            if subject.subject_id == view.id
            else item.id == subject.subject_id
            or (item.interface is not None and item.interface.id == subject.subject_id)
        )
    )
    interfaces: tuple[InterfaceRow, ...] = tuple(
        item
        for item in data.interfaces
        if item.id == subject.subject_id
        or any(row.interface is not None and row.interface.id == item.id for row in interactions)
    )
    if view.id != subject.view_id or (
        not interactions and not interfaces and subject.subject_id != view.id
    ):
        raise Missing("model_interaction_subject")
    flow_ids: set[UUID] = {flow.id for item in interactions for flow in item.flows}
    flows: tuple[DataFlowRow, ...] = tuple(item for item in catalog.flows if item.id in flow_ids)
    data_ids: set[UUID] = {item.id for flow in flows for item in flow.data_sets}
    data_sets: tuple[DataSetRow, ...] = tuple(
        item for item in catalog.data_sets if item.id in data_ids
    )
    source_ids: set[UUID] = {
        identifier for item in interactions for identifier in item.provenance.source_ids
    }
    source_ids.update(
        identifier for interface in interfaces for identifier in interface.provenance.source_ids
    )
    source_ids.update(identifier for flow in flows for identifier in flow.provenance.source_ids)
    source_ids.update(
        identifier for data_set in data_sets for identifier in data_set.provenance.source_ids
    )
    endpoint_ids: set[UUID] = {
        identifier for row in interactions for identifier in (row.initiator.id, row.receiver.id)
    } | {item.owner.id for item in interfaces if item.owner is not None}
    source_ids.update(
        identifier
        for item in data.systems
        if item.id in endpoint_ids
        for identifier in item.provenance.source_ids
    )
    title: str = (
        view.name
        if subject.subject_id == view.id
        else next(
            (item.name for item in (*interactions, *interfaces) if item.id == subject.subject_id),
            view.name,
        )
    )
    result: ModelDataDiscussion = ModelDataDiscussion(
        source=data.source,
        model_digest=data.model_digest,
        revision_label=data.revision_label,
        subject_id=subject.subject_id,
        view_id=view.id,
        title=title,
        data_sets=data_sets,
        flows=flows,
        sources=tuple(pin for pin in pins if pin.id in source_ids),
        design_scope="interactions",
        interactions=interactions,
        interfaces=interfaces,
    )
    if len(result.model_dump_json()) > 32000:
        raise ArchitectureFailure(
            "discussion_context_too_large",
            "Выберите отдельный интерфейс или взаимодействие для обсуждения",
        )
    return result

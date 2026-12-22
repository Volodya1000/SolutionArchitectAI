from uuid import UUID

from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
)
from solution_architect_ai.application.internal.architecture.export.pages import (
    anchor,
    identifier,
    link,
    page,
    row,
    table,
    text,
)
from solution_architect_ai.application.models.inbound.data_models import (
    DataEntity,
    DataFlowRow,
    InteractionRow,
    ModelData,
)
from solution_architect_ai.application.models.inbound.export_models import ExportFile
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.domain.architecture.model import AccessMode


def _name(entity: DataEntity | None, data_ids: set[UUID]) -> str:
    if not entity:
        return "—"
    return anchor(
        ExportFile.DATA if entity.id in data_ids else ExportFile.SYSTEMS, entity.id, entity.name
    )


def _flow(flow: DataFlowRow, data_ids: set[UUID]) -> str:
    modes: dict[AccessMode, str] = {
        AccessMode.READ: "Чтение",
        AccessMode.WRITE: "Запись",
        AccessMode.READ_WRITE: "Чтение и запись",
        AccessMode.NOT_APPLICABLE: "Не применимо",
    }
    interaction: str = (
        anchor(ExportFile.SYSTEMS, flow.interaction_id, "Связанный вызов")
        if flow.interaction_id
        else "—"
    )
    return row(
        flow.id,
        f"<strong>{text(flow.name)}</strong>{identifier(flow.id, flow.revision)}",
        f"{_name(flow.source, data_ids)} → {_name(flow.target, data_ids)}",
        "<br>".join(anchor(ExportFile.DATA, d.id, d.name) for d in flow.data_sets),
        modes[flow.access_mode] + "<br>" + text(attribute_text(flow.attributes, "purpose")),
        f"{text(flow.periodicity)} / {text(flow.transfer_window)}",
        text(flow.readiness),
        interaction + "<br>" + _name(flow.interface, data_ids),
        endpoints=(flow.source.id, flow.target.id),
    )


def _empty_catalog(contents: str) -> str:
    return (
        f'<section class="empty-catalog"><h2>Эта редакция пока не содержит {contents}</h2>'
        "<p>Комплект содержит только принятые изменения. Если проект уже принят, выберите более новую редакцию.</p>"
        "<p>Иначе откройте «Предложения», проверьте состав первого проекта и нажмите "
        "«Принять в черновик». После этого откройте новую редакцию комплекта.</p></section>"
    )


def data_page(snapshot: ModelData) -> bytes:
    if not snapshot.data_sets and not snapshot.flows:
        return page(snapshot, ExportFile.DATA, _empty_catalog("наборов данных и потоков"))
    data_ids: set[UUID] = {d.id for d in snapshot.data_sets}
    catalog: str = table(
        (
            "Данные",
            "Состав",
            "Владелец",
            "Хранение",
            "Классификация",
            "Срок хранения",
            "Частота / готовность",
        ),
        (
            row(
                d.id,
                f"<strong>{text(d.name)}</strong>{identifier(d.id, d.revision)}",
                text(
                    d.composition
                    or attribute_text(d.attributes, "description")
                    or attribute_text(d.attributes, "purpose")
                ),
                _name(d.owner, data_ids),
                _name(d.storage, data_ids) if d.storage else text(d.storage_description),
                text(d.classification),
                text(d.retention_period),
                f"{text(d.periodicity)} / {text(d.readiness)}",
            )
            for d in snapshot.data_sets
        ),
    )
    matrix: str = table(
        (
            "Поток",
            "Откуда → куда",
            "Данные",
            "Доступ и цель",
            "Частота / окно",
            "Готовность",
            "Вызов / интерфейс",
        ),
        (_flow(flow, data_ids) for flow in snapshot.flows),
        empty="Потоки данных в модели не заданы. Укажите, кто передаёт данные и кто их получает, и примите изменение в черновик.",
    )
    diagram: str = (
        link("index.html#A-03", "Открыть схему потоков →")
        if snapshot.diagram.views
        else "Чтобы появилась схема, добавьте потоки в представление модели"
    )
    return page(
        snapshot,
        ExportFile.DATA,
        f"<h2>Наборы данных</h2>{catalog}<h2>Матрица потоков</h2>{matrix}<p>{diagram}</p><p>Прочерк означает, что значение не указано.</p>",
    )


def _call(call: InteractionRow, data_ids: set[UUID]) -> str:
    return row(
        call.id,
        f"<strong>{text(call.name)}</strong>{identifier(call.id, call.revision)}",
        _name(call.initiator, data_ids),
        _name(call.receiver, data_ids),
        _name(call.interface, data_ids),
        f"{text(call.protocol)} / {text(call.port)}",
        text(call.security),
        text(call.mode),
        "<br>".join(
            anchor(ExportFile.DATA, f.id, f"{f.name} · {f.source.name} → {f.target.name}")
            for f in call.flows
        )
        or "—",
    )


def systems_page(snapshot: ModelInteractions) -> bytes:
    if not snapshot.systems and not snapshot.interfaces and not snapshot.interactions:
        return page(snapshot, ExportFile.SYSTEMS, _empty_catalog("систем и вызовов"))
    known: set[UUID] = {s.id for s in (*snapshot.systems, *snapshot.interfaces)}
    data_ids: set[UUID] = {item.id for item in snapshot.diagram.nodes if item.id not in known}
    catalog: str = table(
        ("Система или компонент", "Тип", "Владелец", "Назначение"),
        (
            row(
                s.id,
                f"<strong>{text(s.name)}</strong>{identifier(s.id, s.revision)}",
                text(
                    {
                        "system": "Система",
                        "platform": "Платформа",
                        "component": "Компонент",
                        "actor": "Участник",
                    }.get(s.kind, s.kind)
                ),
                _name(s.owner, data_ids),
                text(
                    attribute_text(s.attributes, "responsibility")
                    or attribute_text(s.attributes, "purpose")
                ),
            )
            for s in snapshot.systems
        ),
    )
    interfaces: str = table(
        ("Интерфейс", "Владелец", "Протокол", "Порт", "Защита"),
        (
            row(
                i.id,
                text(i.name) + identifier(i.id, i.revision),
                _name(i.owner, data_ids),
                text(i.protocol),
                text(i.port),
                text(i.security),
            )
            for i in snapshot.interfaces
        ),
        empty="Отдельные интерфейсы в модели не заданы. Если они нужны, добавьте их в предложение и примите изменения в черновик.",
    )
    matrix: str = table(
        (
            "Вызов",
            "Инициатор",
            "Получатель",
            "Интерфейс",
            "Протокол / порт",
            "Защита",
            "Режим",
            "Потоки данных",
        ),
        (_call(call, data_ids) for call in snapshot.interactions),
        empty="Системы пока не связаны вызовами. Укажите, кто к кому обращается, и примите изменение в черновик.",
    )
    diagram: str = (
        link("index.html#A-05", "Открыть схему вызовов →")
        if snapshot.diagram.views
        else "Чтобы появилась схема, добавьте вызовы в представление модели"
    )
    return page(
        snapshot,
        ExportFile.SYSTEMS,
        f"<h2>Каталог систем</h2>{catalog}<h2>Интерфейсы</h2>{interfaces}<h2>Матрица вызовов</h2>{matrix}<p>{diagram}</p><p>Прочерк означает, что значение не указано.</p>",
    )

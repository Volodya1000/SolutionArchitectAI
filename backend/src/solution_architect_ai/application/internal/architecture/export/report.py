import re
from collections import Counter
from typing import Final
from uuid import UUID

from solution_architect_ai.application.internal.architecture.export.pages import (
    anchor,
    identifier,
    link,
    page,
    row,
    table,
    text,
)
from solution_architect_ai.application.internal.architecture.export.register import source_label
from solution_architect_ai.application.internal.architecture.export.snapshot import ExportSnapshot
from solution_architect_ai.application.models.inbound.check_models import (
    CheckRecord,
    CheckRule,
    DeadlineRule,
    ReadConfirmation,
    TimeoutRule,
)
from solution_architect_ai.application.models.inbound.export_models import ExportFile
from solution_architect_ai.application.models.inbound.timeout_measurement import (
    HttpObservation,
    RequestMeasurement,
    TimeoutPlan,
)
from solution_architect_ai.domain.architecture.checks import CheckOutcome, Freshness
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Decision,
    DecisionStatus,
)
from solution_architect_ai.domain.architecture.requirements import SourcePin

_OUTCOME: Final[dict[CheckOutcome, str]] = {
    CheckOutcome.PASSED: "Срок соблюдён",
    CheckOutcome.VIOLATION: "Нарушение срока",
    CheckOutcome.NOT_APPLICABLE: "Неприменимо",
    CheckOutcome.NOT_RUN: "Не проверено",
}
_DECISION: Final[dict[DecisionStatus, str]] = {
    DecisionStatus.ACCEPTED: "Принято в модель",
    DecisionStatus.REJECTED: "Отклонено",
    DecisionStatus.PROPOSED: "Предложено",
    DecisionStatus.SUPERSEDED: "Заменено",
}
_MEASUREMENT: Final[dict[CheckOutcome, str]] = {
    CheckOutcome.PASSED: "Ответ получен за отведённое время",
    CheckOutcome.VIOLATION: "Ответ не получен за отведённое время",
    CheckOutcome.NOT_RUN: "Нет заключения по тайм-ауту",
}


def _timeout(plan: TimeoutPlan | None, sample: RequestMeasurement | None) -> str:
    if not plan:
        return "Привязка замера недоступна."
    direction: str = (
        f"Вызов {text(plan.caller)} → {text(plan.receiver)} · тайм-аут {plan.limit_ms} мс"
    )
    if not sample:
        return f"{direction}<br>Замер отсутствует."
    environment: str = {
        "loopback": f"Учебный замер · локальный сервер · задержка {sample.simulated_delay_ms} мс",
        "integration": "Интеграционный стенд",
        "production": "Рабочая среда",
    }[sample.environment]
    result: str = (
        f"HTTP {sample.result.status_code}"
        if isinstance(sample.result, HttpObservation)
        else "Истёк тайм-аут"
        if sample.result.kind == "timeout"
        else "Ошибка сети"
    )
    return (
        f"{direction}<br>{environment} · {sample.measured_at.isoformat()}<br>"
        f"{sample.method} · {sample.elapsed_us / 1000:.3f} мс · {result}<br>"
        "Импортирован один замер. Работа сервиса при другой нагрузке не проверялась."
    )


def _condition(record: CheckRecord) -> str:
    rule: CheckRule = record.command.declaration
    if isinstance(rule, TimeoutRule):
        return _timeout(record.timeout_plan, rule.measurement)
    if isinstance(rule, ReadConfirmation):
        return (
            f"Область — {text(rule.scope)}<br>Основание — {text(rule.reason)}"
            "<br>Остальные условия требования не подтверждены."
        )
    return (
        f"Не позднее <b>{rule.limit} {rule.zone}</b> в тот же день · режим {text(rule.applies_to or 'любой')}"
        f" · в модели <strong>{text(record.actual or 'не задано')}</strong> ({text(record.access)})"
        f"<br>Вне проверки — {text(rule.excluded_conditions or 'прочие условия требования')}"
    )


def _record(snapshot: ExportSnapshot, record: CheckRecord) -> str:
    key: UUID = record.command.operation_id
    rule: CheckRule = record.command.declaration
    status: str = "Актуально" if key in snapshot.journal.current_ids else "Устарело"
    labels: dict[CheckOutcome, str] = _MEASUREMENT if isinstance(rule, TimeoutRule) else _OUTCOME
    outcome: str = labels[record.outcome] if record.outcome else "Частично подтверждено вручную"
    origin: str = "Источник проверен" if record.verified else "Источник не подтверждён"
    flow: str = text(record.flow)
    if key in snapshot.journal.current_ids:
        flow = anchor(ExportFile.DATA, rule.flow_id, record.flow)
    return f"""<article id="{key}"><b>{outcome}</b> · {status} · №{record.command.draft.version} · {flow}
<p>{_condition(record)}</p>
<details><summary>Требование, источник и запись · {text(record.author)}</summary>
<p>{text(record.requirement)} {identifier(rule.requirement_id, rule.revision)}</p>
<p>{origin} · {text(source_label(record.source))} · {text(record.source.quote)}</p>
<code>Версия {record.source.version_id} · SHA-256 {text(record.source.sha256)}</code>
<code>{record.created_at.isoformat()} · {text(record.validator)} · {key} · поток {rule.flow_id}</code>
<code>Модель {record.command.draft.digest} · Зависимости {text(record.dependency_digest)}</code></details></article>"""


def _requirement_label(content: str) -> str:
    code: re.Match[str] | None = re.match(r"^R-\d+\b", content)
    if code:
        return code.group()
    return content if len(content) <= 55 else content[:54].rstrip() + "…"


def _decision_sources(model: ArchitectureModel, decision: Decision) -> list[str]:
    documents: dict[tuple[UUID, UUID], list[SourcePin]] = {}
    for pin in model.sources:
        if isinstance(pin, SourcePin) and pin.id in decision.provenance.source_ids:
            documents.setdefault((pin.document_id, pin.version_id), []).append(pin)
    return [
        text(pins[0].original_name or "Документ")
        + " · "
        + ", ".join(
            anchor(ExportFile.REQUIREMENTS, pin.id, f"Цитата {n}")
            for n, pin in enumerate(pins, start=1)
        )
        for pins in documents.values()
    ]


def _decision(snapshot: ExportSnapshot, decision: Decision, number: int) -> str:
    model: ArchitectureModel = snapshot.model
    current: str = (
        "Актуально" if decision.freshness == Freshness.CURRENT else "Требует перепроверки"
    )
    links: list[str] = [
        anchor(ExportFile.REQUIREMENTS, r.id, r.code or _requirement_label(r.original_text))
        for r in model.requirements
        if any(
            ref.id == r.id and ref.revision == r.revision
            for ref in (*decision.requirement_refs, *decision.provenance.requirement_refs)
        )
    ]
    if snapshot.journal.risks:
        links.append(link("#risks", "Открытые риски ↑"))
    documents: str = "<br>".join(_decision_sources(model, decision))
    return f"""<article id="{decision.id}"><b>Решение №{number} · {_DECISION[decision.status]}</b> · {current}
<h3>{text(decision.proposal)}</h3><p>Основание — {text(" · ".join(decision.provenance.basis))}</p>
<p>Альтернатива — {text(decision.alternative)}</p>
<p>{" · ".join(links)}</p><p>{documents}</p>{identifier(decision.id, decision.revision)}</article>"""


def _risks(snapshot: ExportSnapshot) -> str:
    model: ArchitectureModel = snapshot.model
    risks: str = "".join(f"<li>{text(risk)}</li>" for risk in snapshot.journal.risks)
    assumptions: str = ""
    if model.analysis:
        assumptions = "".join(
            f'<p id="{r.id}">{text(r.status)} · {text(r.consequences)} · Меры — {text(r.mitigation)} · {text(r.resolution_reason)}</p>'
            for r in model.analysis.risks
        )
    if not risks and not assumptions:
        return '<section id="risks"><h2>Открытых рисков нет</h2></section>'
    return f"""<section id="risks" class="risks"><h2>Открытые риски · {len(snapshot.journal.risks)}</h2>
<ul>{risks}</ul>{assumptions}</section>"""


_CHECK_LABELS: Final[dict[str, str]] = {
    "Source fragment evidence": "Проверка цитаты",
    "Architecture rules": "Правила архитектуры",
    "No architecture validator has run": "Проверка архитектурных правил ещё не запускалась",
    "Server-owned immutable document metadata, original bytes and saved parse": (
        "Исходный файл, версия документа и сохранённый текст"
    ),
    "Original bytes, immutable metadata, saved parse and fragment evidence match": (
        "Цитата совпала. Файл, версия и фрагмент проверены."
    ),
}


def _check_label(value: str) -> str:
    return text(_CHECK_LABELS.get(value, value))


def report_page(snapshot: ExportSnapshot) -> bytes:
    model: ArchitectureModel = snapshot.model
    history: tuple[CheckRecord, ...] = snapshot.journal.history
    reports: str = "".join(_record(snapshot, r) for r in history)
    decisions: str = "".join(
        _decision(snapshot, d, n) for n, d in enumerate(model.decisions, start=1)
    )
    labels: dict[CheckOutcome, str] = {
        CheckOutcome.PASSED: "успешно",
        CheckOutcome.VIOLATION: "нарушение",
        CheckOutcome.NOT_RUN: "пропущено",
        CheckOutcome.NOT_APPLICABLE: "неприменимо",
    }
    totals: Counter[str] = Counter(labels[c.result] for c in model.checks)
    summary: str = " · ".join(f"{key} — {count}" for key, count in totals.items()) or "нет записей"
    sources: dict[UUID, str] = {
        pin.id: anchor(ExportFile.REQUIREMENTS, pin.id, f"Цитата №{n}")
        for n, pin in enumerate(model.sources, start=1)
        if isinstance(pin, SourcePin)
    }
    checks: str = table(
        ("Условие", "Результат", "Основание", "Пояснение"),
        (
            row(
                c.id,
                _check_label(c.subject)
                + "".join("<br>" + sources[pin_id] for pin_id in c.source_ids if pin_id in sources),
                f"{labels[c.result]} · "
                + ("Актуально" if c.freshness == Freshness.CURRENT else "Требует перепроверки"),
                _check_label(c.basis),
                _check_label(c.details),
            )
            for c in model.checks
        ),
    )
    missing: str = (
        ""
        if not history
        or any(
            isinstance(r.command.declaration, DeadlineRule)
            and r.command.operation_id in snapshot.journal.current_ids
            for r in history
        )
        else "<p>Актуальной проверки срока нет.</p>"
    )
    return page(
        snapshot,
        ExportFile.REPORT,
        f"<p>{link('#checks', 'Проверки и замеры')} · {link('#decisions', 'Решения и альтернативы')} · {link('#model', 'Проверки модели')}</p>"
        f'{_risks(snapshot)}<h2 id="checks">Проверки и замеры · {len(history)}</h2>{missing}'
        f"{'<p>Срок готовности и ручная проверка чтения данных не подтверждают время ответа.</p>' if history else ''}"
        f"{reports or '<p>Проверки не запускались.</p>'}"
        f'<h2 id="decisions">Решения и альтернативы</h2>{decisions or "<p>Решений нет.</p>"}'
        f'<details id="model"><summary>Записи модели · {summary}</summary>'
        f"<p>Проверка цитаты не подтверждает выполнение требования. После изменения модели прежние результаты требуют перепроверки.</p>{checks}</details>",
    )

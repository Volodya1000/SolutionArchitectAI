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
    DeadlineRule,
    ReadConfirmation,
)
from solution_architect_ai.application.models.inbound.export_models import ExportFile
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


def _condition(record: CheckRecord) -> str:
    rule: DeadlineRule | ReadConfirmation = record.command.declaration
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
    rule: DeadlineRule | ReadConfirmation = record.command.declaration
    status: str = "Актуально" if key in snapshot.journal.current_ids else "Устарело"
    outcome: str = _OUTCOME[record.outcome] if record.outcome else "Частично подтверждено вручную"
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


def _decision(model: ArchitectureModel, decision: Decision) -> str:
    current: str = (
        "Актуально" if decision.freshness == Freshness.CURRENT else "Требует перепроверки"
    )
    links: list[str] = [
        anchor(ExportFile.REQUIREMENTS, r.id, r.code or r.original_text[:55])
        for r in model.requirements
        if any(
            ref.id == r.id and ref.revision == r.revision
            for ref in (*decision.requirement_refs, *decision.provenance.requirement_refs)
        )
    ]
    links.extend(
        anchor(ExportFile.REQUIREMENTS, p.id, source_label(p))
        for p in model.sources
        if isinstance(p, SourcePin) and p.id in decision.provenance.source_ids
    )
    return f"""<article id="{decision.id}"><b>{_DECISION[decision.status]}</b> · {current}
<h3>{text(decision.proposal)}</h3><p>Основание — {text(" · ".join(decision.provenance.basis))}</p>
<p>Альтернатива — {text(decision.alternative)}</p>
<p>{" · ".join(links)}</p>{identifier(decision.id, decision.revision)}
{link("#risks", "Открытые риски ↑")}</article>"""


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


def report_page(snapshot: ExportSnapshot) -> bytes:
    model: ArchitectureModel = snapshot.model
    history: tuple[CheckRecord, ...] = snapshot.journal.history
    reports: str = "".join(_record(snapshot, r) for r in history)
    decisions: str = "".join(_decision(model, d) for d in model.decisions)
    labels: dict[CheckOutcome, str] = {
        CheckOutcome.PASSED: "успешно",
        CheckOutcome.VIOLATION: "нарушение",
        CheckOutcome.NOT_RUN: "пропущено",
        CheckOutcome.NOT_APPLICABLE: "неприменимо",
    }
    totals: Counter[str] = Counter(labels[c.result] for c in model.checks)
    summary: str = " · ".join(f"{key} — {count}" for key, count in totals.items()) or "нет записей"
    checks: str = table(
        ("Условие", "Результат", "Основание", "Пояснение"),
        (
            row(
                c.id,
                text(c.subject),
                f"{labels[c.result]} · {text(c.freshness)}",
                text(c.basis),
                text(c.details),
            )
            for c in model.checks
        ),
    )
    missing: str = (
        ""
        if not history
        or any(
            r.outcome and r.command.operation_id in snapshot.journal.current_ids for r in history
        )
        else "<p>Актуальной проверки срока нет.</p>"
    )
    return page(
        snapshot,
        ExportFile.REPORT,
        f"<p>{link('#checks', 'Проверки срока загрузки')} · {link('#decisions', 'Решения и альтернативы')} · {link('#model', 'Проверки модели')}</p>"
        f'{_risks(snapshot)}<h2 id="checks">Проверки срока загрузки · {len(history)}</h2>{missing}'
        f"{'<p>Срок загрузки не подтверждает производительность. Нужен отдельный замер.</p>' if history else ''}"
        f"{reports or '<p>Проверки не запускались.</p>'}"
        f'<h2 id="decisions">Решения и альтернативы</h2>{decisions or "<p>Решений нет.</p>"}'
        f'<details id="model"><summary>Записи модели · {summary}</summary>'
        f"<p>Проверка цитаты не подтверждает выполнение требования.</p>{checks}</details>",
    )

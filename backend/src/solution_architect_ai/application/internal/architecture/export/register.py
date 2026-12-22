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
from solution_architect_ai.application.internal.architecture.export.snapshot import ExportSnapshot
from solution_architect_ai.application.models.inbound.export_models import ExportFile
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisSnapshot,
    RevisionAudit,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    EntityRevision,
    RelationshipKind,
)
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin


def source_label(pin: SourcePin) -> str:
    name: str = pin.original_name or "Документ"
    section: str = pin.locator.path.strip() if pin.locator else ""
    return f"{name} · {section}" if section and section != name else name


def answer_record(answer: AnalysisAnswer) -> str:
    details: str = ""
    if answer.assumption and answer.risk_id:
        status: str = {
            "pending": "Подлежит верификации",
            "confirmed": "Подтверждено",
            "rejected": "Отклонено",
        }.get(answer.resolution, answer.resolution)
        details = (
            f"<p><b>Допущение · {text(status)}</b> · {text(answer.resolution_reason)}</p>"
            f"<p>Проверяет {text(answer.assumption.responsible)} · {text(answer.assumption.verification_condition)} · "
            f"{anchor(ExportFile.REPORT, answer.risk_id, 'Риск и меры')}</p>"
        )
    audit: str = ""
    if answer.revision_audit is not None:
        revision: RevisionAudit = answer.revision_audit
        audit = (
            f"<p>Пересмотр · {text(revision.author)} · {text(revision.at.isoformat())} · {text(revision.reason)}</p>"
            + "<details><summary>История редакций</summary>"
            + "".join(
                f"<p>Редакция {r.revision} · {text(r.author)} · {text(r.created_at.isoformat())} · {text(r.text)} · {text(r.basis)}</p>"
                for r in revision.previous_revisions
            )
            + "</details>"
        )
    return (
        f"<p>{text(answer.text)} · Первоначальный автор: {text(answer.author)} · {text(answer.created_at.isoformat())} · вопрос v{answer.question_revision}</p>"
        f"<p>Основание — {text(answer.basis)}</p>{details}{audit}"
    )


def _questions(analysis: AnalysisSnapshot | None) -> str:
    if not analysis:
        return "<p>Анализ не импортирован.</p>"
    versions: set[tuple[UUID, int]] = {
        (a.question_id, a.question_revision) for a in analysis.answers
    }
    current: set[tuple[UUID, int]] = {(q.id, q.revision) for q in analysis.questions}
    previous: str = "".join(
        f"<article><b>{text(q.text)} · v{q.revision}</b>"
        + "".join(
            answer_record(a)
            for a in analysis.answers
            if (a.question_id, a.question_revision) == (q.id, q.revision)
        )
        + "</article>"
        for q in analysis.question_history
        if (q.id, q.revision) in versions - current
    )
    return table(
        ("Вопрос", "Основание", "Статус", "Ответы и допущения"),
        (
            row(
                q.id,
                text(q.text) + identifier(q.id, q.revision),
                text(q.basis),
                text(
                    {"open": "Открыт", "answered": "Получен ответ", "assumed": "Допущение"}.get(
                        q.status, q.status
                    )
                ),
                "".join(
                    answer_record(a)
                    for a in analysis.answers
                    if (a.question_id, a.question_revision) == (q.id, q.revision)
                )
                or "—",
            )
            for q in analysis.questions
        ),
    ) + (f"<h3>Ответы на предыдущие редакции вопросов</h3>{previous}" if previous else "")


def _references(model: ArchitectureModel, req: Requirement) -> str:
    ref: EntityRevision = EntityRevision(req.id, req.revision)
    links: list[str] = []
    for relation in model.relationships:
        if ref not in relation.provenance.requirement_refs:
            continue
        if relation.kind == RelationshipKind.DATA_FLOW:
            links.append(anchor(ExportFile.DATA, relation.id, relation.name))
        elif relation.kind == RelationshipKind.INTERACTION:
            links.append(anchor(ExportFile.SYSTEMS, relation.id, relation.name))
    links.extend(
        anchor(ExportFile.REPORT, d.id, f"Решение №{number}")
        for number, d in enumerate(model.decisions, start=1)
        if ref in (*d.requirement_refs, *d.provenance.requirement_refs)
    )
    if model.analysis:
        links.extend(
            link(f"#{q.id}", "Вопрос")
            for q in model.analysis.questions
            if req.id in q.requirement_ids
        )
    if not links:
        return "—"
    return (
        f"<details><summary>Показать связи ({len(links)})</summary>"
        + "<br>".join(links)
        + "</details>"
    )


def _requirement(model: ArchitectureModel, req: Requirement) -> str:
    wording: str = f"<strong>{text(req.original_text)}</strong>{identifier(req.id, req.revision)}"
    if req.normalized_text and req.normalized_text != req.original_text:
        wording += f"<p>Формулировка модели</p><p>{text(req.normalized_text)}</p>"
    quotes: str = "".join(
        f"<p>{link('#' + str(p.id), source_label(p))} · "
        f"{'Цитата проверена' if p.evidence_status == 'verified' else 'Цитата не подтверждена'}</p>"
        for p in req.evidence
    )
    return row(
        req.id,
        wording,
        text(
            {"accepted": "Принято", "needs_review": "Требует проверки"}.get(req.status, req.status)
        ),
        quotes or "Источник не указан",
        _references(model, req),
    )


def _source_rows(model: ArchitectureModel) -> str:
    repeated: dict[UUID, UUID] = {
        pin.id: req.id
        for req in model.requirements
        for pin in req.evidence
        if pin.quote and pin.quote in (req.original_text, req.normalized_text)
    }
    return table(
        ("Файл и фрагмент", "Версия источника", "Выдержка"),
        (
            row(
                pin.id,
                text(source_label(pin)) + identifier(pin.id),
                f"<details><summary>Версия и SHA-256</summary><code>{pin.version_id}</code><code>{text(pin.sha256)}</code></details>",
                link("#" + str(repeated[pin.id]), "Текст совпадает. Открыть требование")
                if pin.id in repeated
                else text(pin.quote),
            )
            for pin in model.sources
            if isinstance(pin, SourcePin)
        ),
    )


def register_page(snapshot: ExportSnapshot) -> bytes:
    model: ArchitectureModel = snapshot.model
    analysis: AnalysisSnapshot | None = model.analysis
    origin: str = "Требования из принятого анализа" if analysis else "Без анализа"
    risks: str = " · " + link("A-07.html#risks", "Открытые риски") if snapshot.journal.risks else ""
    registry: str = table(
        ("Требование", "Статус", "Основания", "Связи"),
        (_requirement(model, r) for r in sorted(model.requirements, key=lambda r: r.original_text)),
    )
    sources: str = _source_rows(model)
    return page(
        snapshot,
        ExportFile.REQUIREMENTS,
        f"<p>{origin} · {link('#questions', 'Вопросы и ответы')} · {link('#sources', 'Источники')}{risks}</p>"
        f'<h2>Реестр · {len(model.requirements)}</h2>{registry}<h2 id="questions">Вопросы и ответы</h2>{_questions(analysis)}'
        f'<h2 id="sources">Версии и цитаты источников</h2>{sources}',
    )

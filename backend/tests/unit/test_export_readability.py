from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.internal.architecture.export.catalogs import (
    data_page,
    systems_page,
)
from solution_architect_ai.application.internal.architecture.export.register import register_page
from solution_architect_ai.application.internal.architecture.export.report import report_page
from solution_architect_ai.application.internal.architecture.export.snapshot import ExportSnapshot
from solution_architect_ai.application.internal.architecture.proposals.data_projection import (
    model_data,
)
from solution_architect_ai.application.internal.architecture.proposals.interaction_projection import (
    model_interactions,
)
from solution_architect_ai.application.models.inbound.check_models import CheckJournal
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.export_models import ExportPin
from solution_architect_ai.application.models.outbound.diagram_models import DiagramSourceIdentity
from solution_architect_ai.domain.architecture.checks import CheckOutcome, CheckResult
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance
from solution_architect_ai.domain.architecture.model import ArchitectureModel, Decision
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


def analysis_only(normalized: str = "Показать карточку") -> ExportSnapshot:
    task: UUID = UUID(int=1)
    draft: DraftDiagramSource = DraftDiagramSource(version=2, digest="a" * 64)
    source: SourcePin = SourcePin(
        UUID(int=2),
        UUID(int=3),
        UUID(int=4),
        "b" * 64,
        original_name="Музей.md",
        quote="Показать карточку",
        evidence_status=EvidenceStatus.VERIFIED,
    )
    req: Requirement = Requirement(
        UUID(int=5),
        1,
        None,
        RequirementCategory.FUNCTIONAL,
        "Показать карточку",
        normalized,
        "needs_review",
        (source,),
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=6), "Accepted analysis", requirements=(req,), sources=(source,)
    )
    name: str = "Черновик №2 · abc"
    return ExportSnapshot(
        ExportPin(task_id=task, draft=draft, journal_digest="c" * 64),
        DiagramSourceIdentity(task, draft, name, draft.digest),
        model,
        b"{}",
        CheckJournal(version=2, draft=draft, issues=(), history=(), current_ids=(), risks=()),
        model_data(model, draft, task, draft.digest, name),
        model_interactions(model, draft, task, draft.digest, name),
    )


def test_register_keeps_one_copy_and_an_addressable_source() -> None:
    html: str = register_page(analysis_only()).decode()
    assert html.count("Показать карточку") == 1
    assert "Музей.md" in html
    assert 'id="' + str(UUID(int=2)) + '"' in html
    assert "b" * 64 in html
    assert "Accepted analysis" not in html


def test_register_keeps_distinct_normalization_and_escapes_it() -> None:
    html: str = register_page(analysis_only("Вывести <название>")).decode()
    assert "Показать карточку" in html
    assert "Вывести &lt;название&gt;" in html


def test_empty_catalogues_explain_which_action_populates_them() -> None:
    snapshot: ExportSnapshot = analysis_only()
    for html in (data_page(snapshot.data).decode(), systems_page(snapshot.systems).decode()):
        assert "Принять в черновик" in html
        assert "Предложения" in html
        assert "Нет записей в этой редакции" not in html


def test_empty_check_history_does_not_imply_a_performance_problem() -> None:
    html: str = report_page(analysis_only()).decode()
    assert "Проверки не запускались" in html
    assert "Срок загрузки" not in html
    assert "Журнал P08" not in html


def test_source_checks_explain_stale_results_in_russian() -> None:
    snapshot: ExportSnapshot = analysis_only()
    check: CheckResult = CheckResult(
        id=UUID(int=10),
        subject="Source fragment evidence",
        result=CheckOutcome.PASSED,
        basis="Server-owned immutable document metadata, original bytes and saved parse",
        details="Original bytes, immutable metadata, saved parse and fragment evidence match",
        source_ids=(UUID(int=2),),
    )
    pending: CheckResult = CheckResult(
        UUID(int=11), "Architecture rules", "No architecture validator has run"
    )
    model: ArchitectureModel = replace(snapshot.model, checks=(check, pending))
    html: str = report_page(replace(snapshot, model=model)).decode()
    assert "Проверка цитаты" in html
    assert "успешно · Требует перепроверки" in html
    assert "Исходный файл" in html
    assert "Цитата совпала" in html
    assert "Проверка архитектурных правил ещё не запускалась" in html
    for token in (
        "stale",
        check.subject,
        check.basis,
        check.details,
        pending.subject,
        pending.basis,
    ):
        assert token not in html


def test_two_fragments_of_one_document_retain_distinct_links_without_repeating_filename() -> None:
    snapshot: ExportSnapshot = analysis_only()
    pin: SourcePin = snapshot.model.requirements[0].evidence[0]
    other: SourcePin = replace(pin, id=UUID(int=8), quote="Другой фрагмент")
    decision: Decision = Decision(
        UUID("be5fafd7-0000-0000-0000-000000000001"),
        "Использовать каталог",
        "Локальная копия",
        Provenance("proposal", "Автор", source_ids=(pin.id, other.id)),
        requirement_refs=(EntityRevision(UUID(int=5), 1),),
    )
    model: ArchitectureModel = replace(snapshot.model, sources=(pin, other), decisions=(decision,))
    saved: ExportSnapshot = replace(snapshot, model=model)
    report: str = report_page(saved).decode()
    assert report.count("Музей.md") == 1
    assert f"A-01.html#{pin.id}" in report
    assert f"A-01.html#{other.id}" in report
    register: str = register_page(saved).decode()
    assert f"A-07.html#{decision.id}" in register
    assert "Решение · be5fafd7" not in register
    assert "Решение №1" in register
    assert "Открытые риски" not in register


def test_each_offline_decision_leads_back_to_risks_only_when_the_journal_has_them() -> None:
    snapshot: ExportSnapshot = analysis_only()
    decisions: tuple[Decision, ...] = tuple(
        Decision(UUID(int=n), "Проверить справочник", "Отказ", Provenance("proposal", "Автор"))
        for n in (7, 8)
    )
    saved: ExportSnapshot = replace(snapshot, model=replace(snapshot.model, decisions=decisions))
    jump: str = 'href="#risks">Открытые риски ↑</a>'
    assert jump not in report_page(saved).decode()
    journal: CheckJournal = saved.journal.model_copy(update={"risks": ("N-01 · Проверить срок",)})
    report: str = report_page(replace(saved, journal=journal)).decode()
    for decision in decisions:
        article: str = report.split(f'<article id="{decision.id}">', 1)[1].split("</article>", 1)[0]
        assert jump in article
    assert report.count('id="risks"') == 1
    assert "N-01 · Проверить срок" in report

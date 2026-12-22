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
from solution_architect_ai.domain.architecture.model import ArchitectureModel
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

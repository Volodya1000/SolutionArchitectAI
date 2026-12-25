from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from backend.test_helpers.proposals import proposal_record
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    preview_view,
)
from solution_architect_ai.application.internal.architecture.sources.proposal_source import (
    source_view,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignAlternative,
    DesignCitation,
    DesignClaim,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    ContextSnapshotIdentity,
    DesignAlias,
    DesignAnalysisRef,
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignDelta,
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalEvidence,
    ProposalView,
)
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisAssumption,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator


def test_question_card_retains_gap_and_exact_answer_identity() -> None:
    analysis_ref: DesignAnalysisRef = DesignAnalysisRef(
        "answer", UUID(int=11), 2, UUID(int=12), 3, UUID(int=13), 4, UUID(int=14)
    )
    context: DesignContext = DesignContext(
        ArchitectureModel(UUID(int=1), "Срез"),
        EntityRevision(UUID(int=2), 1),
        UUID(int=3),
        "Запрос",
        None,
        (
            DesignAlias(
                "A1",
                SubjectRef(SubjectKind.REQUIREMENT, UUID(int=2)),
                "Ответ архитектора",
                analysis_ref=analysis_ref,
            ),
        ),
        "{}",
        ContextSnapshotIdentity("{}").digest,
        (),
    )
    answer: AnalysisAnswer = AnalysisAnswer(
        UUID(int=11),
        UUID(int=12),
        UUID(int=13),
        4,
        UUID(int=14),
        "assumption",
        "Ответ архитектора",
        "Пока не проверено",
        UUID(int=15),
        "Мария",
        datetime(2026, 12, 1, tzinfo=UTC),
        (UUID(int=2),),
        assumption=AnalysisAssumption(
            "Мария", "Сверить каталог", "Ошибка владельца", "Проверить перед принятием"
        ),
        revision=2,
    )
    context = replace(
        context,
        model=replace(
            context.model,
            analysis=AnalysisSnapshot(
                UUID(int=12), 3, 0, "d" * 64, (context.requirement_ref,), answers=(answer,)
            ),
        ),
    )
    response: DesignResponse = DesignResponse(
        result=DesignNeedsInput(
            tag="needs_input",
            question="Кто выполняет восстановление?",
            gap="Граница ответственности не указана",
            dependent_decision="Назначить исполнителя",
            available_evidence=(DesignCitation(ref="A1", quote="Ответ архитектора"),),
        )
    )
    base: ProposalView = ProposalView.model_validate(
        proposal_record(UUID(int=4), task_id=UUID(int=6)).view.model_dump()
        | {"proposal_id": UUID(int=5)}
    )
    card: ProposalView = preview_view(
        base,
        response,
        DesignPreview(DesignPreviewStatus.NEEDS_INPUT),
        "{}",
        context,
    )
    assert card.review_digest == "690a7bcfca5911f6cc3c4fa688195587f16684c731c0e1c2ee73573758777e5d"
    assert card.gap == "Граница ответственности не указана"
    assert card.dependent_decision == "Назначить исполнителя"
    evidence: ProposalEvidence = card.evidence[0]
    assert (evidence.kind, evidence.entity_id, evidence.revision) == ("answer", UUID(int=11), 2)
    assert evidence.analysis_ref is not None
    assert evidence.analysis_ref.question_id == UUID(int=13)
    assert evidence.analysis_ref.question_revision == 4
    assert evidence.analysis_ref.decision_id == UUID(int=14)
    assert evidence.analysis_ref.unverified_assumption
    assert evidence.analysis_ref.status == "pending"
    assert evidence.analysis_ref.author == "Мария"
    assert evidence.analysis_ref.created_at == datetime(2026, 12, 1, tzinfo=UTC)
    assert evidence.context_text == "Ответ архитектора"


def test_ready_card_retains_model_declared_unknown_conditions() -> None:
    citation: DesignCitation = DesignCitation(ref="R1", quote="Обязанность")
    claim: DesignClaim = DesignClaim(statement="Выбор зависит от владельца", evidence=(citation,))
    response: DesignResponse = DesignResponse(
        result=DesignProposal(
            tag="propose",
            requirement_ref="R1",
            choice=ReuseComponent(tag="reuse_component", existing_ref="C1"),
            rationale=claim,
            considered_candidates=(),
            alternative=DesignAlternative(
                description="Другой обработчик",
                consequences="Отдельное сопровождение",
                boundaries="Внутри системы",
                evidence=(citation,),
            ),
            unknown_conditions=("Владелец пока не проверен",),
        )
    )
    context: DesignContext = DesignContext(
        ArchitectureModel(UUID(int=1), "Срез"),
        EntityRevision(UUID(int=2), 1),
        UUID(int=3),
        "Запрос",
        None,
        (DesignAlias("R1", SubjectRef(SubjectKind.REQUIREMENT, UUID(int=2)), "Обязанность"),),
        "{}",
        ContextSnapshotIdentity("{}").digest,
        (),
    )
    card: ProposalView = preview_view(
        proposal_record(UUID(int=4)).view,
        response,
        DesignPreview(
            DesignPreviewStatus.READY,
            candidate=context.model,
            candidate_digest="b" * 64,
            review_digest="c" * 64,
            diff=(DesignDelta("/decision", None, "{}"),),
        ),
        "{}",
        context,
    )
    assert card.unknown_conditions == ("Владелец пока не проверен",)


def test_source_link_uses_historical_ids_and_readable_locator() -> None:
    pin: SourcePin = SourcePin(
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
        "a" * 64,
        fragment_id=UUID(int=4),
        locator=SourceLocator(LocatorKind.LINES, 7, 9, "BRD §2"),
        quote="Обязанность",
    )
    assert source_view(pin).locator == "Строки 7-9 · BRD §2"
    assert source_view(pin).view_url == f"/documents?version={UUID(int=3)}&fragment={UUID(int=4)}"

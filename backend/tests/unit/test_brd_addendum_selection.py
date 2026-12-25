from datetime import UTC, datetime
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.brd_addendum_errors import BrdAddendumConflict
from solution_architect_ai.application.internal.documents.brd_addendum import (
    eligible_basis,
    select_basis,
)
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    AddendumDecisionPin,
    PrepareBrdAddendum,
    SaveBrdAddendum,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.domain.requirements import EvidenceStatus

SHA: Final[str] = "a" * 64


@pytest.fixture(name="version")
def source_version() -> DocumentVersionView:
    return DocumentVersionView(
        file_id=uuid4(),
        version_id=uuid4(),
        task_id=uuid4(),
        sha256=SHA,
        mime_type="text/plain",
        size=10,
        original_name="BRD.txt",
        uploaded_at=datetime.now(UTC),
        storage_key=f"{uuid4()}/{uuid4()}",
    )


def answer_basis(version: DocumentVersionView, *, source_sha: str = SHA) -> AddendumBasis:
    question_id: UUID = uuid4()
    return AddendumBasis(
        question=ClarificationQuestion(
            id=question_id,
            gap_key="retention",
            text="Как хранить?",
            basis="Срок не указан",
            dependent_decision="Хранилище",
            blocking=True,
            requirement_ids=[uuid4()],
            sources=[
                SourceRef(
                    file_id=version.file_id,
                    version_id=version.version_id,
                    sha256=source_sha,
                    fragment_id=str(uuid4()),
                    locator=None,
                    quote="Исходная цитата",
                    status=EvidenceStatus.VERIFIED,
                    reason=None,
                )
            ],
        ),
        decision=DecisionResult(
            operation_id=uuid4(),
            run_id=uuid4(),
            question_id=question_id,
            question_revision=1,
            decision_id=uuid4(),
            kind="answer",
            text="Хранить 45 дней.",
            basis="Решение архитектора",
            author_id=uuid4(),
            author="Архитектор",
            created_at=datetime.now(UTC),
            requirement_ids=(uuid4(),),
            source_versions=(SourceVersion(version_id=version.version_id, sha256=SHA),),
        ),
    )


def test_selection_checks_quote_hash_and_decision_revision(version: DocumentVersionView) -> None:
    candidate: AddendumBasis = answer_basis(version)
    selected: list[AddendumBasis] = select_basis(
        [candidate],
        [AddendumDecisionPin(decision_id=candidate.decision.decision_id, revision=1)],
        version,
    )
    assert selected == [candidate]
    with pytest.raises(BrdAddendumConflict, match="addendum_decision_changed"):
        select_basis(
            [candidate],
            [AddendumDecisionPin(decision_id=candidate.decision.decision_id, revision=2)],
            version,
        )
    mismatched: AddendumBasis = answer_basis(version, source_sha="b" * 64)
    assert not eligible_basis(mismatched, version)
    with pytest.raises(BrdAddendumConflict, match="addendum_source_mismatch"):
        select_basis(
            [mismatched],
            [AddendumDecisionPin(decision_id=mismatched.decision.decision_id, revision=1)],
            version,
        )


def test_addendum_commands_reject_duplicate_and_empty_selection() -> None:
    pin: AddendumDecisionPin = AddendumDecisionPin(decision_id=uuid4(), revision=1)
    with pytest.raises(ValidationError, match="Duplicate decisions"):
        PrepareBrdAddendum(decisions=[pin, pin])
    with pytest.raises(ValidationError, match="At least one basis is required"):
        PrepareBrdAddendum(decisions=[])
    with pytest.raises(ValidationError, match="blank"):
        SaveBrdAddendum(operation_id=uuid4(), decisions=[pin], text=" \n\t")
    command: SaveBrdAddendum = SaveBrdAddendum(
        operation_id=uuid4(), decisions=[pin], text="  Текст\n\n"
    )
    assert command.text == "  Текст\n\n"

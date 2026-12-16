from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.proposals.discussion_basis import (
    require_sources,
)
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumDecisionPin,
)
from solution_architect_ai.application.models.inbound.clarification_models import SourceVersion
from solution_architect_ai.application.models.inbound.discussion_basis import DiscussionSelection
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.domain.requirements import EvidenceStatus


@pytest.mark.parametrize(
    ("identifier", "digest"),
    [(uuid4(), None), (None, "c" * 64), (uuid4(), "f" * 63)],
)
def test_versioned_addendum_needs_both_id_and_sha256(
    identifier: UUID | None, digest: str | None
) -> None:
    with pytest.raises(ValidationError, match="addendum"):
        DiscussionSelection(
            refinement_id=uuid4(),
            revision=1,
            run_id=uuid4(),
            requirement_id=uuid4(),
            addendum_id=identifier,
            addendum_sha256=digest,
        )


def test_decision_cannot_be_selected_with_two_revisions() -> None:
    identity: UUID = uuid4()
    with pytest.raises(ValidationError, match="Duplicate discussion decisions"):
        DiscussionSelection(
            refinement_id=uuid4(),
            revision=1,
            run_id=uuid4(),
            requirement_id=uuid4(),
            decisions=(
                AddendumDecisionPin(decision_id=identity, revision=1),
                AddendumDecisionPin(decision_id=identity, revision=2),
            ),
        )


def test_decision_source_hash_must_match_even_when_version_is_current() -> None:
    pin: SourceVersion = SourceVersion(version_id=uuid4(), sha256="a" * 64)
    with pytest.raises(ArchitectureFailure) as failure:
        require_sources([], [pin], {pin.version_id: (uuid4(), "b" * 64)}, [])
    assert failure.value.code == "proposal_source_changed"


def test_prior_question_evidence_is_retained_alongside_the_current_version() -> None:
    file_id: UUID = uuid4()
    previous: UUID = UUID(int=1)
    current: UUID = UUID(int=2)
    earlier: SourceRef = SourceRef(
        file_id=file_id,
        version_id=previous,
        sha256="a" * 64,
        fragment_id="original",
        quote="Old rule",
        status=EvidenceStatus.VERIFIED,
        reason=None,
        locator=None,
    )
    active: SourceVersion = SourceVersion(version_id=current, sha256="b" * 64)
    assert require_sources([], [active], {current: (file_id, active.sha256)}, [earlier]) == (
        SourceVersion(version_id=previous, sha256="a" * 64),
        active,
    )

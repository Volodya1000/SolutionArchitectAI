from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.internal.architecture.workspace.draft_mapping import (
    draft_view,
)
from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
    ValidationView,
)
from solution_architect_ai.application.models.inbound.discussion_models import DiscussionView
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Provenance,
)
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


@pytest.mark.parametrize("kind", ["source", "requirement", "decision", "model_data"])
def test_discussion_subject_requires_its_own_identity(kind: str) -> None:
    with pytest.raises(ValidationError):
        DiscussionView.model_validate(
            {
                "chat_id": UUID(int=1),
                "kind": kind,
                "title": "Discussion",
                "analysis_id": None,
                "requirement_id": None,
                "version_id": None,
                "fragment_id": None,
                "version_ids": [],
                "history_id": None,
                "backlink": "/discussion",
            }
        )


def test_documentary_source_remains_a_candidate_without_complete_evidence() -> None:
    pin: SourcePin = SourcePin(UUID(int=1), UUID(int=2), UUID(int=3), "a" * 64)
    with pytest.raises(ValueError, match=r"complete|Complete"):
        pin.complete_evidence()


@pytest.mark.parametrize("valid", [True, False])
def test_validation_view_cannot_disagree_with_its_issues(valid: bool) -> None:
    issues: tuple[ValidationIssue, ...] = (
        (ValidationIssue("invalid_revision", UUID(int=1), "revision", "Invalid"),) if valid else ()
    )
    with pytest.raises(ValidationError, match="issues"):
        ValidationView(valid=valid, issues=issues)


def test_historical_validation_does_not_certify_a_current_checked_snapshot() -> None:
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=1),
        "Candidate",
        objects=(
            ArchitectureObject(
                UUID(int=2),
                "System",
                ObjectKind.SYSTEM,
                Provenance("manual", "Architect"),
                revision=0,
            ),
        ),
    )
    canonical: str = JsonArchitectureCodec().encode(model)
    revision: DraftRevision = DraftRevision(
        UUID(int=3),
        1,
        1,
        canonical,
        canonical,
        ValidationResult(),
        UUID(int=4),
        "Architect",
        datetime(2026, 12, 1, tzinfo=UTC),
    )
    view: DraftView = draft_view(revision, JsonArchitectureCodec())
    assert view.raw_json == canonical
    assert view.canonical_json == canonical
    assert view.model is not None
    assert view.validation.valid  # Historical diagnostics are pinned to the saved revision.
    decoded: DecodedModel = JsonArchitectureCodec().decode(canonical)
    assert not decoded.validation.valid
    assert decoded.validated is None
    assert any(issue.code == "invalid_revision" for issue in decoded.validation.issues)


@pytest.mark.parametrize(
    "changes",
    [
        {
            "kind": "decision",
            "decision_id": UUID(int=4),
            "draft_version": 1,
            "analysis_id": UUID(int=9),
        },
        {
            "kind": "decision",
            "decision_id": UUID(int=4),
            "draft_version": 1,
            "model_subject_id": UUID(int=9),
        },
        {
            "kind": "source",
            "version_id": UUID(int=2),
            "fragment_id": UUID(int=3),
            "version_ids": [UUID(int=2)],
            "decision_id": UUID(int=9),
        },
        {
            "kind": "source",
            "version_id": UUID(int=2),
            "fragment_id": UUID(int=3),
            "version_ids": [],
        },
    ],
)
def test_discussion_cannot_mix_subjects_or_lose_its_source_version(
    changes: dict[str, object],
) -> None:
    payload: dict[str, object] = {
        "chat_id": UUID(int=1),
        "title": "Discussion",
        "analysis_id": None,
        "requirement_id": None,
        "version_id": None,
        "fragment_id": None,
        "version_ids": [],
        "history_id": None,
        "backlink": "/discussion",
    }
    with pytest.raises(
        ValidationError, match=r"identifiers|model data|version list|Only a decision"
    ):
        DiscussionView.model_validate(payload | changes)

from typing import Final
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.task_models import (
    TaskBinding,
    TaskBranchRef,
    TaskGitState,
)
from solution_architect_ai.domain.task_branches import task_branch_ref
from solution_architect_ai.infrastructure.git.git_commands import require_branch

TASK: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Карточка зала", "kartochka-zala"),
        ("  Вызовы API / v2.0 -  Ёж", "vyzovy-api-v2-0-yozh"),
        (".. / ✨", "architecture"),
        ("A" * 47 + " B", "a" * 47),
        ("A" * 52, "a" * 48),
    ],
)
def test_generate_ref_from_title_and_full_id(title: str, expected: str) -> None:
    other_id: UUID = UUID(int=3)
    assert task_branch_ref(TASK, title) == f"refs/heads/task/{expected}-{TASK}"
    assert task_branch_ref(other_id, title) == f"refs/heads/task/{expected}-{other_id}"


def binding(branch: str) -> TaskBinding:
    return TaskBinding(
        TASK, UUID(int=2), UUID(int=3), UUID(int=4), branch, "a" * 40, "b" * 40, TaskGitState.READY
    )


@pytest.mark.parametrize("prefix", ["", "kartochka-zala-", "catalog-v2-"])
def test_binding_and_repository_preserve_complete_server_branch(prefix: str) -> None:
    ref: str = f"refs/heads/task/{prefix}{TASK}"
    assert binding(ref).ready_git.branch_ref == ref
    assert TypeAdapter(TaskBranchRef).validate_python(ref) == ref
    assert require_branch(ref) == ref


def test_task_cannot_claim_another_task_with_same_title() -> None:
    with pytest.raises(ValueError, match="belong"):
        binding(f"refs/heads/task/catalog-{UUID(int=5)}")


@pytest.mark.parametrize(
    "ref",
    [
        f"refs/heads/task/x/../-{TASK}",
        f"refs/heads/task/-x-{TASK}",
        f"refs/heads/task/x@{{-{TASK}",
        f"refs/heads/task/x-{TASK}\n",
        f"refs/heads/task/{'x' * 49}-{TASK}",
        f"refs/heads/task/x-{TASK.hex}",
        f"refs/heads/main-{TASK}",
    ],
)
def test_forbid_unsupported_branch_names_at_every_boundary(ref: str) -> None:
    with pytest.raises(ValidationError, match="string_pattern_mismatch"):
        TypeAdapter(TaskBranchRef).validate_python(ref)
    with pytest.raises(ValueError, match="belong"):
        binding(ref)
    with pytest.raises(ArchitectureFailure) as rejected:
        require_branch(ref)
    assert rejected.value.code == "invalid_git_ref"

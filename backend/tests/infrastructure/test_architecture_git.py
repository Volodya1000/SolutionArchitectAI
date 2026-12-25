import asyncio
import json
import subprocess  # nosec B404 - Real Git repository assertions.
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue, TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
    PublicationEvidence,
    Revision,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Provenance,
    TaskArchitectureScope,
)
from solution_architect_ai.domain.task_branches import task_branch_ref
from solution_architect_ai.infrastructure.git.repository import LocalArchitectureRepository
from solution_architect_ai.persistence.architecture.canonical import canonical_model
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


class ChangedFormattingCodec(JsonArchitectureCodec):
    def encode(self, model: ArchitectureModel) -> str:
        payload: dict[str, JsonValue] = TypeAdapter(dict[str, JsonValue]).validate_json(
            super().encode(model)
        )
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=4) + "\n"


def git(root: Path, scope: RepositoryScope, *arguments: str, payload: bytes | None = None) -> str:
    result: subprocess.CompletedProcess[bytes] = subprocess.run(  # nosec B603 B607
        ["git", f"--git-dir={root / (str(scope.repository_id) + '.git')}", *arguments],
        input=payload,
        capture_output=True,
        check=True,
    )
    return result.stdout.decode().strip()


def metadata(head: str, operation_id: UUID | None = None) -> CommitMetadata:
    return CommitMetadata(
        operation_id or uuid4(),
        UUID(int=3),
        1,
        head,
        "a" * 64,
        UUID(int=4),
        "Architect",
        "Record architecture",
        1795942800,
        "+0300",
    )


async def test_planning_is_pure_exact_recipe_replays_and_cas_retains_history(
    tmp_path: Path,
) -> None:
    scope: RepositoryScope = RepositoryScope(UUID(int=1), UUID(int=2))
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Architecture")
    head: str = await adapter.provision(scope, model)
    task_ref: str = "refs/heads/task/" + str(UUID(int=3))
    neighbor_ref: str = "refs/heads/task/" + str(UUID(int=5))
    await adapter.create_task_branch(scope, task_ref, head, uuid4())
    await adapter.create_task_branch(scope, neighbor_ref, head, uuid4())
    changed: ArchitectureModel = replace(
        model,
        objects=(
            ArchitectureObject(
                UUID(int=6), "Sales", ObjectKind.DATA, Provenance("manual", "Architect")
            ),
        ),
    )
    before: str = git(tmp_path, scope, "count-objects", "-v")
    command: CommitMetadata = metadata(head)
    frozen: FrozenCommit = adapter.plan_commit(scope, changed, command)
    assert adapter.plan_commit(scope, changed, command) == frozen
    assert git(tmp_path, scope, "count-objects", "-v") == before
    assert await adapter.read_head(scope, task_ref) == head
    assert await adapter.commit_changes(scope, frozen) == frozen.planned_sha
    assert await adapter.commit_changes(scope, frozen) == frozen.planned_sha
    assert await adapter.read_head(scope, task_ref) == head
    assert (
        git(tmp_path, scope, "rev-parse", f"refs/operations/{command.operation_id}")
        == frozen.planned_sha
    )
    assert (await adapter.publish_ref(scope, task_ref, head, frozen.planned_sha)).published
    assert (
        git(tmp_path, scope, "rev-parse", f"refs/revisions/{frozen.planned_sha}")
        == frozen.planned_sha
    )
    assert await adapter.read_head(scope, "refs/heads/main") == head
    assert await adapter.read_head(scope, neighbor_ref) == head
    assert not (await adapter.publish_ref(scope, task_ref, head, head)).published
    restored: Revision = await adapter.read_revision(scope, frozen.planned_sha)
    assert restored.parent_shas == (head,)
    assert restored.model == changed
    assert restored.model_digest == frozen.model_digest
    assert (await adapter.diff(scope, head, frozen.planned_sha)).entities[0].id == UUID(int=6)
    evidence: PublicationEvidence = await adapter.inspect_operation(scope, task_ref, frozen)
    assert evidence.published
    assert not evidence.reconciliation_required
    git(tmp_path, scope, "update-ref", "-d", task_ref)
    assert (await adapter.read_revision(scope, frozen.planned_sha)).model == changed
    git(tmp_path, scope, "fsck", "--full")


async def test_branch_creation_checks_main_and_existing_intent_atomically(tmp_path: Path) -> None:
    scope: RepositoryScope = RepositoryScope(UUID(int=1), uuid4())
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    head: str = await adapter.provision(scope, ArchitectureModel(scope.workspace_id, "Empty"))
    branch: str = "refs/heads/task/" + str(UUID(int=3))
    with pytest.raises(ArchitectureFailure, match="main"):
        await adapter.create_task_branch(scope, branch, "a" * 40, uuid4())
    assert git(tmp_path, scope, "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    operation: UUID = uuid4()
    await adapter.create_task_branch(scope, branch, head, operation)
    assert await adapter.create_task_branch(scope, branch, head, operation) == head
    with pytest.raises(ArchitectureFailure, match="intent"):
        await adapter.create_task_branch(scope, branch, head, uuid4())


async def test_named_task_branch_supports_a_long_windows_ref_lock_path(tmp_path: Path) -> None:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    root: Path = tmp_path / ("r" * max(1, 126 - len(str(tmp_path))))
    repository: LocalArchitectureRepository = LocalArchitectureRepository(
        root, JsonArchitectureCodec()
    )
    branch: str = task_branch_ref(UUID(int=3), "Подробное описание архитектуры музейного каталога")
    assert len(str(root / f"{scope.repository_id}.git" / f"{branch}.lock")) > 260
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Museum")
    head: str = await repository.provision(scope, model)

    assert await repository.create_task_branch(scope, branch, head, uuid4()) == head
    assert await repository.read_head(scope, branch) == head
    frozen: FrozenCommit = repository.plan_commit(
        scope, replace(model, name="Museum catalog"), metadata(head)
    )
    updated: str = await repository.commit_changes(scope, frozen)
    assert (await repository.publish_ref(scope, branch, head, updated)).published
    assert await repository.read_head(scope, branch) == updated
    assert await repository.read_head(scope, "refs/heads/main") == head


async def test_branch_creation_retry_after_advance_returns_original_base_without_reset(
    tmp_path: Path,
) -> None:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Seed")
    head: str = await adapter.provision(scope, model)
    branch: str = "refs/heads/task/" + str(UUID(int=3))
    operation_id: UUID = uuid4()
    await adapter.create_task_branch(scope, branch, head, operation_id)
    frozen: FrozenCommit = adapter.plan_commit(
        scope, replace(model, name="Published"), metadata(head)
    )
    await adapter.commit_changes(scope, frozen)
    await adapter.publish_ref(scope, branch, head, frozen.planned_sha)
    assert await adapter.create_task_branch(scope, branch, head, operation_id) == head
    assert await adapter.read_head(scope, branch) == frozen.planned_sha


@pytest.mark.parametrize("sha", ["main", "HEAD~1", "a" * 7, "../objects", "a" * 40 + "^{tree}"])
async def test_revision_read_rejects_revspecs(tmp_path: Path, sha: str) -> None:
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    with pytest.raises(ArchitectureFailure):
        await adapter.read_revision(RepositoryScope(uuid4(), uuid4()), sha)


async def test_frozen_recipe_recreates_pruned_unreachable_commit(tmp_path: Path) -> None:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Before")
    head: str = await adapter.provision(scope, model)
    frozen: FrozenCommit = adapter.plan_commit(scope, replace(model, name="After"), metadata(head))
    await adapter.commit_changes(scope, frozen)
    git(tmp_path, scope, "update-ref", "-d", f"refs/operations/{frozen.operation_id}")
    object_path: Path = (
        tmp_path
        / f"{scope.repository_id}.git"
        / "objects"
        / frozen.planned_sha[:2]
        / frozen.planned_sha[2:]
    )
    await asyncio.to_thread(object_path.chmod, 0o600)
    await asyncio.to_thread(object_path.unlink)
    assert await adapter.commit_changes(scope, frozen) == frozen.planned_sha
    assert (await adapter.read_revision(scope, frozen.planned_sha)).model.name == "After"
    with pytest.raises(ArchitectureFailure, match=r"recipe|Frozen"):
        await adapter.commit_changes(
            scope, replace(frozen, commit_bytes=frozen.commit_bytes + "tampered")
        )
    git(tmp_path, scope, "fsck", "--full")


async def test_frozen_write_and_digest_do_not_use_the_current_model_serializer(
    tmp_path: Path,
) -> None:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    original: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Frozen before code update")
    head: str = await original.provision(scope, model)
    frozen: FrozenCommit = original.plan_commit(scope, model, metadata(head))
    restarted: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, ChangedFormattingCodec()
    )
    assert await restarted.commit_changes(scope, frozen) == frozen.planned_sha
    revision: Revision = await restarted.read_revision(scope, frozen.planned_sha)
    assert revision.commit_bytes == frozen.commit_bytes
    assert revision.model_digest == frozen.model_digest


@pytest.mark.parametrize("changed", ["operation", "payload"])
async def test_frozen_commit_cannot_be_rebound_to_another_intent(
    tmp_path: Path, changed: str
) -> None:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Frozen intent")
    head: str = await adapter.provision(scope, model)
    frozen: FrozenCommit = adapter.plan_commit(scope, model, metadata(head))
    substituted: FrozenCommit = (
        replace(frozen, operation_id=uuid4())
        if changed == "operation"
        else replace(frozen, payload_digest="b" * 64)
    )
    with pytest.raises(ArchitectureFailure, match=r"intent|metadata"):
        await adapter.commit_changes(scope, substituted)


@pytest.mark.parametrize(
    ("mode", "name"),
    [
        ("120000", "model.json"),
        ("160000", "submodule"),
        ("100644", "../escape"),
        ("100644", "unlisted.json"),
    ],
)
async def test_revision_rejects_nonregular_and_unlisted_paths(
    tmp_path: Path, mode: str, name: str
) -> None:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    head: str = await adapter.provision(scope, ArchitectureModel(scope.workspace_id, "Empty"))
    blob: str = git(tmp_path, scope, "hash-object", "-w", "--stdin", payload=b"{}")
    tree: str = git(
        tmp_path,
        scope,
        "hash-object",
        "-w",
        "-t",
        "tree",
        "--literally",
        "--stdin",
        payload=f"{mode} {name}\0".encode() + bytes.fromhex(head if mode == "160000" else blob),
    )
    commit: str = git(
        tmp_path,
        scope,
        "hash-object",
        "-w",
        "-t",
        "commit",
        "--stdin",
        payload=f"tree {tree}\nparent {head}\nauthor Architect <architect@local> 1 +0000\ncommitter Server <server@local> 1 +0000\n\nMalformed tree\n".encode(),
    )
    with pytest.raises(ArchitectureFailure):
        await adapter.read_revision(scope, commit)


async def test_inspection_distinguishes_descendant_rewrite_and_corrupt_staging(
    tmp_path: Path,
) -> None:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Empty")
    head: str = await adapter.provision(scope, model)
    branch: str = "refs/heads/task/" + str(UUID(int=3))
    await adapter.create_task_branch(scope, branch, head, uuid4())
    first: FrozenCommit = adapter.plan_commit(scope, replace(model, name="First"), metadata(head))
    await adapter.commit_changes(scope, first)
    await adapter.publish_ref(scope, branch, head, first.planned_sha)
    second: FrozenCommit = adapter.plan_commit(
        scope, replace(model, name="Second"), metadata(first.planned_sha)
    )
    await adapter.commit_changes(scope, second)
    await adapter.publish_ref(scope, branch, first.planned_sha, second.planned_sha)
    descendant: PublicationEvidence = await adapter.inspect_operation(scope, branch, first)
    assert descendant.published
    assert not descendant.reconciliation_required
    assert descendant.head_sha == second.planned_sha
    git(tmp_path, scope, "update-ref", branch, head)
    rewritten: PublicationEvidence = await adapter.inspect_operation(scope, branch, first)
    assert rewritten.published
    assert rewritten.reconciliation_required
    git(tmp_path, scope, "update-ref", f"refs/operations/{first.operation_id}", head)
    assert (await adapter.inspect_operation(scope, branch, first)).reconciliation_required


async def test_full_sha_does_not_authorize_another_workspace(tmp_path: Path) -> None:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    head: str = await adapter.provision(scope, ArchitectureModel(scope.workspace_id, "Private"))
    with pytest.raises(ArchitectureFailure, match="Workspace"):
        await adapter.read_revision(RepositoryScope(uuid4(), scope.repository_id), head)


async def test_full_runtime_layout_preserves_every_record_and_analysis(tmp_path: Path) -> None:
    fixture: dict[str, object] = json.loads(
        (Path.cwd() / "backend/tests/fixtures/pr4b/reference-mapping.json").read_text(
            encoding="utf-8"
        )
    )
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    decoded: DecodedModel = codec.decode(json.dumps(fixture["runtime_document"]))
    assert decoded.model is not None
    model: ArchitectureModel = canonical_model(
        replace(
            decoded.model,
            scope=TaskArchitectureScope(
                UUID(int=3), "Task", context=(Attribute("basis", "Selected context"),)
            ),
            analysis=AnalysisSnapshot(
                UUID(int=1000),
                0,
                0,
                "a" * 64,
                tuple(
                    EntityRevision(item.id, item.revision) for item in decoded.model.requirements
                ),
            ),
        )
    )
    scope: RepositoryScope = RepositoryScope(model.workspace_id, uuid4())
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(tmp_path, codec)
    head: str = await adapter.provision(scope, ArchitectureModel(scope.workspace_id, "Empty"))
    frozen: FrozenCommit = adapter.plan_commit(scope, model, metadata(head))
    assert len(frozen.files) == 106
    await adapter.commit_changes(scope, frozen)
    restored: Revision = await adapter.read_revision(scope, frozen.planned_sha)
    assert restored.model == model
    assert (
        len(restored.model.objects),
        len(restored.model.relationships),
        len(restored.model.requirements),
        len(restored.model.rules),
        len(restored.model.decisions),
        len(restored.model.checks),
        len(restored.model.sources),
        len(restored.model.views),
    ) == (31, 26, 10, 11, 6, 10, 5, 2)
    assert restored.model.analysis is not None
    assert len(restored.model.analysis.requirement_refs) == 10


@pytest.mark.parametrize("damage", ["retention_race", "indirect_staging"])
async def test_cleanup_preserves_staging_when_publication_proof_changes(
    damage: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scope: RepositoryScope = RepositoryScope(UUID(int=1), UUID(int=2))
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Cleanup proof")
    head: str = await adapter.provision(scope, model)
    task_ref: str = "refs/heads/task/" + str(UUID(int=3))
    await adapter.create_task_branch(scope, task_ref, head, uuid4())
    frozen: FrozenCommit = adapter.plan_commit(
        scope, replace(model, name="Published"), metadata(head)
    )
    await adapter.commit_changes(scope, frozen)
    assert (await adapter.publish_ref(scope, task_ref, head, frozen.planned_sha)).published
    staging: str = f"refs/operations/{frozen.operation_id}"
    retention: str = f"refs/revisions/{frozen.planned_sha}"
    evidence: PublicationEvidence = await adapter.inspect_operation(scope, task_ref, frozen)
    if damage == "indirect_staging":
        git(tmp_path, scope, "symbolic-ref", staging, retention)
    else:
        # Mutate the real ref immediately before the adapter's delete command.
        execute: Callable[
            [UUID, tuple[str, ...], bytes | None, bool], subprocess.CompletedProcess[bytes]
        ] = adapter.commands.execute

        def remove_retention_before_cleanup(
            repository_id: UUID,
            arguments: tuple[str, ...],
            payload: bytes | None,
            check: bool,
        ) -> subprocess.CompletedProcess[bytes]:
            if arguments[0] == "update-ref":
                git(tmp_path, scope, "update-ref", "-d", retention, frozen.planned_sha)
            return execute(repository_id, arguments, payload, check)

        monkeypatch.setattr(adapter.commands, "execute", remove_retention_before_cleanup)
    with pytest.raises(ArchitectureFailure):
        await adapter.cleanup_staging(scope, frozen, task_ref, evidence)
    assert await adapter.commands.ref(scope.repository_id, staging) == frozen.planned_sha
    assert await adapter.read_head(scope, task_ref) == frozen.planned_sha
    if damage == "indirect_staging":
        assert await adapter.commands.ref(scope.repository_id, retention) == frozen.planned_sha


@pytest.mark.parametrize("damage", ["missing_staged_commit", "missing_intermediate_history"])
async def test_inconclusive_git_inspection_requires_reconciliation(
    damage: str,
    tmp_path: Path,
) -> None:
    scope: RepositoryScope = RepositoryScope(UUID(int=1), UUID(int=2))
    adapter: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Uncertain history")
    head: str = await adapter.provision(scope, model)
    task_ref: str = "refs/heads/task/" + str(UUID(int=3))
    await adapter.create_task_branch(scope, task_ref, head, uuid4())
    frozen: FrozenCommit = adapter.plan_commit(
        scope, replace(model, name="Prepared"), metadata(head)
    )
    await adapter.commit_changes(scope, frozen)
    missing: str = frozen.planned_sha
    parent: str = head
    if damage == "missing_intermediate_history":
        bridge: FrozenCommit = adapter.plan_commit(
            scope, replace(model, name="Bridge"), metadata(frozen.planned_sha)
        )
        await adapter.write_objects(scope, bridge)
        missing, parent = bridge.planned_sha, bridge.planned_sha
    external: FrozenCommit = adapter.plan_commit(
        scope, replace(model, name="External head"), metadata(parent)
    )
    await adapter.write_objects(scope, external)
    git(tmp_path, scope, "update-ref", task_ref, external.planned_sha, head)
    (
        adapter.commands.repository_path(scope.repository_id)
        / "objects"
        / missing[:2]
        / missing[2:]
    ).unlink()
    evidence: PublicationEvidence = await adapter.inspect_operation(scope, task_ref, frozen)
    assert evidence.reconciliation_required
    assert evidence.staging_sha == frozen.planned_sha
    assert not evidence.published

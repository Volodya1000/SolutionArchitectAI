import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from subprocess import CompletedProcess  # nosec B404 - Result typing for local Git plumbing.
from tempfile import TemporaryDirectory
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
    FrozenObject,
    ModelFile,
    PublicationEvidence,
    PublishRefResult,
    Revision,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.git.commit_recipe import plan_commit, verify_recipe
from solution_architect_ai.infrastructure.git.git_commands import (
    GitCommands,
    require_branch,
    require_sha,
)
from solution_architect_ai.infrastructure.git.git_objects import GitObject, plan_tree
from solution_architect_ai.infrastructure.git.model_files import (
    allowed_path,
    canonical_json,
    diff_files,
    model_files,
    restore_model,
    unpack_document,
)
from solution_architect_ai.infrastructure.git.ref_guard import hold_git_ref
from solution_architect_ai.infrastructure.git.repository_lock import LocalRepositoryLock


class LocalArchitectureRepository:
    def plan_commit(
        self, scope: RepositoryScope, model: ArchitectureModel, metadata: CommitMetadata
    ) -> FrozenCommit:
        return plan_commit(scope, model, metadata, self.codec)

    def __init__(self, root: Path, codec: ArchitectureCodec) -> None:
        self.commands: GitCommands = GitCommands(root)
        self.codec: ArchitectureCodec = codec
        self.lock: LocalRepositoryLock = LocalRepositoryLock(root)

    async def provision(self, scope: RepositoryScope, model: ArchitectureModel) -> str:
        # Callers hold RepositoryLock across the SQL evidence check and this write.
        path: Path = self.commands.repository_path(scope.repository_id)
        if await asyncio.to_thread(path.exists):
            head: str = await self.read_head(scope, "refs/heads/main")
            await self.read_revision(scope, head)
            return head
        if model.workspace_id != scope.workspace_id:
            raise ArchitectureFailure(
                "workspace_mismatch", "Seed Workspace does not match repository"
            )
        # A crash leaves only an unreferenced staging directory, never a partial live repository.
        await asyncio.to_thread(self.commands.root.mkdir, parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".provision-", dir=self.commands.root) as temporary:
            staged: LocalArchitectureRepository = LocalArchitectureRepository(
                Path(temporary), self.codec
            )
            head = await staged.write_seed(scope, model)
            await staged.read_revision(scope, head)
            await asyncio.to_thread(
                staged.commands.repository_path(scope.repository_id).rename, path
            )
        return head

    async def write_seed(self, scope: RepositoryScope, model: ArchitectureModel) -> str:
        path: Path = self.commands.repository_path(scope.repository_id)
        await self.commands.run(
            scope.repository_id, ("init", "--bare", "--object-format=sha1", str(path))
        )
        seed: FrozenCommit = self.plan_commit(
            scope,
            model,
            CommitMetadata(
                UUID(int=0),
                UUID(int=0),
                0,
                "",
                "0" * 64,
                UUID(int=0),
                "Server",
                "Initialize Workspace",
                0,
                "+0000",
            ),
        )
        await self.write_objects(scope, seed)
        await self.commands.run(
            scope.repository_id, ("update-ref", "refs/heads/main", seed.planned_sha, "0" * 40)
        )
        return seed.planned_sha

    async def ensure_repository(self, scope: RepositoryScope) -> None:
        if not await asyncio.to_thread(self.commands.repository_path(scope.repository_id).is_dir):
            raise ArchitectureFailure("reconciliation_required", "Repository volume is missing")
        info: bytes = (
            await self.commands.run(
                scope.repository_id, ("rev-parse", "--is-bare-repository", "--show-object-format")
            )
        ).stdout
        if info.decode().splitlines() != ["true", "sha1"]:
            raise ArchitectureFailure("git_repository_invalid", "Expected a bare SHA-1 repository")

    async def read_head(self, scope: RepositoryScope, branch_ref: str) -> str:
        await self.ensure_repository(scope)
        value: str | None = await self.commands.ref(
            scope.repository_id, require_branch(branch_ref) + "^{commit}"
        )
        if value is None:
            raise ArchitectureFailure("git_unavailable", "Task ref is unavailable")
        return value

    @asynccontextmanager
    async def hold_ref(
        self, scope: RepositoryScope, branch_ref: str, expected_sha: str
    ) -> AsyncIterator[None]:
        """Keep a verified ref unchanged until the caller's SQL transaction finishes."""
        require_branch(branch_ref)
        require_sha(expected_sha)
        await self.ensure_repository(scope)
        async with hold_git_ref(self.commands, scope.repository_id, branch_ref, expected_sha):
            yield

    async def write_objects(self, scope: RepositoryScope, frozen: FrozenCommit) -> None:
        verify_recipe(scope, frozen)
        item: FrozenObject
        for item in frozen.objects:
            result: CompletedProcess[bytes] = await self.commands.run(
                scope.repository_id,
                ("hash-object", "-t", item.kind, "-w", "--stdin"),
                payload=bytes.fromhex(item.data_hex),
            )
            if result.stdout.decode().strip() != item.oid:
                raise ArchitectureFailure(
                    "git_integrity_error", "Git did not write the planned object"
                )

    async def commit_changes(self, scope: RepositoryScope, frozen: FrozenCommit) -> str:
        await self.write_objects(scope, frozen)
        return await self.stage_commit(scope, frozen)

    async def stage_commit(self, scope: RepositoryScope, frozen: FrozenCommit) -> str:
        verify_recipe(scope, frozen)
        staging_ref: str = f"refs/operations/{frozen.operation_id}"
        current: str | None = await self.commands.ref(scope.repository_id, staging_ref)
        if current is not None and current != frozen.planned_sha:
            raise ArchitectureFailure(
                "reconciliation_required", "Staging ref contradicts frozen recipe"
            )
        if current is None:
            await self.commands.run(
                scope.repository_id, ("update-ref", staging_ref, frozen.planned_sha, "0" * 40)
            )
        return frozen.planned_sha

    async def create_task_branch(
        self, scope: RepositoryScope, branch_ref: str, base_main_sha: str, operation_id: UUID
    ) -> str:
        require_branch(branch_ref)
        require_sha(base_main_sha)
        if branch_ref == "refs/heads/main":
            raise ArchitectureFailure("invalid_git_ref", "Task creation cannot change main")
        marker: GitObject = GitObject.from_bytes(
            "blob",
            f"task-intent-v1\n{scope.workspace_id}\n{scope.repository_id}\n{branch_ref}\n{base_main_sha}\n{operation_id}\n".encode(),
        )
        staging: str = f"refs/operations/{operation_id}"
        current: str | None = await self.commands.ref(scope.repository_id, branch_ref)
        proof: str | None = await self.commands.ref(scope.repository_id, staging)
        if current is not None or proof is not None:
            if current is not None and proof == marker.oid:
                return base_main_sha
            raise ArchitectureFailure(
                "task_branch_conflict", "Existing branch has a different creation intent"
            )
        await self.commands.run(
            scope.repository_id, ("hash-object", "-t", "blob", "-w", "--stdin"), payload=marker.data
        )
        result: CompletedProcess[bytes] = await self.commands.run(
            scope.repository_id,
            ("update-ref", "--stdin"),
            payload=f"start\nverify refs/heads/main {base_main_sha}\ncreate {branch_ref} {base_main_sha}\ncreate {staging} {marker.oid}\nprepare\ncommit\n".encode(),
            check=False,
        )
        if result.returncode:
            raise ArchitectureFailure(
                "main_head_conflict", "Atomic main verification or task creation failed"
            )
        return base_main_sha

    async def publish_ref(
        self, scope: RepositoryScope, branch_ref: str, expected_head: str, result_sha: str
    ) -> PublishRefResult:
        require_branch(branch_ref)
        require_sha(expected_head)
        require_sha(result_sha)
        if branch_ref == "refs/heads/main":
            raise ArchitectureFailure("invalid_git_ref", "Publication cannot change main")
        retention: str = f"refs/revisions/{result_sha}"
        retained: str | None = await self.commands.ref(scope.repository_id, retention)
        if retained is not None and retained != result_sha:
            raise ArchitectureFailure("reconciliation_required", "Retention ref is inconsistent")
        if retained == result_sha:
            return PublishRefResult(True, await self.read_head(scope, branch_ref))
        retention_command: str = (
            f"verify {retention} {result_sha}" if retained else f"create {retention} {result_sha}"
        )
        result: CompletedProcess[bytes] = await self.commands.run(
            scope.repository_id,
            ("update-ref", "--stdin"),
            payload=f"start\nupdate {branch_ref} {result_sha} {expected_head}\n{retention_command}\nprepare\ncommit\n".encode(),
            check=False,
        )
        return PublishRefResult(result.returncode == 0, await self.read_head(scope, branch_ref))

    async def read_revision(self, scope: RepositoryScope, sha: str) -> Revision:
        require_sha(sha)
        await self.ensure_repository(scope)
        commit: str = (
            await self.commands.run(scope.repository_id, ("cat-file", "commit", sha))
        ).stdout.decode()
        if GitObject.from_bytes("commit", commit.encode()).oid != sha:
            raise ArchitectureFailure("git_integrity_error", "Revision object hash is inconsistent")
        headers: list[str] = commit.split("\n\n", 1)[0].splitlines()
        if not headers or not headers[0].startswith("tree "):
            raise ArchitectureFailure("git_integrity_error", "Revision is not a commit")
        tree_sha: str = require_sha(headers[0][5:])
        parent_shas: tuple[str, ...] = tuple(
            require_sha(line[7:]) for line in headers if line.startswith("parent ")
        )
        files: tuple[ModelFile, ...] = await self.read_files(scope, sha)
        try:
            model: ArchitectureModel = restore_model(self.codec, files)
        except (ValueError, KeyError) as error:
            raise ArchitectureFailure(
                "git_model_invalid", "Revision does not contain an allowed complete model"
            ) from error
        if model.workspace_id != scope.workspace_id:
            raise ArchitectureFailure("workspace_mismatch", "Revision belongs to another Workspace")
        if plan_tree(files)[0] != tree_sha:
            raise ArchitectureFailure(
                "git_integrity_error", "Commit tree differs from canonical files"
            )
        return Revision(
            sha,
            tree_sha,
            parent_shas,
            model,
            sha256(canonical_json(unpack_document(files)).encode()).hexdigest(),
            commit,
        )

    async def read_files(self, scope: RepositoryScope, sha: str) -> tuple[ModelFile, ...]:
        listing: bytes = (
            await self.commands.run(scope.repository_id, ("ls-tree", "-rz", "--full-tree", sha))
        ).stdout
        files: list[ModelFile] = []
        entry: bytes
        for entry in listing.split(b"\0"):
            if entry:
                path: str
                oid: str
                path, oid = tree_entry(entry)
                files.append(await self.read_blob(scope, path, oid))
        return tuple(sorted(files, key=lambda file: file.path))

    async def read_blob(self, scope: RepositoryScope, path: str, oid: str) -> ModelFile:
        content: bytes = (
            await self.commands.run(scope.repository_id, ("cat-file", "blob", oid))
        ).stdout
        if GitObject.from_bytes("blob", content).oid != oid:
            raise ArchitectureFailure("git_integrity_error", "Blob object hash is inconsistent")
        try:
            return ModelFile(path, content.decode())
        except UnicodeDecodeError:
            raise ArchitectureFailure(
                "git_model_invalid", "Model files must contain UTF-8 JSON"
            ) from None

    async def diff(self, scope: RepositoryScope, from_sha: str, to_sha: str) -> ModelDiff:
        old: Revision = await self.read_revision(scope, from_sha)
        new: Revision = await self.read_revision(scope, to_sha)
        return diff_files(
            from_sha,
            to_sha,
            await self.read_files(scope, old.sha),
            await self.read_files(scope, new.sha),
        )

    async def diff_model(
        self, scope: RepositoryScope, from_sha: str, model: ArchitectureModel
    ) -> ModelDiff:
        await self.read_revision(scope, from_sha)
        if model.workspace_id != scope.workspace_id:
            raise ArchitectureFailure("workspace_mismatch", "Draft belongs to another Workspace")
        return diff_files(
            from_sha,
            "draft",
            await self.read_files(scope, from_sha),
            model_files(self.codec, model),
        )

    async def inspect_operation(
        self, scope: RepositoryScope, branch_ref: str, frozen: FrozenCommit
    ) -> PublicationEvidence:
        verify_recipe(scope, frozen)
        head: str = await self.read_head(scope, branch_ref)
        staging: str | None = await self.commands.ref(
            scope.repository_id, f"refs/operations/{frozen.operation_id}"
        )
        retention: str | None = await self.commands.ref(
            scope.repository_id, f"refs/revisions/{frozen.planned_sha}"
        )
        present: bool
        valid: bool
        present, valid = await self.inspect_commit(scope, frozen)
        if not valid:
            return PublicationEvidence(
                True, head, staging, retention, False, True, "Commit differs from frozen recipe"
            )
        if staging not in (None, frozen.planned_sha) or retention not in (None, frozen.planned_sha):
            return PublicationEvidence(
                present, head, staging, retention, False, True, "Operation ref mismatch"
            )
        ancestry_code: int = 1
        if present:
            ancestry_code = await self._get_ancestry_code(scope, frozen.planned_sha, head)
        if ancestry_code not in (0, 1):
            return PublicationEvidence(
                present,
                head,
                staging,
                retention,
                False,
                True,
                "Publication objects or ancestry are unavailable",
            )
        descendant: bool = ancestry_code == 0
        published: bool = present and retention == frozen.planned_sha
        reconciliation: bool = (
            (published and not descendant)
            or (descendant and not published)
            or (retention is not None and not present)
            or (staging is not None and not present)
        )
        return PublicationEvidence(
            present,
            head,
            staging,
            retention,
            published,
            reconciliation,
            "Git publication evidence is inconsistent" if reconciliation else None,
        )

    async def _get_ancestry_code(self, scope: RepositoryScope, base_sha: str, head_sha: str) -> int:
        ancestry: CompletedProcess[bytes] = await self.commands.run(
            scope.repository_id,
            ("merge-base", "--is-ancestor", base_sha, head_sha),
            check=False,
        )
        # Git 2.43 also returns 1 for broken ancestry, with an error on stderr.
        return ancestry.returncode if not ancestry.stderr else -1

    async def inspect_commit(
        self, scope: RepositoryScope, frozen: FrozenCommit
    ) -> tuple[bool, bool]:
        result: CompletedProcess[bytes] = await self.commands.run(
            scope.repository_id, ("cat-file", "-e", frozen.planned_sha), check=False
        )
        if result.returncode:
            return False, True
        revision: Revision = await self.read_revision(scope, frozen.planned_sha)
        return True, (revision.commit_bytes, revision.tree_sha, revision.model_digest) == (
            frozen.commit_bytes,
            frozen.tree_sha,
            frozen.model_digest,
        )

    async def cleanup_staging(
        self,
        scope: RepositoryScope,
        frozen: FrozenCommit,
        branch_ref: str,
        evidence: PublicationEvidence,
    ) -> None:
        verify_recipe(scope, frozen)
        require_branch(branch_ref)
        require_sha(evidence.head_sha)
        staging: str = f"refs/operations/{frozen.operation_id}"
        if evidence.staging_sha is None:
            return
        symbolic: CompletedProcess[bytes] = await self.commands.run(
            scope.repository_id, ("symbolic-ref", "--quiet", staging), check=False
        )
        if (
            symbolic.returncode != 1
            or evidence.reconciliation_required
            or evidence.staging_sha != frozen.planned_sha
            or evidence.retention_sha not in (None, frozen.planned_sha)
        ):
            raise ArchitectureFailure(
                "reconciliation_required", "Staging cleanup evidence is inconsistent"
            )
        retention: str = f"refs/revisions/{frozen.planned_sha}"
        await self.commands.run(
            scope.repository_id,
            ("update-ref", "--no-deref", "--stdin"),
            payload=(
                f"start\nverify {branch_ref} {evidence.head_sha}\n"
                f"verify {retention} {evidence.retention_sha or '0' * 40}\n"
                f"delete {staging} {frozen.planned_sha}\nprepare\ncommit\n"
            ).encode(),
        )


def tree_entry(entry: bytes) -> tuple[str, str]:
    try:
        header: str
        path: str
        header, path = entry.decode().split("\t", 1)
    except ValueError:
        raise ArchitectureFailure("git_model_invalid", "Malformed tree entry") from None
    prefix: str = "100644 blob "
    if not header.startswith(prefix) or not allowed_path(path):
        raise ArchitectureFailure(
            "git_model_invalid", "Only regular allowlisted model files are allowed"
        )
    return path, require_sha(header[len(prefix) :])

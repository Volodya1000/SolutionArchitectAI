import re
from hashlib import sha256

from pydantic import JsonValue

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
    FrozenObject,
    ModelFile,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.infrastructure.git.git_commands import (
    require_sha,
)
from solution_architect_ai.infrastructure.git.git_objects import GitObject, plan_tree
from solution_architect_ai.infrastructure.git.model_files import (
    JSON_OBJECT,
    model_files,
    unpack_document,
)


def plan_commit(
    scope: RepositoryScope,
    model: ArchitectureModel,
    metadata: CommitMetadata,
    codec: ArchitectureCodec,
) -> FrozenCommit:
    if model.workspace_id != scope.workspace_id:
        raise ArchitectureFailure("workspace_mismatch", "Model does not belong to this repository")
    if not validate_model(model).valid:
        raise ArchitectureFailure(
            "architecture_model_invalid", "Cannot plan a structurally invalid model"
        )
    if metadata.expected_head:
        require_sha(metadata.expected_head)
    if (
        any(character in metadata.actor_name for character in "\n\r\0<>")
        or not metadata.actor_name.strip()
    ):
        raise ArchitectureFailure("git_identity_invalid", "Invalid server actor identity")
    if (
        re.fullmatch(r"[+-][0-2][0-9][0-5][0-9]", metadata.timezone) is None
        or metadata.timestamp < 0
    ):
        raise ArchitectureFailure("git_identity_invalid", "Invalid frozen commit time")
    files: tuple[ModelFile, ...] = model_files(codec, model)
    tree_sha: str
    objects: tuple[FrozenObject, ...]
    tree_sha, objects = plan_tree(files)
    model_bytes: str = codec.encode(model)
    model_digest: str = sha256(model_bytes.encode()).hexdigest()
    commit_bytes: str = commit_text(scope, metadata, tree_sha, model_digest)
    commit: GitObject = GitObject.from_bytes("commit", commit_bytes.encode())
    return FrozenCommit(
        metadata.operation_id,
        metadata.expected_head,
        files,
        tree_sha,
        commit_bytes,
        commit.oid,
        metadata.payload_digest,
        model_digest,
        (*objects, commit.freeze()),
        model_bytes,
    )


def commit_text(
    scope: RepositoryScope, metadata: CommitMetadata, tree_sha: str, model_digest: str
) -> str:
    parent: str = f"parent {metadata.expected_head}\n" if metadata.expected_head else ""
    time: str = f"{metadata.timestamp} {metadata.timezone}"
    return (
        f"tree {tree_sha}\n{parent}author {metadata.actor_name} <{metadata.actor_id}@local> {time}\n"
        f"committer SolutionArchitectAI <server@local> {time}\n\n{metadata.reason}\n\n"
        f"Operation-Id: {metadata.operation_id}\nWorkspace-Id: {scope.workspace_id}\n"
        f"Repository-Id: {scope.repository_id}\nTask-Id: {metadata.task_id}\n"
        f"Draft-Version: {metadata.draft_version}\nPayload-Digest: {metadata.payload_digest}\n"
        f"Model-Digest: {model_digest}\nSerializer-Version: {metadata.serializer_version}\n"
    )


def verify_recipe(scope: RepositoryScope, frozen: FrozenCommit) -> None:
    try:
        verify_recipe_contents(scope, frozen)
    except (ValueError, KeyError) as error:
        raise ArchitectureFailure(
            "git_recipe_invalid", "Frozen recipe contains invalid wire data"
        ) from error


def verify_recipe_contents(scope: RepositoryScope, frozen: FrozenCommit) -> None:
    validate_commit_metadata(scope, frozen)
    objects: dict[str, FrozenObject] = checked_objects(frozen)
    payload: dict[str, JsonValue] = unpack_document(frozen.files)
    if JSON_OBJECT.validate_json(frozen.model_bytes) != payload:
        raise ArchitectureFailure("git_recipe_invalid", "Frozen model bytes contradict its files")
    tree_sha: str
    tree_objects: tuple[FrozenObject, ...]
    tree_sha, tree_objects = plan_tree(frozen.files)
    commit: GitObject = GitObject.from_bytes("commit", frozen.commit_bytes.encode())
    if (
        payload.get("workspace_id") != str(scope.workspace_id)
        or tree_sha != frozen.tree_sha
        or sha256(frozen.model_bytes.encode()).hexdigest() != frozen.model_digest
    ):
        raise ArchitectureFailure(
            "git_recipe_invalid", "Frozen model digest or tree is inconsistent"
        )
    if (
        commit.oid != frozen.planned_sha
        or objects.get(commit.oid) != commit.freeze()
        or any(objects.get(item.oid) != item for item in tree_objects)
        or (
            not frozen.commit_bytes.startswith(f"tree {tree_sha}\nparent {frozen.expected_head}\n")
            and bool(frozen.expected_head)
        )
    ):
        raise ArchitectureFailure(
            "git_recipe_invalid", "Frozen recipe contradicts its model, parent or planned commit"
        )


def checked_objects(frozen: FrozenCommit) -> dict[str, FrozenObject]:
    objects: dict[str, FrozenObject] = {item.oid: item for item in frozen.objects}
    item: FrozenObject
    for item in frozen.objects:
        if (
            item.kind not in ("blob", "tree", "commit")
            or GitObject.from_bytes(item.kind, bytes.fromhex(item.data_hex)).oid != item.oid
        ):
            raise ArchitectureFailure(
                "git_recipe_invalid", "Frozen object hash does not match its bytes"
            )
    return objects


def validate_commit_metadata(scope: RepositoryScope, frozen: FrozenCommit) -> None:
    trailer_lines: list[str] = frozen.commit_bytes.rsplit("\n\n", 1)[-1].splitlines()
    trailers: dict[str, str] = dict(line.split(": ", 1) for line in trailer_lines)
    expected: dict[str, str] = {
        "Operation-Id": str(frozen.operation_id),
        "Workspace-Id": str(scope.workspace_id),
        "Repository-Id": str(scope.repository_id),
        "Payload-Digest": frozen.payload_digest,
        "Model-Digest": frozen.model_digest,
    }
    if len(trailers) != len(trailer_lines) or any(
        trailers.get(key) != value for key, value in expected.items()
    ):
        raise ArchitectureFailure(
            "git_recipe_invalid", "Frozen commit metadata contradicts its intent"
        )

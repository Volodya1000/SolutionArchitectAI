import subprocess  # nosec B404 - Independent Git object oracle.
from pathlib import Path

import pytest

from solution_architect_ai.infrastructure.git.git_objects import GitObject, encode_tree


@pytest.mark.parametrize("kind", ["blob", "tree", "commit"])
def test_object_hash_matches_real_git(kind: str, tmp_path: Path) -> None:
    subprocess.run(["git", "init", "--bare", str(tmp_path)], check=True, capture_output=True)  # nosec B603 B607
    payload: bytes = {
        "blob": b"immutable\n",
        "tree": b"",
        "commit": b"tree 4b825dc642cb6eb9a060e54bf8d69288fbee4904\nauthor Architect <architect@local> 1 +0000\ncommitter Server <server@local> 1 +0000\n\nReason\n",
    }[kind]
    oracle: subprocess.CompletedProcess[bytes] = subprocess.run(  # nosec B603 B607
        ["git", f"--git-dir={tmp_path}", "hash-object", "-t", kind, "--stdin"],
        input=payload,
        capture_output=True,
        check=True,
    )
    assert GitObject.from_bytes(kind, payload).oid == oracle.stdout.decode().strip()


def test_tree_sorting_uses_git_directory_order() -> None:
    blob: GitObject = GitObject.from_bytes("blob", b"content")
    tree: GitObject = GitObject.from_bytes("tree", b"")
    result: bytes = encode_tree(
        (
            ("100644", "b.txt", blob.oid),
            ("40000", "a", tree.oid),
            ("100644", "a0", blob.oid),
            ("100644", "b", blob.oid),
            ("100644", "a.txt", blob.oid),
        )
    )

    # Git sorts directory a as a/ between a.txt and a0. File b has no virtual slash.
    blob_id: bytes = bytes.fromhex(blob.oid)
    assert result == (
        b"100644 a.txt\x00"
        + blob_id
        + b"40000 a\x00"
        + bytes.fromhex(tree.oid)
        + b"100644 a0\x00"
        + blob_id
        + b"100644 b\x00"
        + blob_id
        + b"100644 b.txt\x00"
        + blob_id
    )

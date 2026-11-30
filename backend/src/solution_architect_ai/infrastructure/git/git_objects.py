from dataclasses import dataclass
from hashlib import sha1

from solution_architect_ai.application.models.outbound.git_models import FrozenObject, ModelFile


@dataclass(frozen=True)
class GitObject:
    kind: str
    data: bytes
    oid: str

    @classmethod
    def from_bytes(cls, kind: str, data: bytes) -> "GitObject":
        # Git's required SHA-1 object format is not a security/content authenticity hash.
        oid: str = sha1(f"{kind} {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
        return cls(kind, data, oid)

    def freeze(self) -> FrozenObject:
        return FrozenObject(self.kind, self.oid, self.data.hex())


def encode_tree(entries: tuple[tuple[str, str, str], ...]) -> bytes:
    ordered: list[tuple[str, str, str]] = sorted(
        entries, key=lambda entry: (entry[1] + ("/" if entry[0] == "40000" else "")).encode()
    )
    return b"".join(f"{mode} {name}\0".encode() + bytes.fromhex(oid) for mode, name, oid in ordered)


def plan_tree(files: tuple[ModelFile, ...]) -> tuple[str, tuple[FrozenObject, ...]]:
    objects: dict[str, FrozenObject] = {}
    entries: dict[str, list[tuple[str, str, str]]] = {}
    file: ModelFile
    for file in files:
        blob: GitObject = GitObject.from_bytes("blob", file.content.encode())
        objects[blob.oid] = blob.freeze()
        directory: str
        name: str
        directory, _, name = file.path.rpartition("/")
        entries.setdefault(directory, []).append(("100644", name, blob.oid))
        while directory:
            directory = directory.rpartition("/")[0]
            entries.setdefault(directory, [])
    for directory in sorted(entries, key=lambda path: (-path.count("/"), -len(path), path)):
        tree: GitObject = GitObject.from_bytes("tree", encode_tree(tuple(entries[directory])))
        objects[tree.oid] = tree.freeze()
        if not directory:
            return tree.oid, tuple(objects.values())
        parent: str
        parent, _, name = directory.rpartition("/")
        entries[parent].append(("40000", name, tree.oid))
    raise ValueError("A model must contain files")

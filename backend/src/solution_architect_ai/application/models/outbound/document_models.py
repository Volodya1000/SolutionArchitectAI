from dataclasses import dataclass


@dataclass(frozen=True)
class StagedFile:
    temporary_key: str
    size: int
    sha256: str

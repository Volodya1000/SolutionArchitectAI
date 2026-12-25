from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class BriefSelection:
    requirement_id: UUID
    fingerprint: str
    revision: int
    text: str | None

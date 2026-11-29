from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.documents import SourceLocator


@dataclass(frozen=True)
class SourceVerification:
    source_id: UUID
    version_id: UUID
    result: CheckOutcome
    input_digest: str
    details: str
    document_id: UUID
    fragment_id: UUID | None
    locator: SourceLocator | None
    reason: str | None = None
    method: str = "original_bytes_and_saved_parse"
    validator_id: str = "immutable_source_pin"
    validator_version: str = "1"

    @property
    def verified(self) -> bool:
        return self.result == CheckOutcome.PASSED

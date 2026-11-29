from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.architecture.source_identity import (
    SOURCE_PIN_VALIDATOR_ID,
    SOURCE_PIN_VALIDATOR_VERSION,
)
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
    validator_id: str = SOURCE_PIN_VALIDATOR_ID
    validator_version: str = SOURCE_PIN_VALIDATOR_VERSION

    @property
    def verified(self) -> bool:
        return self.result == CheckOutcome.PASSED

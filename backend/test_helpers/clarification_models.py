from uuid import uuid4

from pydantic import BaseModel, TypeAdapter

from solution_architect_ai.application.models.inbound.extraction_models import (
    LocatorView,
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    QuestionReviewSelection,
    QuestionReviewVerdict,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    ParsedDocument,
)
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


class ClarificationModel:
    def __init__(self, payload: str) -> None:
        self.payload: str = payload
        self.requests: list[StructuredRequest] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        self.requests.append(request)
        return StructuredResponse(self.payload, "stop")


def review_classification(schema: type[BaseModel]) -> dict[str, str | bool]:
    return (
        {"relevance": "business_decision", "blocking_justified": True}
        if issubclass(schema, (QuestionReviewVerdict, QuestionReviewSelection))
        else {}
    )


def review_payload(schema: type[BaseModel], payload: dict[str, object]) -> dict[str, object]:
    if issubclass(schema, QuestionReviewSelection):
        evidence: list[Evidence] = TypeAdapter(list[Evidence]).validate_python(
            payload.pop("evidence", [])
        )
        payload["evidence_fragment_ids"] = [item.fragment_id for item in evidence]
    return payload


def referenced_requirement(document: ParsedDocument, fragment: DocumentFragment) -> RequirementView:
    return RequirementView(
        id=uuid4(),
        category=RequirementCategory.FUNCTIONAL,
        original_text=fragment.text,
        normalized_text=fragment.text,
        sources=[
            SourceRef(
                file_id=document.file_id,
                version_id=document.version_id,
                sha256=document.sha256,
                fragment_id=str(fragment.fragment_id),
                quote=fragment.text,
                status=EvidenceStatus.VERIFIED,
                reason=None,
                locator=LocatorView(
                    kind=fragment.locator.kind.value,
                    start=fragment.locator.start,
                    end=fragment.locator.end,
                    section=fragment.locator.section,
                    path=fragment.locator.path,
                ),
            )
        ],
    )

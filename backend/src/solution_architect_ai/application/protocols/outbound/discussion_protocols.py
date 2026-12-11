from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.data_models import ModelDataDiscussion
from solution_architect_ai.application.models.inbound.discussion_models import (
    CreateDiscussion,
    ModelDataSubject,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.application.models.outbound.discussion_models import DiscussionBinding


class DiscussionStore(Protocol):
    async def analysis(self, run_id: UUID) -> ExtractionView: ...
    async def check_version(self, version_id: UUID) -> None: ...
    async def create(self, command: CreateDiscussion, binding: DiscussionBinding) -> ChatView: ...
    async def replay(self, command: CreateDiscussion) -> ChatView | None: ...
    async def operation(self, operation_id: UUID) -> ChatView: ...
    async def get(self, chat_id: UUID) -> DiscussionBinding | None: ...


class DiscussionContext(Protocol):
    async def prepare(self, chat_id: UUID) -> PreparedDiscussion | None: ...


class ModelDataReader(Protocol):
    async def discussion(self, subject: ModelDataSubject) -> ModelDataDiscussion: ...

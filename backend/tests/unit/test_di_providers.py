from pathlib import Path

import pytest
from dishka import AsyncContainer, make_async_container

from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionContext,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.discussions import DiscussionProvider
from solution_architect_ai.di.documents import DocumentProvider
from solution_architect_ai.di.extraction import ExtractionProvider
from solution_architect_ai.di.providers import AppProvider


@pytest.mark.anyio
@pytest.mark.parametrize("with_extraction", [False, True])
async def test_base_providers_support_chat_without_discussion(
    tmp_path: Path, with_extraction: bool
) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    container: AsyncContainer = make_async_container(
        AppProvider(),
        *([DocumentProvider(), ExtractionProvider()] if with_extraction else []),
        context={Settings: settings},
    )
    async with container:
        assert await container.get(DiscussionContext | None) is None


@pytest.mark.anyio
async def test_discussion_provider_binds_the_optional_chat_context(tmp_path: Path) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    container: AsyncContainer = make_async_container(
        AppProvider(),
        DocumentProvider(),
        ExtractionProvider(),
        DiscussionProvider(),
        context={Settings: settings},
    )
    async with container:
        context: DiscussionContext | None = await container.get(DiscussionContext | None)
        assert context is not None

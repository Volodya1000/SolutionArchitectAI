from typing import Final
from uuid import UUID

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.internal.models.chat_title import ChatTitle, title_context
from solution_architect_ai.application.models.outbound.chat_title_models import TitleConversation

INVALID: Final[list[str]] = [
    "",
    " ",
    "A\nB",
    "A\tB",
    "# Title",
    "**Title**",
    "*Title*",
    "\u2066Title",
    "`Title`",
    "[Title](https://example.test)",
    '"Title"',
    "Q" * 81,
]


@pytest.mark.parametrize("value", INVALID)
def test_invalid_model_titles_are_rejected_instead_of_rewritten(value: str) -> None:
    with pytest.raises(ValidationError):
        ChatTitle(title=value)


@pytest.mark.parametrize("value", ["Границы платёжного сервиса", "Payment service boundaries"])
def test_valid_plain_model_title_is_preserved(value: str) -> None:
    assert ChatTitle(title=value).title == value


def test_extra_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ChatTitle.model_validate({"title": "Topic", "explanation": "Unwanted commentary"})


def test_context_is_bounded_text_without_image_payload_or_identifiers() -> None:
    conversation: TitleConversation = TitleConversation(
        UUID(int=123),
        "Payment boundary. ![diagram](data:image/png;base64,PRIVATE) " + "Q" * 5000,
        "Split processing from settlement. " + "Z" * 5000,
    )
    content: str = title_context(conversation)
    assert "Payment boundary." in content
    assert "Split processing from settlement." in content
    assert "PRIVATE" not in content
    assert str(conversation.chat_id) not in content
    assert len(content) <= 2420
    assert "Q" * 1201 not in content
    assert "Z" * 1201 not in content

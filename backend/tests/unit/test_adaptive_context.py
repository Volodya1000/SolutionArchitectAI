from dataclasses import replace
from typing import Final
from uuid import UUID

import pytest
from tiktoken import Encoding

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPolicy,
)
from solution_architect_ai.application.internal.context.extraction.response_estimator import (
    estimate_response_tokens,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.extraction_models import StoredModelProfile
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.di.model_profiles import generation_profile
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.infrastructure.context import LangChainTokenCounter

NAMESPACE: Final[UUID] = UUID(int=99)


class CharacterCounter:
    def count(self, messages: list[MessageView]) -> int:
        return sum(len(message.content) + 12 for message in messages)


def test_separate_provider_limits_do_not_reserve_output_from_input() -> None:
    profile: ModelProfile = ModelProfile(
        "cloud",
        StructuredMode.JSON_TEXT,
        16384,
        65536,
        256,
        input_limit=12000,
        shared_context=False,
    )
    policy: ContextPolicy = ContextPolicy(
        16384,
        65536,
        256,
        input_limit=12000,
        shared_context=False,
    )
    settings: LLMSettings = LLMSettings(
        context_window=16384,
        output_limit=65536,
        input_limit=12000,
        shared_context=False,
    )
    assert (
        profile.input_budget
        == policy.input_budget
        == generation_profile(settings).input_budget
        == 11744
    )


def test_shared_provider_window_respects_both_the_total_and_input_cap() -> None:
    profile: ModelProfile = ModelProfile(
        "local",
        StructuredMode.JSON_TEXT,
        16384,
        6912,
        256,
        input_limit=12000,
    )
    assert profile.input_budget == 9216
    assert replace(profile, input_limit=8000).input_budget == 7744


@pytest.mark.parametrize("expansion", [0, -1, float("nan"), float("inf")])
def test_response_planning_rejects_nonfinite_or_nonpositive_expansion(expansion: float) -> None:
    with pytest.raises(ValueError, match="context policy"):
        ContextPolicy(16384, 6912, 256, response_expansion=expansion)


def test_response_estimate_does_not_invent_a_requirement_for_each_fragment() -> None:
    source: ContextFragment = ContextFragment(
        NAMESPACE,
        NAMESPACE,
        "a" * 64,
        NAMESPACE,
        SourceLocator(LocatorKind.LINES, 1, 2),
        "First clause.\nSecond clause.",
        0,
    )
    fragmented: tuple[ContextFragment, ...] = (
        replace(source, text="First clause."),
        replace(source, fragment_id=UUID(int=100), text="Second clause."),
    )
    whole: int = estimate_response_tokens((source,), CharacterCounter())
    assert estimate_response_tokens(fragmented, CharacterCounter()) == whole
    assert estimate_response_tokens((), CharacterCounter()) == 32
    assert estimate_response_tokens((source,), CharacterCounter(), 3) > whole


def test_configured_encoding_counts_cyrillic_as_text_without_treating_user_special_tokens() -> None:
    # A small real byte tokenizer has an independently known two-token encoding for я.
    encoding: Encoding = Encoding(
        name="fixture",
        pat_str=r"(?s).",
        mergeable_ranks={bytes([index]): index for index in range(256)},
        special_tokens={},
    )
    counter: LangChainTokenCounter = LangChainTokenCounter(1, chat_prompt=False)
    counter.encoding = encoding
    message: MessageView = MessageView(
        id=NAMESPACE,
        role=MessageRole.USER,
        content="я",
        position=0,
        incomplete=False,
    )
    assert counter.count([message]) == 10
    assert counter.accuracy == "text_exact_framing_estimated"
    assert LangChainTokenCounter(1).accuracy == "approximate"


def test_persisted_model_profile_retains_capabilities_from_validated_settings() -> None:
    settings: LLMSettings = LLMSettings(
        context_window=128000,
        output_limit=65536,
        input_limit=100000,
        shared_context=False,
        response_expansion=2.5,
    )
    stored: StoredModelProfile = StoredModelProfile.model_validate(
        settings.model_dump(mode="json", exclude={"api_key"}),
    )
    assert stored.input_limit == 100000
    assert not stored.shared_context
    assert stored.response_expansion == 2.5


def test_historical_profile_keeps_shared_window_and_unknown_estimator() -> None:
    legacy: dict[str, object] = LLMSettings().model_dump(
        mode="json",
        exclude={
            "api_key",
            "input_limit",
            "shared_context",
            "response_expansion",
            "tokenizer_encoding",
        },
    )
    saved: StoredModelProfile = StoredModelProfile.model_validate(legacy)
    assert saved.shared_context
    assert saved.input_limit is None
    assert saved.response_expansion is None
    assert saved.tokenizer_encoding is None
    assert saved.model == legacy["model"]
    assert saved.context_window == legacy["context_window"]
    assert saved.output_limit == legacy["output_limit"]
    assert StoredModelProfile.model_validate_json(saved.model_dump_json()) == saved

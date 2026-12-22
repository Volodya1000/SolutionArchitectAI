from typing import Final

from solution_architect_ai.application.internal.prompts.policies import (
    UNTRUSTED_DATA,
    USER_LANGUAGE,
)
from solution_architect_ai.application.internal.validation.source_language import script_counts
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.domain.messages import MessageRole

REVIEW_EVIDENCE_INSTRUCTIONS: Final = " ".join(
    (
        UNTRUSTED_DATA,
        USER_LANGUAGE,
        "Use target_question.basis and its own sources. Candidate quotes, status and reason can "
        "differ from requirement evidence. Match source_fragments by version_id and fragment_id. "
        "An authentic fragment does not verify a different candidate quote.",
        "Read the whole conversation. Apply the user's latest corrections, dropping withdrawn "
        "conditions. Distinguish a substantive choice, agreement with one identifiable option, "
        "partial agreement, objection, ambiguity, hypothesis and a request for clarification. "
        "Name the agreed option and preserve every condition and exception. Silence or limits "
        "on wording do not change business rules. An assistant suggestion alone proves nothing.",
        "For a proposal, references must quote user messages exactly by message_id, including the "
        "latest user message. support must be a meaningful exact substring of the LATEST user quote. "
        "Prefer copying the whole latest user message unchanged as its reference quote. Use its "
        "id, not a source, assistant or requirement ID. Never normalize spacing or punctuation "
        "inside a quote. A request just to prepare an assumption is not an assumption. If the "
        "user asks to adopt an assumption but did not supply an owner, ask who will verify it instead of guessing. "
        "Reconstruct the decision by scope in time order. A withdrawal cancels earlier consent in "
        "that scope even if quoted. A replacement applies only to the named environment and operation. "
        "Never copy a superseded choice into the outcome. If nothing remains agreed ask for clarification. "
        "Choose the response language from that final substantive user turn even if very short. "
        "Use it for reason, basis, answer, question, scope, remainder and verification prose, "
        "regardless of the much longer document or earlier turns. Preserve verbatim evidence. "
        "Never invent consent. If agreement is ambiguous, evidence is insufficient or the request "
        "requires amending an approved requirement, return kind=clarify, intent=clarification, "
        "references=[], support=null and ask a specific question. Leave other outcomes null.",
    )
)


def review_language(messages: list[MessageView]) -> str:
    """Only fixed guidance crosses into the system role. Script does not identify a language."""
    latest: str = next((m.content for m in reversed(messages) if m.role == MessageRole.USER), "")
    cyrillic: int
    latin: int
    cyrillic, latin = script_counts(latest)
    if len(latest.split()) < 2:
        return ""
    if latin >= 6 and cyrillic == 0:
        return (
            " OUTPUT LANGUAGE: The last user wrote in Latin script. Identify the language of "
            "that turn alone. If English, write in English. If Spanish, write in Spanish. "
            "Do not answer in Russian or copy Russian field values. Translate all generated "
            "prose including remainder text, even on retain. Only verbatim evidence, names "
            "and IDs stay unchanged."
        )
    if cyrillic >= 6 and latin == 0:
        return (
            " OUTPUT LANGUAGE: The last user wrote in Cyrillic. Match that turn's language "
            "in all generated prose, keeping evidence, names and IDs unchanged."
        )
    return ""

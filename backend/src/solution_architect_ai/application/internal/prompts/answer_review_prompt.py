from typing import Final

from solution_architect_ai.application.internal.prompts.review_evidence_prompt import (
    REVIEW_EVIDENCE_INSTRUCTIONS,
)

PROMPT_VERSION: Final = "answer-review-3"
INSTRUCTIONS: Final = (
    (
        "Draft an answer only to target_question. When users explicitly settle all or PART of it, "
        "including partial_agreement, return kind=answer with answer and support, question=null. An "
        "unresolved remainder alone does not require kind=clarify. State the decision, its limits and "
        "any unresolved part in answer.text. In basis distinguish the user's choice from document "
        "facts. If no part is settled, including a bare assent to several alternatives, an objection "
        "without replacement or a guess, return only kind=clarify with a question. Set answer and "
        "support to null, references=[]. Never cite an assistant message, even for context. "
    )
    + REVIEW_EVIDENCE_INSTRUCTIONS
    + (
        " For assent, first count the distinguishable options in the preceding assistant turn. Assent "
        "to a list of alternatives selects NONE of them. In that case this is the required shape: "
        '{"kind":"clarify","intent":"clarification","question":"Which option do you '
        'choose?","references":[],"support":null,"answer":null}. Localize the question. Only assent '
        "to a single unambiguous proposal counts as agreement."
    )
)

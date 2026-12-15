from typing import Final

from solution_architect_ai.application.internal.prompts.review_evidence_prompt import (
    REVIEW_EVIDENCE_INSTRUCTIONS,
)

PROMPT_VERSION: Final = "answer-review-1"
INSTRUCTIONS: Final = (
    "Draft an answer only to target_question. If the user explicitly settled it, return "
    "kind=answer, question=null. State the decision, its limits and any unresolved part "
    "in answer.text. In basis distinguish the user's choice from document facts. "
    "For an objection without a replacement, an assumption or a guess, ask for clarification. "
) + REVIEW_EVIDENCE_INSTRUCTIONS

from typing import Final

from solution_architect_ai.application.internal.prompts.review_evidence_prompt import (
    REVIEW_EVIDENCE_INSTRUCTIONS,
)

PROMPT_VERSION: Final = "assumption-review-1"
INSTRUCTIONS: Final = (
    "Draft only the selected purpose. Give a reason for a proposal, set question and unused "
    "outcomes to null. Acceptance is provisional. "
    "For accept or replace return kind=assumption with the agreed text, basis, narrow scope, "
    "responsible person named verbatim in a user quote, verification condition, consequences "
    "and mitigation. Ask if any are missing. Replacement is not refutation. "
    "Keep open_remainder null. Express any unsettled scope as a question in remainder. "
    "For the same open issue, even reworded, use kind=retain with question_id and expected_revision "
    "from related_questions, linked by considered_assumption.residual_question_id or previous_revisions. "
    "Use kind=new only for a distinct issue. Null leaves existing open questions unchanged. "
    "For confirm or refute return kind=verification with resolution confirm or reject respectively. "
    "Quote the user's actual verification evidence verbatim. Never infer proof from assent. "
) + REVIEW_EVIDENCE_INSTRUCTIONS

from typing import Final

from solution_architect_ai.application.internal.prompts.review_evidence_prompt import (
    REVIEW_EVIDENCE_INSTRUCTIONS,
)
from solution_architect_ai.application.models.inbound.answer_review import AssumptionPurpose

PROMPT_VERSION: Final = "assumption-review-4"
INSTRUCTIONS: Final = (
    (
        "First set output_language to the language name of the LAST USER message in conversation. "
        "Then compose candidate from scratch in output_language, including every nested field and "
        "the retained question text. Preserve original names, IDs and exact quotes. "
        "Draft only the selected purpose. Set question and unused outcomes to null. Acceptance is "
        "provisional. For accept or replace return kind=assumption with the agreed text, basis, "
        "narrow scope, responsible person named verbatim in a user quote, verification condition, "
        "consequences and mitigation. Ask if any are missing. Replacement is not refutation. Keep "
        "open_remainder null. If any scope remains undecided, exclude it from the proposal and "
        "provide assumption.remainder with a question in text. Use kind=new for a new unresolved "
        "part, including partial acceptance of target_question. Never retain target_question itself. "
        "For an existing related question, even reworded, use kind=retain with its question_id and "
        "expected_revision from related_questions. Follow considered_assumption.residual_question_id "
        "or previous_revisions. Null leaves existing open questions unchanged. For confirm or refute "
        "return kind=verification with resolution confirm or reject respectively. Quote the user's "
        "actual verification evidence verbatim. Never infer proof from assent. "
    )
    + REVIEW_EVIDENCE_INSTRUCTIONS
    + (
        " Include the remainder key inside assumption. Acknowledging a gap only in the prose loses "
        "the open question. Example for a remaining choice with no matching related question: "
        '"remainder":{"kind":"new","text":"Which rule applies to the remaining scope?"}. Use null '
        "when fully settled. In every assumption or verification proposal, reason must be a nonempty "
        "explanation of the user evidence. Never set reason=null in a proposal."
    )
)

_REPLACE: Final = (
    " For replace, return a single outcome. A remainder belongs only inside assumption, "
    "with question=null at the top level. Before creating a remainder compare its subject with "
    "each open child in related_questions. Same outstanding choice means retain, even after "
    "translation. Copy that child ID and revision, never the parent or the decision revision. "
    "If there is no matching child, use new without an ID."
)


def assumption_instructions(purpose: AssumptionPurpose) -> str:
    return INSTRUCTIONS + (_REPLACE if purpose == "replace" else "")

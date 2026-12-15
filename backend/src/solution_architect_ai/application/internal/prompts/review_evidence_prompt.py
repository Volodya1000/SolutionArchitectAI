from typing import Final

REVIEW_EVIDENCE_INSTRUCTIONS: Final[str] = (
    " Классифицируй intent: substantive (содержательное решение), agreement (согласие на конкретный вариант), "
    "partial_agreement, ambiguous_agreement, objection, hypothesis, clarification. "
    "Договорились/Меня устраивает этот вариант могут относиться к точному единственному варианту; "
    "при нескольких альтернативах уточни. Частичное согласие сохраняет все ограничения. "
    "Отменённое условие не включай; старую цитату после противоположной поправки не используй. "
    "Не добавляй автоматическую отмену в эту формулировку — ограничение текста, не правило BRD. "
    "Верни references: список {message_id,quote} из conversation, точные цитаты пользователя. "
    "Для согласия также укажи выбранный вариант в тексте; для partial_agreement — условия и остаток. "
    "Для предложения references обязательно включает последнее сообщение пользователя. "
    "support — точная цитата внутри одной из references.quote. Для clarify references=[], intent=clarification."
)

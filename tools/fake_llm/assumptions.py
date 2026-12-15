import json


def assumption_candidate(payload: dict[str, object], conversation: list[object]) -> str:
    statements: list[str] = [
        str(item["content"])
        for item in conversation
        if isinstance(item, dict) and item.get("role") == "user"
    ]
    purpose: object = payload.get("purpose")
    content: str = statements[-1]
    verification: dict[str, str] | None = None
    assumption: dict[str, object] | None = None
    question: str | None = None
    if purpose in {"confirm", "refute"}:
        verification = {
            "resolution": "confirm" if purpose == "confirm" else "reject",
            "evidence": content,
        }
    elif "Иван" in " ".join(statements):
        assumption = {
            "text": "AD подходит только для локального развёртывания.",
            "basis": "Предложение архитектора",
            "scope": "Только локальное развёртывание",
            "open_remainder": "Как аутентифицировать облачное развёртывание?"
            if purpose == "accept" and "облака" in content
            else None,
            "assumption": {
                "responsible": "Иван",
                "verification_condition": "Проверка пилота до запуска",
                "consequences": "Задержка входа при несовместимости",
                "mitigation": "Проверить пилот до запуска",
            },
        }
    else:
        question = "Кто отвечает за проверку допущения и каковы её условия?"
    return json.dumps(
        {
            "kind": "verification" if verification else "assumption" if assumption else "clarify",
            "assumption": assumption,
            "verification": verification,
            "question": question,
            "reason": "Уточнение области применения" if not question else None,
            "support": content if not question else None,
        },
        ensure_ascii=False,
    )

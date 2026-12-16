"""Offline fixture for testing graph review. No production fallback or BRD matching."""


def initial_answer(*, routed: bool = False) -> dict[str, object]:
    def item(key: str, name: str, purpose: str) -> dict[str, object]:
        return {"key": key, "name": name, "purpose": purpose, "refs": ["R1"]}

    result: dict[str, object] = {
        "tag": "propose_initial_architecture",
        "system": item(
            "system",
            "Обработка поручений",
            "Сохранять поступившие документы и обеспечивать сверку.",
        ),
        "exclusions": "Передача во внешние системы не предусмотрена.",
        "rationale": "Разделяем приём и хранение, чтобы повторная доставка не уничтожала историю.",
        "alternative": "Хранить документы внутри обработчика.",
        "consequences": "Проще запуск, но при замене обработчика требуется перенос всей истории.",
        "constraints": ["Не терять исходные реквизиты при повторной доставке."],
        "unknowns": ["Не определён предельный объём архива."],
        "participants": [
            {
                **item("intake", "Приём документов", "Проверяет полноту реквизитов перед записью."),
                "kind": "component",
                "origin": "proposed_new",
                "existence_quote": None,
            },
            {
                **item("archive", "Архив поручений", "Сохраняет оригинал для повторной сверки."),
                "kind": "component",
                "origin": "proposed_new",
                "existence_quote": None,
            },
            {
                **item("operator", "Оператор сверки", "Возможный участник ручной сверки."),
                "kind": "actor",
                "origin": "unconfirmed_external",
                "existence_quote": None,
            },
        ],
        "datasets": [
            {
                **item("document", "Поручение", "Номер, дата, сумма и получатель."),
                **({"specified_fields": []} if routed else {}),
                "owner": "intake",
                "storage": "archive",
            }
        ],
        "exchanges": [
            {
                **item("delivery", "Передача поручения", "Исходные реквизиты сохраняются вместе."),
                "source": "intake",
                "target": "archive",
                "data": ["document"],
                "access": "write",
                "invocation": {
                    **item(
                        "save",
                        "Сохранение документа",
                        "Инициатор передаёт поручение на хранение.",
                    ),
                    "initiator": "source",
                },
            }
        ],
        "assumptions": [
            {
                "text": "Архив доступен во время приёма.",
                "responsible": "Владелец архива",
                "verify": "Проверить часы обслуживания.",
                "risk": "Задержка записи.",
                "mitigation": "Предусмотреть повтор.",
                "depends_on": ["save"],
            }
        ],
    }
    if routed:
        result["alternative"] = {
            "compliant_mechanism": result["alternative"],
            "tradeoff_and_switch_condition": result["consequences"],
        }
        del result["exchanges"]
        result["routes"] = [
            {
                **item("delivery", "Передача поручения", "Исходные реквизиты сохраняются вместе."),
                "operation": "write",
                "call_path": ["intake", "archive"],
                "data": ["document"],
                "query_inputs": [],
                "invocation": item(
                    "save", "Сохранение документа", "Инициатор передаёт поручение на хранение."
                ),
            }
        ]
        result["constraints"] = [
            {"rule": "Сохранить реквизиты", "observable_effect": "Повтор не уничтожает историю."}
        ]
    return {"result": result}

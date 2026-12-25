"""Display-only wording. No transformations are allowed in evidence or model inputs."""

import re
from collections import Counter
from typing import Final

_CODE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Z\u0410-ЯЁ][A-Z\u0410-ЯЁ0-9]{0,11}-[0-9]{1,5}[.:)]?\s+"
)
_LITERAL: Final[str] = r'«[^«»]*»|"[^"]*"|\x60[^\x60]*\x60|“[^”]*”'
_QUOTED: Final[re.Pattern[str]] = re.compile(f"({_LITERAL})")
# This is a lexical veto, never a claim of semantic equivalence. Counts matter:
# two "once" constraints must not become one, even if the number remains present.
_CONDITION: Final[re.Pattern[str]] = re.compile(
    _LITERAL
    + r"|(?:/[\w.~{}%-]+)+(?<!\.)"
    + r"|[a-zA-Z][a-zA-Z\d_.:-]*\b"
    + r"|\b(?:по \w+скому времени)\b"
    + r"|(?:[<>!=≤≥]=?\s*)?[+-]?\d+(?:[.,:/-]\d+)*\s*%?"
    + r"|\b(?:или|либо|если|когда|кроме|только|не|нет|без|ни|нельзя|никогда|никак\w*"
    + r"|запрещ\w*|заново|\u043e\u0431[\u0430е]|обои[хм]|кажд\w*|один|одну|одна|одно|два|две|двух|двумя"
    + r"|ошибк\w*|пуст\w*|нажатие|повтор\w*|изменени\w*|сохраня\w*"
    + r"|три|тре[хм]|трё[хм]|раза?|ровно|синхрон\w*|асинхрон\w*|автоматическ\w*"
    + r"|менее|более|позже|раньше|до|после|сразу|одновременно|долж\w*|обязан\w*"
    + r"|секунд\w*|минут\w*|час|часа|часов|часы|дней|дня|дням|день|сут\w*|месяц\w*|лет|год\w*)\b",
    re.IGNORECASE,
)
_TRANSFER: Final[re.Pattern[str]] = re.compile(
    r"\b(?:получа|вызыва|переда|отправля|запраши|принима|возвраща)\w*\b", re.IGNORECASE
)
# A response can retain the payload, numbers and verbs yet silently skip a hop.
# Preserve explicit endpoint names and their order in transfers. A paraphrase
# using other roles needs a human to restore the original wording.
_ENDPOINT: Final[re.Pattern[str]] = re.compile(
    r"\b(?:сервис|клиент|экран|каталог|шлюз|портал|отправител|получател|оператор|"
    r"пользовател|сервер|поставщик|потребител|посредник|модул|систем)\w*\b",
    re.IGNORECASE,
)
_PREFIX: Final[re.Pattern[str]] = re.compile(
    r"^(?:ну,\s*|в общем,\s+|скажем так,\s+|(?:следует|нужно|необходимо|важно) "
    r"(?:отметить|подчеркнуть), что |обращаем (?:ваше )?внимание на то, что )+",
    re.IGNORECASE,
)
_TOPIC: Final[re.Pattern[str]] = re.compile(
    r"^что касается (?:собственно )?(?:(?:самого|самой) )?([\u0430-яё]{5,}), то ", re.IGNORECASE
)
# Two prohibitions count separately unless one is an explicit restatement with
# matching action and manner. Keep the original object and the complete ban.
_REDUNDANT_BAN: Final[re.Pattern[str]] = re.compile(
    r"(?P<ban>\b(?P<action>\w{4,})(?:ять|ать|ить) \w+ (?P<how>\w{4,})[и\u043e] нельзя)"
    r", то есть (?P=how)(?:их|ых) (?P=action)ов быть не должно(?=[.!?]|$)",
    re.IGNORECASE,
)
# Keep the explicit timezone for both values. A different place name, an
# extra qualifier or a different grammatical form disables this reduction.
_TIME_PAIR: Final[re.Pattern[str]] = re.compile(
    r"\b(?:время) (\w{4,}) и время (\w{4,}) по (?P<place>[\u0430-яё-]{3,})(?:ве|е|ску|\u0443|ю), "
    r"то есть \u043e\u0431\u0430 (?:времени|значения) (?:указаны|даны|показаны) "
    r"(?P<zone>по (?P=place)(?:ов)?скому времени)(?=[.!?]|$)",
    re.IGNORECASE,
)
# Rewrite only bounded phrases. Quoted labels, code, table cells and line breaks
# can have exact contractual meaning even when they look like conversational prose.
_REPLACEMENTS: Final[tuple[tuple[re.Pattern[str], str], ...]] = tuple(
    (re.compile(pattern, re.IGNORECASE), replacement)
    for pattern, replacement in (
        (r", (?:в свою очередь|скажем так|так сказать|собственно говоря), ", " "),
        (r", то в (?:этом|таком) случае ", ", "),
        (r"\bв том случае, если ", "если "),
        (r"\bв случае наличия\b", "при наличии"),
        (r"\b(?:предоставляет пользователю возможность)\b", "позволяет пользователю"),
        (r"\bв течение периода времени\b", "в течение"),
        (r"\b(?:по истечении срока длительностью)\b", "через"),
        (r"\bв целях обеспечения\b", "для обеспечения"),
        (r"\bдля того, чтобы\b", "чтобы"),
        (r"\b(?:осуществляет передачу данных)\b", "передаёт данные"),
        (r"\b(?:осуществляет проверку)\b", "проверяет"),
        (r"\b(?:производит загрузку)\b", "загружает"),
        (r"\b(?:должна обеспечивать возможность)\b", "должна позволять"),
        (r"\bв виде (?=JSON\b|XML\b|CSV\b|PDF\b)", "в "),
        (r"\b(поля(?:ми)?|форматах|параметрами), \u0430 именно ", r"\1 "),
        (r"\b(?:без каких-либо изменений)\b", "без изменений"),
        (r"\b(?:время) (\w{4,}) и время (\w{4,})\b", r"время \1 и \2"),
    )
)


def source_wording(text: str) -> str:
    return _CODE.sub("", text.strip(), count=1)


def _normalize_term(value: str) -> str:
    if value.startswith(("«", '"', "“", "\x60", "/")) or value.isascii():
        return value
    return value.casefold()


def _terms(text: str) -> list[str]:
    canonical: str = _REDUNDANT_BAN.sub(r"\g<ban>", _QUOTED.sub("\ue000", text))
    literals: list[str] = _QUOTED.findall(text)
    return literals + [
        _normalize_term(match.group().strip()) for match in _CONDITION.finditer(canonical)
    ]


def _endpoints(text: str) -> list[str]:
    return [name.casefold() for name in _ENDPOINT.findall(_QUOTED.sub("", text))]


def protected_terms(text: str) -> list[str]:
    return _terms(text) + (_endpoints(text) if _TRANSFER.search(text) else [])


def changed_conditions(original: str, edited: str) -> list[str]:
    source: Counter[str] = Counter(_terms(original))
    revised: Counter[str] = Counter(_terms(edited))
    changed: list[str] = [item for item in (source | revised) if source[item] != revised[item]]
    if _TRANSFER.search(original):
        endpoints: list[str] = _endpoints(original)
        proposed: list[str] = _endpoints(edited)
        if endpoints != proposed:
            changed.extend(dict.fromkeys([*endpoints, *proposed]))
    return changed


def _shorten_clause(sentence: str) -> str:
    text: str = _PREFIX.sub("", sentence)
    text = _REDUNDANT_BAN.sub(r"\g<ban>", text)
    text = _TIME_PAIR.sub("время \\1 и \\2. \u041e\u0431\u0430 значения — \\g<zone>", text)
    topic: re.Match[str] | None = _TOPIC.match(text)
    if topic:
        stem: str = re.escape(topic.group(1)[:-1])
        remaining: str = text[topic.end() :]
        if re.search(rf"\b{stem}[\u0430-яё]\b", remaining, re.IGNORECASE):
            text = remaining
    if re.search(r"\b(?:нажима\w*) (?:на )?кнопку\b", text, re.IGNORECASE):
        text = re.sub(
            r", (?:то в этот момент, )?то есть (?:именно )?(?:по нажатию|при нажатии на)"
            r" (?:этой кнопки|эту кнопку), ",
            ", ",
            text,
        )
    pattern: re.Pattern[str]
    replacement: str
    for pattern, replacement in _REPLACEMENTS:
        text = pattern.sub(replacement, text)
    if text and sentence[:1].isupper():
        text = text[0].upper() + text[1:]
    return text


def concise_wording(original: str) -> str | None:
    if "\n" in original or "|" in original or "\ue000" in original:
        return None
    quoted: list[str] = _QUOTED.findall(original)
    plain: str = _QUOTED.sub("\ue000", original)
    compressed: str = " ".join(
        _shorten_clause(sentence) for sentence in re.split(r"(?<=[.!?]) ", plain)
    )
    literals: list[str] = [*quoted, ""]
    candidate: str = "".join(
        clause + literal
        for clause, literal in zip(compressed.split("\ue000"), literals, strict=True)
    ).strip()
    if not candidate or len(candidate) >= len(original) or changed_conditions(original, candidate):
        return None
    return candidate

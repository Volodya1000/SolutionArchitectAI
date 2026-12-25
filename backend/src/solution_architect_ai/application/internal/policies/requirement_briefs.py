"""Display-only wording. No transformations are allowed in evidence or model inputs."""

import re
from collections import Counter
from typing import Final

_CODE: Final[re.Pattern[str]] = re.compile(r"^R-[0-9]{1,5}[.:)]?\s+")
_LITERAL: Final[str] = r"""«[^«»]*»|"[^"]*"|'[^']*'|\x60[^\x60]*\x60|“[^”]*”|„[^“]*“"""
_QUOTED: Final[re.Pattern[str]] = re.compile(f"({_LITERAL})")
_ONE: Final[str] = r"(?:один|одну|одна|одно|одного|одному|одним|одном|одной|одною)"
# This is a lexical veto, never a claim of semantic equivalence. Counts matter:
# two "once" constraints must not become one, even if the number remains present.
_CONDITION: Final[re.Pattern[str]] = re.compile(
    _LITERAL
    + r"|…|\.{3,}"
    + r"|(?:/[\w.~{}%-]+)+(?<!\.)"
    + r"|[a-zA-Z][a-zA-Z\d_.:-]*\b"
    + r"|\b(?:по \w+скому времени)\b"
    + r"|(?:[<>!=≤≥]=?\s*)?[+-]?\d+(?:[.,:/-]\d+)*(?:\s*%)?"
    # A unit adjacent to a number has no word boundary. A one-letter unit
    # without a quantity may also be a preposition.
    + r"|(?<=\d)[ \t\u00a0\u202f]*(?:нс|мкс|мс|\u0441|сек|мин|ч|сут|[кмгт]\u0431|[кмгт]?бит)\b"
    + r"|\b(?:к|в|\u0441|от)(?=\s+\d{1,2}:\d{2}\b)"
    + r"|\b(?:или|либо|если|когда|кроме|только|не|нет|без|ни|нельзя|никогда|никак\w*"
    + rf"|запрещ\w*|заново|\u043e\u0431[\u0430е]|обои[хм]|кажд\w*|{_ONE}"
    + r"|два|две|двух|двумя"
    + r"|ошибк\w*|пуст\w*|нажатие|повтор\w*|изменени\w*|сохраня\w*"
    + r"|ответ\w*|запуска\w*|показыва\w*|отменя\w*|заверши\w*|любо[йеямуг]\w*|хотя бы"
    + r"|авторизаци\w*|аутентификаци\w*|шифровани\w*|подпис[ьи]\w*|парол\w*"
    + r"|четыр\w*|пять|пяти|шесть|шести|семь|семи|восемь|восьми|девять|девяти|десять|десяти"
    + r"|рабоч\w*|календарн\w*|миллисекунд\w*|мс|[кмгт]\u0431|(?:кило|мега|гига|тера)?байт\w*"
    + r"|три|тре[хм]|трё[хм]|раза?|ровно|синхрон\w*|асинхрон\w*|автоматическ\w*"
    + r"|менее|более|позже|раньше|до|после|сразу|одновременно|долж\w*|обязан\w*"
    + r"|дольше|меньше|больше|позднее|ранее|минимум|максимум|в течение|через|спустя"
    + r"|секунд\w*|минут\w*|час|часа|часов|часы|дней|дня|дням|день|сут\w*|месяц\w*|лет|год\w*)\b",
    re.IGNORECASE,
)
_ARROW: Final[str] = r"(?:→|⇒|←|⇐|->|<-)"
_ACTION: Final[str] = (
    r"\b(?:получа|вызыва|переда|отправля|запраши|принима|возвраща|верну|обраща|направля)\w*\b"
)
_TRANSFER: Final[re.Pattern[str]] = re.compile(_ACTION + "|" + _ARROW, re.IGNORECASE)
_SCOPED: Final[re.Pattern[str]] = re.compile(
    _ACTION + r"|\b(?:кроме|за исключением|исключая|если только|исключени[ея])\b", re.IGNORECASE
)
# A response can retain the payload, numbers and verbs yet silently skip a hop.
# Preserve explicit endpoint names and their order in transfers. A paraphrase
# using other roles needs a human to restore the original wording.
_ENDPOINT: Final[str] = (
    r"\b(?:сервис|клиент|экран|каталог|шлюз|портал|отправител|получател|оператор|"
    r"пользовател|посетител|сервер|поставщик|потребител|посредник|модул|систем)\w*\b"
    # Keep a following name in the genitive, e.g. "сервис оплаты".
    r"(?: [\u0430-яё-]{3,}(?:и|ы|я|ов|ев|ей|ок|ек)\b)?"
)
# In an explicit route heading keep both complete names. Matching just the role
# "service" cannot distinguish two services with different contracts.
_ROUTE: Final[str] = (
    r"(?:^|(?<=[,.;!?\n]))(?P<route>[^:,;.!?\n]{1,120}"
    + _ARROW
    + r"[^:,;.!?\n]{1,120})(?=[:,;.!?\n]|$)"
)
_TRANSFER_TERMS: Final[re.Pattern[str]] = re.compile(
    "|".join((_ROUTE, _CONDITION.pattern, _ENDPOINT, _ACTION, _ARROW)),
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
_HANDOFF: Final[re.Pattern[str]] = re.compile(
    r"\b(?:осуществляет передачу данных)\b", re.IGNORECASE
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
        (r"\bв целях обеспечения\b", "для обеспечения"),
        (r"\bдля того, чтобы\b", "чтобы"),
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
    if value.startswith(("«", '"', "'", "“", "„", "\x60", "/")) or value.isascii():
        return value
    if re.fullmatch(_ONE, value, re.IGNORECASE):
        return "один"
    return value.casefold()


def _terms(text: str, *, transfer: bool) -> list[str]:
    # Collapse a restated ban only outside verbatim labels. Keep labels inline:
    # extracting them first would lose their association with quantities.
    canonical: str = "".join(
        part if index % 2 else _canonical_phrases(part)
        for index, part in enumerate(_QUOTED.split(text))
    )
    pattern: re.Pattern[str] = _TRANSFER_TERMS if transfer else _CONDITION
    return [
        match.group().strip()
        if match.lastgroup == "route"
        else _normalize_term(match.group().strip())
        for match in pattern.finditer(canonical)
    ]


def _canonical_phrases(text: str) -> str:
    handoff: str = _HANDOFF.sub("передаёт данные", text)
    deadline: str = re.sub(
        r"\b(?:по истечении срока длительностью)\b", "через", handoff, flags=re.IGNORECASE
    )
    return _REDUNDANT_BAN.sub(r"\g<ban>", deadline)


def protected_terms(text: str) -> list[str]:
    return _terms(text, transfer=bool(_TRANSFER.search(text)))


def changed_conditions(original: str, edited: str) -> list[str]:
    transfer: bool = bool(_TRANSFER.search(original) or _TRANSFER.search(edited))
    before: list[str] = _terms(original, transfer=transfer)
    after: list[str] = _terms(edited, transfer=transfer)
    changed: list[str] = _differences(before, after)
    if changed:
        return changed
    return _differences(_scoped_words(original), _scoped_words(edited))


def _scoped_words(text: str) -> list[str]:
    # Arbitrary participant names and exception subjects cannot be enumerated.
    # In those clauses allow the known filler reductions, then compare the
    # remaining words in order. Other clauses still allow manual paraphrases.
    if not _SCOPED.search(text):
        return []
    clauses: list[str] = re.split(r"[.!?;](?:\s+|$)|\n+", _reduce_wording(text))
    return [
        word
        for clause in clauses
        if _SCOPED.search(clause)
        for word in re.findall(r"\w+|,", clause.casefold())
    ]


def _differences(before: list[str], after: list[str]) -> list[str]:
    if before == after:
        return []
    source: Counter[str] = Counter(before)
    revised: Counter[str] = Counter(after)
    changed: list[str] = [item for item in (source | revised) if source[item] != revised[item]]
    if changed:
        return changed
    # Same multiplicities can still assign each port to the wrong call.
    return list(dict.fromkeys(a for a, b in zip(before, after, strict=True) if a != b))


def _shorten_clause(sentence: str) -> str:
    text: str = _PREFIX.sub("", sentence)
    text = _canonical_phrases(text)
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


def _reduce_wording(original: str) -> str:
    if "\n" in original or "|" in original or "\ue000" in original:
        return original
    quoted: list[str] = _QUOTED.findall(original)
    plain: str = _QUOTED.sub("\ue000", original)
    compressed: str = " ".join(
        _shorten_clause(sentence) for sentence in re.split(r"(?<=[.!?]) ", plain)
    )
    literals: list[str] = [*quoted, ""]
    return "".join(
        clause + literal
        for clause, literal in zip(compressed.split("\ue000"), literals, strict=True)
    ).strip()


def concise_wording(original: str) -> str | None:
    candidate: str = _reduce_wording(original)
    if not candidate or len(candidate) >= len(original) or changed_conditions(original, candidate):
        return None
    return candidate


def _proposal_words(text: str) -> list[str]:
    # A quantity can be written with a dash, e.g. "Срок — 5 дней".
    # Keep the action in statements like "Оператор составляет 5 отчётов".
    reduced: str = re.sub(
        r"\b((?:срок|размер|время|период|объём|объем|количество)(?: \w+){0,4})"
        r" составляет (?=\d)",
        r"\1 ",
        _reduce_wording(text).casefold(),
    )
    # A moved comma can attach the same prohibition to a different action.
    return re.findall(r"\w+|[,;.!?](?=\s+\w)", reduced)


def changed_proposal_words(original: str, proposed: str) -> list[str]:
    # A language model can retain all technical anchors while replacing an
    # action or dropping an entire unnumbered sentence. Allow only explainable
    # reductions here. An architect may deliberately rephrase a manual edit.
    return _differences(_proposal_words(original), _proposal_words(proposed))

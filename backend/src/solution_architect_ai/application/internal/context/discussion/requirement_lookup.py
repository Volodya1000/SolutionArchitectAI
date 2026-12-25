"""Check explicit lookups against the sources retained for this turn only."""

import re
from typing import Final

from solution_architect_ai.application.internal.validation.requirement_mentions import MENTION
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)

_URL: Final[re.Pattern[str]] = re.compile(r"https?://[^\s)]+", re.IGNORECASE)
_REQUEST: Final[re.Pattern[str]] = re.compile(
    r"\b(?:покажи|объясни|сравни|найди|расскажи|приведи|процитируй|ссылк[ауи]|цитат[ауы]"
    r"|что|како[йе]|где|требует|explain|show|cite|find|what|compare)\b",
    re.IGNORECASE,
)
_MAX_DISPLAYED: Final[int] = 8


def _requested(question: str) -> list[str]:
    # A catalog key, internal r0 alias or draft paragraph is not a lookup.
    text: str = _URL.sub("", question).strip()
    if "?" not in text and not _REQUEST.search(text) and not MENTION.fullmatch(text):
        return []
    return list(
        dict.fromkeys(
            "R-" + match["number"]
            for match in MENTION.finditer(text)
            if match["dash"] and len(match["number"]) <= 5
        )
    )


def _sources(discussion: PreparedDiscussion | None) -> dict[str, set[str]]:
    if discussion is None:
        return {}
    # A pinned analysis can include both its register entry and the source
    # fragment it cites. Prefer the scoped register over adjacent fragments.
    fragments: dict[str, set[str]] = {}
    requirements: dict[str, set[str]] = {}
    alias: str
    code: str
    for alias, code in discussion.requirement_codes.items():
        target: str = discussion.references.get(alias, "")
        if target.startswith("/requirements?run="):
            requirements.setdefault(code, set()).add(target)
        elif target.startswith("/documents?version="):
            fragments.setdefault(code, set()).add(target)
    return fragments | requirements


def _register(sources: dict[str, set[str]]) -> str:
    runs: set[str] = {
        target.partition("&requirement=")[0]
        for targets in sources.values()
        for target in targets
        if target.startswith("/requirements?run=")
    }
    return next(iter(runs)) if len(runs) == 1 else "/requirements"


def lookup_notice(question: str, discussion: PreparedDiscussion | None) -> str | None:
    """An absent or ambiguous number cannot ground a claim, even if mentioned in history."""
    requested: list[str] = _requested(question)
    if not requested:
        return None
    sources: dict[str, set[str]] = _sources(discussion)
    missing: list[str] = [code for code in requested if code not in sources]
    ambiguous: list[str] = [code for code in requested if len(sources.get(code, ())) > 1]
    if not missing and not ambiguous:
        return None
    paragraphs: list[str] = ["**Проверка источников**"]
    if missing:
        labels: str = ", ".join(missing[:_MAX_DISPLAYED])
        paragraphs.append(
            f"Источники этого обсуждения не подтверждают **{labels}**. "
            "Нет основания приводить цитату или ссылку."
        )
    if ambiguous:
        duplicates: str = ", ".join(ambiguous[:_MAX_DISPLAYED])
        paragraphs.append(
            f"Для **{duplicates}** найдено несколько источников. Откройте нужную строку реестра."
        )
    confirmed: list[str] = [
        f"[{code}]({next(iter(sources[code]))})"
        for code in requested[:_MAX_DISPLAYED]
        if len(sources.get(code, ())) == 1
    ]
    if confirmed:
        paragraphs.append("Можно сверить " + ", ".join(confirmed) + ".")
    paragraphs.append(
        f"[Открыть реестр требований]({_register(sources)}) и проверить версию BRD. "
        "Проверка выполнена без обращения к модели."
    )
    return "\n\n".join(paragraphs)

"""Resolve visible requirement numbers against this call's authorized reference map."""

import re
from collections.abc import Mapping
from typing import Final

from solution_architect_ai.application.internal.validation.requirement_mentions import (
    MENTION,
    NUMBER_DASH,
)

_ALIAS: Final[re.Pattern[str]] = re.compile(r"r[0-9]+", re.IGNORECASE)
_VISIBLE: Final[re.Pattern[str]] = re.compile(
    rf"(?P<bracket>\[)?(?P<ref>ref:)?{MENTION.pattern}(?(bracket)\])", re.IGNORECASE
)
# No part of a possible number may reach durable chat history until its
# delimiter arrives. Keep short alias prefixes too, including a split 'ref:'.
_UNFINISHED: Final[re.Pattern[str]] = re.compile(
    r"(?<!\w)(?:_{1,2}|re(?:f:?)?|(?:ref:)?_{0,2}r"
    rf"(?:[^\S\r\n]*|(?:{NUMBER_DASH})?[0-9]*_{{0,2}}))\Z",
    re.IGNORECASE,
)


def mention_boundary(text: str) -> int:
    unfinished: re.Match[str] | None = _UNFINISHED.search(text)
    return unfinished.start() if unfinished else len(text)


def _technical(match: re.Match[str]) -> bool:
    return bool(match["ref"] or (not match["dash"] and match["code"].startswith("r")))


class RequirementCitations:
    def __init__(self, references: Mapping[str, str], codes: Mapping[str, str]) -> None:
        self.targets: dict[str, str] = {
            alias: url for alias, url in references.items() if _ALIAS.fullmatch(alias)
        }
        self.codes: dict[str, str] = {
            alias: code
            for alias, code in codes.items()
            if alias in self.targets or references.get(alias, "").startswith("/documents?version=")
        }
        self.alias_by_url: dict[str, str] = {url: alias for alias, url in self.targets.items()}
        self.known: set[str] = set(self.codes.values())
        self.unconfirmed: bool = False

    def reject(self, token: re.Match[str] | None = None) -> str:
        self.unconfirmed = True
        if token and token.start() and token.string[token.start() - 1] in '«“„"':
            return "ссылка не подтверждена"
        return "«ссылка не подтверждена»"

    def notice(self) -> str:
        if not self.unconfirmed:
            return ""
        register: str = next(
            (url.partition("&requirement=")[0] for url in self.targets.values()), "/requirements"
        )
        return (
            "\n\n> **Проверьте ссылки на требования.** Контекст чата не подтверждает номер "
            "или адрес требования. Такая ссылка скрыта. "
            f"[Сверить требования]({register})"
        )

    def _matches(self, token: re.Match[str], alias: str) -> bool:
        if _technical(token):
            return not token["dash"] and alias == "r" + token["number"]
        return self.codes.get(alias) == "R-" + token["number"]

    def label(self, text: str, target: str) -> str | None:
        """Reject a forged or mismatched label even when the target itself exists."""
        alias: str = self.alias_by_url.get(target, target.removeprefix("ref:"))
        if (
            re.match(rf"ref:r(?:{NUMBER_DASH}|\d)", target, re.IGNORECASE)
            and alias not in self.targets
        ):
            return None
        if target.startswith("/requirements?") and target not in self.alias_by_url:
            return None
        if not all(self._matches(token, alias) for token in _VISIBLE.finditer(text)):
            return None
        return _VISIBLE.sub(self.codes.get(alias, "требование"), text)

    def _render(self, token: re.Match[str]) -> str:
        if not _technical(token):
            return token[0] if "R-" + token["number"] in self.known else self.reject(token)
        alias: str = "r" + token["number"]
        if token["dash"] or alias not in self.targets:
            return self.reject(token)
        label: str = self.codes.get(alias, "требование")
        return f"[{label}]({self.targets[alias]})"

    def plain(self, text: str, prefix: str = "") -> str:
        # The left boundary may belong to the preceding chunk (e.g. FR-10).
        value: str = prefix + text
        cursor: int = len(prefix)
        chunks: list[str] = []
        match: re.Match[str]
        for match in _VISIBLE.finditer(value, cursor):
            chunks.extend((value[cursor : match.start()], self._render(match)))
            cursor = match.end()
        return "".join(chunks) + value[cursor:]

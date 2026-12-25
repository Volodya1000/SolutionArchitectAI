import re
from collections.abc import Mapping
from typing import Final

from solution_architect_ai.application.internal.context.discussion.requirement_citations import (
    RequirementCitations,
    mention_boundary,
)

_REFERENCE: Final[re.Pattern[str]] = re.compile(r"\[([^\[\]\n]*)\]\(([^)]*)\)")
_URL: Final[re.Pattern[str]] = re.compile(
    r"https?://[^\s<>()`]+|/(?:documents|requirements)\?[^\s<>()`]+"
)
_URL_PREFIXES: Final[tuple[str, ...]] = ("http://", "https://", "/documents?", "/requirements?")
_LINK_OR_URL: Final[re.Pattern[str]] = re.compile(rf"{_REFERENCE.pattern}|(?P<url>{_URL.pattern})")
_MAX_PENDING: Final[int] = 8192


def _link_boundary(text: str) -> int:
    opening: int = text.rfind("[")
    if opening == -1:
        return len(text)
    closing: int = text.find("]", opening)
    if closing < 0 or closing == len(text) - 1:
        return opening
    if text[closing + 1] == "(" and ")" not in text[closing + 2 :]:
        return opening
    return len(text)


class DiscussionCitationStream:
    def __init__(
        self,
        references: Mapping[str, str] | None,
        *,
        requirement_codes: Mapping[str, str] | None = None,
    ) -> None:
        self.references: Mapping[str, str] | None = references
        self.pending: str = ""
        self._prefix: str = ""
        self._requirements: RequirementCitations = RequirementCitations(
            references or {}, requirement_codes or {}
        )

    def replace(self, match: re.Match[str]) -> str:
        label: str | None = self._requirements.label(match[1], match[2])
        if label is None:
            return self._requirements.reject(match)
        if self.references is None:
            return match[0]
        if match[2] in self._requirements.alias_by_url:
            return f"[{label}]({match[2]})"
        target: str | None = (
            self.references.get(match[2][4:]) if match[2].startswith("ref:") else None
        )
        return f"[{label}]({target})" if target else label

    def _checked_text(self, text: str) -> str:
        segments: list[str] = []
        cursor: int = 0
        prefix: str = self._prefix
        link: re.Match[str]
        # A URL may legitimately contain a path like /r1. Resolve aliases in
        # prose and link labels only. The URL policy runs on the result below.
        for link in _LINK_OR_URL.finditer(text):
            segments.append(self._requirements.plain(text[cursor : link.start()], prefix))
            segments.append(link[0] if link["url"] else self.replace(link))
            prefix = ""
            cursor = link.end()
        segments.append(self._requirements.plain(text[cursor:], prefix))
        self._prefix = (self._prefix + text)[-2:]
        return "".join(segments)

    def feed(self, text: str, *, final: bool = False) -> str:
        self.pending += text
        boundary: int = self.ready_boundary(final=final)
        ready: str = self.pending[:boundary]
        self.pending = self.pending[boundary:]
        if len(self.pending) > _MAX_PENDING:
            # An unfinished model token must not hold the response indefinitely or
            # later join emitted text into an unchecked link.
            self.pending = ""
            ready += " Слишком длинная ссылка пропущена. "
        checked: str = self._checked_text(ready)
        checked = _URL.sub(self.neutralize_url, checked)
        if final:
            checked += self._requirements.notice()
        return checked

    def ready_boundary(self, *, final: bool) -> int:
        if final:
            return len(self.pending)
        boundary: int = min(_link_boundary(self.pending), mention_boundary(self.pending))
        match: re.Match[str]
        for match in _URL.finditer(self.pending):
            if match.end() == len(self.pending):
                boundary = min(boundary, match.start())
        prefix: str
        length: int
        for prefix in _URL_PREFIXES:
            for length in range(1, len(prefix) + 1):
                if self.pending.endswith(prefix[:length]):
                    boundary = min(boundary, len(self.pending) - length)
        return boundary

    def neutralize_url(self, match: re.Match[str]) -> str:
        target: str = match[0]
        if self.references is not None and target in self.references.values():
            return target
        if target.startswith("/requirements?") and "requirement=" in target:
            return self._requirements.reject()
        return target if self.references is None else f"`{target}`"

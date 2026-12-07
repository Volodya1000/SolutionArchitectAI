"""Synthetic controls for title calls; never part of the application provider."""

import re
from threading import Event, Lock
from typing import Final


def title_request(body: dict[str, object]) -> bool:
    response: object = body.get("response_format")
    if not isinstance(response, dict):
        return False
    schema: object = response.get("json_schema")
    return isinstance(schema, dict) and schema.get("name") == "ChatTitle"


def title_answer(prompt: str) -> dict[str, str]:
    if "[title:empty]" in prompt:
        return {"title": ""}
    if "[title:markdown]" in prompt:
        return {"title": "# **Markdown**"}
    if "[title:multiline]" in prompt:
        return {"title": "First\nSecond"}
    if "[title:long]" in prompt:
        return {"title": "Q" * 100}
    if "[title:english]" in prompt:
        return {"title": "Payment service boundaries"}
    return {"title": "Границы платёжного сервиса"}


class TitleControls:
    def __init__(self) -> None:
        self.lock: Lock = Lock()
        self.requests: list[dict[str, object]] = []
        self.releases: dict[str, Event] = {}

    def record_and_wait(self, body: dict[str, object], prompt: str) -> None:
        match: re.Match[str] | None = re.search(r"\[title:hold:([a-z0-9-]+)\]", prompt)
        release: Event | None = None
        with self.lock:
            self.requests.append(body)
            if match is not None:
                release = self.releases.setdefault(match[1], Event())
        if release is not None:
            release.wait(8)

    def release(self, token: str) -> None:
        with self.lock:
            self.releases.setdefault(token, Event()).set()

    def snapshot(self) -> list[dict[str, object]]:
        with self.lock:
            return list(self.requests)


TITLE_CONTROLS: Final[TitleControls] = TitleControls()

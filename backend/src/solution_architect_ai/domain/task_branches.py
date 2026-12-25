"""Names are generated locally. The complete task UUID remains the ownership boundary."""

import re
from typing import Final
from uuid import UUID

TASK_BRANCH_PATTERN: Final[str] = (
    r"^refs/heads/task/(?:[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?-)?"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)
_TRANSLITERATION: Final[dict[str, str]] = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
        (
            "a",
            "b",
            "v",
            "g",
            "d",
            "e",
            "yo",
            "zh",
            "z",
            "i",
            "y",
            "k",
            "l",
            "m",
            "n",
            "o",
            "p",
            "r",
            "s",
            "t",
            "u",
            "f",
            "kh",
            "ts",
            "ch",
            "sh",
            "shch",
            "",
            "y",
            "",
            "e",
            "yu",
            "ya",
        ),
        strict=True,
    )
)


def task_branch_ref(task_id: UUID, title: str) -> str:
    transliterated: str = "".join(_TRANSLITERATION.get(char, char) for char in title.lower())
    slug: str = re.sub("[^a-z0-9]+", "-", transliterated).strip("-")[:48].rstrip("-")
    return f"refs/heads/task/{slug or 'architecture'}-{task_id}"


def task_branch_owner(reference: str) -> UUID | None:
    if re.fullmatch(TASK_BRANCH_PATTERN, reference) is None:
        return None
    return UUID(reference[-36:])

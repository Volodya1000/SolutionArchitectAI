import gzip
import json
from pathlib import Path
from typing import Final

from pydantic import TypeAdapter

ROOT: Final = Path(__file__).parents[2] / "docs/technical/evidence/prompt-architecture"


def narrow_answer(number: int) -> str:
    return received("narrow", number)


def outcome_response(number: int) -> str:
    return received("outcomes", number)


def received(series: str, number: int) -> str:
    return TypeAdapter(str).validate_python(
        next(
            event["text"]
            for event in json.loads(gzip.decompress((ROOT / f"{series}.json.gz").read_bytes()))[
                "events"
            ]
            if event["event"] == "receive" and event["id"] == number
        )
    )

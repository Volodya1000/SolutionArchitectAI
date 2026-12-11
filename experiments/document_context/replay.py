"""Verify committed evidence offline. No parser, OCR weights or model endpoint is used."""

import gzip
import json
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Final

from pydantic import BaseModel, TypeAdapter

from experiments.document_context.practical_replay import verify_practical_recording
from experiments.document_context.score import IndexEntry, Judgment, score_entry

ROOT: Final[Path] = Path(__file__).parent


class FrozenCorpus(BaseModel):
    sources: dict[str, str]


class ArchiveManifest(BaseModel):
    archive_sha256: str
    additional_sources: dict[str, str]


def verify_sources(manifest: ArchiveManifest) -> None:
    for filename, expected in manifest.additional_sources.items():
        if sha256((ROOT / "corpus" / filename).read_bytes()).hexdigest() != expected:
            raise ValueError("Additional frozen source changed")
    frozen: FrozenCorpus = FrozenCorpus.model_validate_json(
        (ROOT / "corpus/gold.json").read_bytes()
    )
    for filename, expected in frozen.sources.items():
        source: Path = ROOT / "corpus" / filename
        if not source.exists():
            source = source.with_name(filename + ".source")
        if sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError("Frozen source changed: " + filename)


def main() -> None:
    manifest: ArchiveManifest = ArchiveManifest.model_validate_json(
        (ROOT / "results/manifest.json").read_bytes()
    )
    archive: Path = ROOT / "results/recordings.json.gz"
    if sha256(archive.read_bytes()).hexdigest() != manifest.archive_sha256:
        raise ValueError("Evidence archive hash differs from manifest")
    verify_sources(manifest)
    with gzip.open(ROOT / "results/recordings.json.gz", "rb") as stream:
        payload: bytes = stream.read(32_000_001)
    if len(payload) > 32_000_000:
        raise ValueError("Evidence archive exceeds its replay limit")
    files: dict[str, object] = TypeAdapter(dict[str, object]).validate_json(payload)
    with TemporaryDirectory(prefix="saa-context-replay-") as temporary:
        directory: Path = Path(temporary)
        for filename, value in files.items():
            destination: Path = (directory / filename).resolve()
            if not destination.is_relative_to(directory) or destination.suffix != ".json":
                raise ValueError("Unsafe evidence archive path")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps(value, ensure_ascii=False))
        entries: list[IndexEntry] = TypeAdapter(list[IndexEntry]).validate_json(
            (directory / "live/index.json").read_bytes()
        )
        judgments: dict[str, dict[str, Judgment]] = TypeAdapter(
            dict[str, dict[str, Judgment]]
        ).validate_json((directory / "judgments.json").read_bytes())
        actual: list[dict[str, object]] = [
            score_entry(entry, directory / "live", judgments, directory / "plans")
            for entry in entries
        ]
        expected_quality: object = json.loads((ROOT / "results/quality.json").read_text())
        if actual != expected_quality:
            raise ValueError("Replayed evidence differs from the committed measurements")
    verify_practical_recording()
    sys.stdout.write(
        f"Offline evidence replay passed: {len(entries)} plans, 2 project documents.\n"
    )


if __name__ == "__main__":
    main()

"""Create diagnostic copies without changing the frozen B/C inputs."""

import argparse
import hashlib
import json
from pathlib import Path

from docx import Document


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".build/p04/variants"))
    arguments: argparse.Namespace = parser.parse_args()
    arguments.output.mkdir(parents=True, exist_ok=True)
    original_b: Path = Path("docs/technical/pilot/inputs/rooms.md")
    original_c: Path = Path("docs/technical/pilot/inputs/equipment.docx")
    data: bytes = original_b.read_bytes()
    old: bytes = "2 секунды".encode()
    new: bytes = "3 секунды".encode()
    assert data.count(old) == 1
    changed: bytes = data.replace(old, new)
    assert sum(left != right for left, right in zip(data, changed, strict=True)) == 1
    destination_b: Path = arguments.output / "rooms-3s.md"
    destination_b.write_bytes(changed)
    document = Document(original_c)
    footer: str = "Требование: выданное оборудование учитывается в ежедневной сверке склада."
    document.sections[0].footer.paragraphs[0].text = footer
    destination_c: Path = arguments.output / "equipment-with-footer.docx"
    document.save(str(destination_c))
    manifest: dict[str, object] = {
        "B": {"original_sha256": hashlib.sha256(data).hexdigest(),
              "variant_sha256": hashlib.sha256(changed).hexdigest(), "changed_bytes": 1},
        "C": {"original_sha256": hashlib.sha256(original_c.read_bytes()).hexdigest(),
              "variant_sha256": hashlib.sha256(destination_c.read_bytes()).hexdigest(),
              "footer": footer},
    }
    (arguments.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()

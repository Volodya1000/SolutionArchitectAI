"""Public API check: explicit DOCX footer rejection and immutable safe replacement; no LLM."""

import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import httpx
from docx import Document
from docx.table import Table


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docx", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--origin", default="http://127.0.0.1:8010")
    arguments: argparse.Namespace = parser.parse_args()
    if arguments.output.exists():
        raise RuntimeError("Keep the previous result; choose a new output")
    source: bytes = arguments.docx.read_bytes()
    document = Document(arguments.docx)
    footer: str = "\n".join(item.text for section in document.sections for item in section.footer.paragraphs)
    assert footer.strip(), "This variant must have meaningful footer content"
    lines: list[str] = []
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            for index, row in enumerate(block.rows):
                lines.append("| " + " | ".join(cell.text.replace("|", "\\|").replace("\n", "<br>") for cell in row.cells) + " |")
                if index == 0:
                    lines.append("| " + " | ".join("---" for _ in row.cells) + " |")
            lines.append("")
        else:
            lines.extend([block.text, ""])
    replacement: bytes = ("\n".join(lines) + "\n## Колонтитул исходника\n\n" + footer + "\n").encode()
    with httpx.Client(base_url=arguments.origin, trust_env=False, timeout=30) as client:
        project = client.get("/api/projects").json()[0]["project_id"]
        created = client.post(f"/api/projects/{project}/tasks", json={"operation_id": str(uuid4()), "title": "P04 footer and safe replacement"})
        created.raise_for_status()
        task = created.json()
        api: str = f"/api/tasks/{task['task_id']}"
        uploaded = client.post(api + "/documents", params={"operation_id": str(uuid4()), "filename": arguments.docx.name}, content=source, headers={"content-type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"})
        uploaded.raise_for_status()
        first = uploaded.json()
        result: dict[str, object] = {"task": task, "task_api": api, "unsupported_version": first, "footer": footer, "llm_calls": 0}
        def save() -> None:
            arguments.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        save()
        rejected = client.get(f"{api}/document-versions/{first['version_id']}/parsed")
        result.update({"diagnostic_status": rejected.status_code, "diagnostic": rejected.json()})
        save()
        assert rejected.status_code == 422 and rejected.json() == {"code": "unsupported_document_content"}
        uploaded_replacement = client.post(f"{api}/documents/{first['file_id']}/versions", params={"operation_id": str(uuid4()), "filename": arguments.docx.stem + ".md"}, content=replacement, headers={"content-type": "text/markdown"})
        uploaded_replacement.raise_for_status()
        second = uploaded_replacement.json()
        parsed = client.get(f"{api}/document-versions/{second['version_id']}/parsed")
        parsed.raise_for_status()
        assert footer in parsed.json()["text"]
        retained = client.get(f"{api}/document-versions/{first['version_id']}/content")
        retained.raise_for_status()
        assert retained.content == source
        result.update({"replacement_version": second, "replacement_text": replacement.decode(), "replacement_parsed": parsed.json(), "historical_content_equal": True, "original_sha256": hashlib.sha256(source).hexdigest(), "versions": client.get(f"{api}/documents/{first['file_id']}/versions").json()})
        save()
        print(json.dumps({"diagnostic": rejected.json(), "historical_content_equal": True, "llm_calls": 0}))


if __name__ == "__main__":
    main()

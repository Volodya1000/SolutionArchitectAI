from email.message import Message
from typing import Literal
from urllib.parse import unquote

import pytest
from fastapi import Response

from solution_architect_ai.presentation.file_responses import (
    content_disposition,
    diagram_response,
    document_response,
    file_response,
)


@pytest.mark.parametrize("disposition", ["inline", "attachment"])
@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("report.pdf", "report.pdf"),
        ("Отчёт 東京 100%.pdf", "Отчёт 東京 100%.pdf"),
        ("dir/Отчёт.md", "Отчёт.md"),
        ("C:\\docs\\Отчёт.md", "Отчёт.md"),
        ('x";\r\nX-Injected: yes\x00.pdf', "x_;__X-Injected_ yes_.pdf"),
        ("a\u202eevil.pdf", "a_evil.pdf"),
        ("\ud800.pdf", "_.pdf"),
        ("...", "download"),
        ("", "download"),
    ],
)
def test_disposition_round_trips_safe_unicode_and_has_ascii_fallback(
    filename: str, expected: str, disposition: Literal["inline", "attachment"]
) -> None:
    value: str = content_disposition(filename, disposition)
    message: Message = Message()
    message["Content-Disposition"] = value

    assert value.isascii()
    assert all(control not in value for control in ("\r", "\n", "\x00"))
    assert message.get_content_disposition() == disposition
    assert unquote(value.split("filename*=UTF-8''", 1)[1]) == expected
    assert message.get_filename() is not None
    assert value.count('filename="') == 1
    assert value.count('"') == 2


@pytest.mark.parametrize("download", [False, True])
@pytest.mark.parametrize("file_format", ["svg", "puml"])
def test_diagram_representation_selects_bytes_mime_and_browser_protection(
    file_format: Literal["svg", "puml"], download: bool
) -> None:
    response: Response = diagram_response(
        "<svg>Отчёт</svg>",
        "@startuml\ntitle Отчёт\n@enduml",
        "view-123",
        file_format,
        download=download,
    )

    assert (
        response.body
        == (
            "<svg>Отчёт</svg>" if file_format == "svg" else "@startuml\ntitle Отчёт\n@enduml"
        ).encode()
    )
    assert response.headers["content-type"] == (
        "image/svg+xml" if file_format == "svg" else "text/plain; charset=utf-8"
    )
    assert response.headers["content-disposition"].startswith(
        "attachment;" if download else "inline;"
    )
    assert f'filename="view-123.{file_format}"' in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == (
        "default-src 'none'; style-src 'unsafe-inline'; sandbox"
        if file_format == "svg"
        else "default-src 'none'; sandbox"
    )
    assert "etag" not in response.headers


def test_document_etag_identifies_exact_bytes_and_does_not_enable_caching() -> None:
    original: Response = document_response(b"abc", "Документ.pdf", "application/pdf")
    repeated: Response = document_response(b"abc", "renamed.pdf", "application/pdf")
    changed: Response = document_response(b"abcd", "Документ.pdf", "application/pdf")

    assert original.headers["etag"] == (
        '"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"'
    )
    assert repeated.headers["etag"] == original.headers["etag"]
    assert changed.headers["etag"] != original.headers["etag"]
    assert original.headers["cache-control"] == "private, no-store"
    assert original.headers["content-type"] == "application/pdf"
    assert original.headers["content-disposition"].startswith("attachment;")
    assert original.headers["content-security-policy"] == "default-src 'none'; sandbox"


@pytest.mark.parametrize("mime", ["text/html", "image/svg+xml", "text/plain\r\nX-Evil: yes"])
def test_document_unknown_or_active_mime_is_downloaded_as_binary(mime: str) -> None:
    response: Response = document_response(b"<script>evil()</script>", "file.html", mime)

    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert "x-evil" not in response.headers


@pytest.mark.parametrize("mime", ["text/plain; charset=utf-8", "text/plain\r\nX-Evil: yes", "bad"])
def test_artifact_mime_cannot_inject_headers(mime: str) -> None:
    with pytest.raises(ValueError, match="MIME"):
        file_response(b"content", "file", mime)


def test_other_artifacts_use_safe_download_defaults() -> None:
    response: Response = file_response(b"archive", "artifact.zip", "application/zip")

    assert response.body == b"archive"
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["content-security-policy"] == "default-src 'none'; sandbox"

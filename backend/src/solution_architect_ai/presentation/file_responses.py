"""File transport and its OpenAPI contract. Inputs are authorized service results.

SVG must already have passed the renderer's allowlist sanitizer. CSP is an
independent browser barrier, including when an inline URL is opened directly.
"""

import re
import unicodedata
from hashlib import sha256
from typing import Final, Literal
from urllib.parse import quote

from fastapi import Response

from solution_architect_ai.presentation.response_policy import (
    API_RESPONSE_HEADERS,
    PRIVATE_NO_STORE,
)

SVG_MEDIA_TYPE: Final[str] = "image/svg+xml"
PLANTUML_MEDIA_TYPE: Final[str] = "text/plain"
HTML_MEDIA_TYPE: Final[str] = "text/html"
DOCUMENT_MEDIA_TYPES: Final[tuple[str, ...]] = (
    "text/plain",
    "text/markdown",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/octet-stream",
)
FILE_CSP: Final[str] = "default-src 'none'; sandbox"
SVG_CSP: Final[str] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"


def content_disposition(filename: str, disposition: Literal["inline", "attachment"]) -> str:
    # Discard directory components on both POSIX and Windows. Controls (including
    # bidi overrides), quotes and platform-reserved characters cannot reach headers.
    basename: str = unicodedata.normalize("NFC", filename.replace("\\", "/").rsplit("/", 1)[-1])
    cleaned: str = (
        "".join(
            "_" if unicodedata.category(char).startswith("C") or char in '<>:"|?*' else char
            for char in basename
        ).strip(" .")[:255]
        or "download"
    )
    fallback: str = re.sub(r"[^a-zA-Z0-9._-]", "_", cleaned)
    return f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{quote(cleaned, safe='')}"


def file_response(
    content: bytes | str,
    filename: str,
    media_type: str = "application/octet-stream",
    *,
    disposition: Literal["inline", "attachment"] = "attachment",
    etag: bool = False,
) -> Response:
    # Accept bare MIME tokens only: metadata cannot inject parameters or headers.
    if re.fullmatch(r"[a-zA-Z0-9!#$&^_.+-]+/[a-zA-Z0-9!#$&^_.+-]+", media_type) is None:
        raise ValueError("Expected a bare MIME type")
    media_type = media_type.lower()
    data: bytes = content.encode("utf-8") if isinstance(content, str) else content
    headers: dict[str, str] = {
        "Content-Disposition": content_disposition(filename, disposition),
        "Content-Security-Policy": SVG_CSP if media_type == SVG_MEDIA_TYPE else FILE_CSP,
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": PRIVATE_NO_STORE,
    }
    if etag:
        # Hash the actual representation; never interpolate untrusted metadata.
        # no-store deliberately does not enable conditional GET or 304 responses.
        headers["ETag"] = f'"{sha256(data).hexdigest()}"'
    return Response(content=data, media_type=media_type, headers=headers)


def document_response(content: bytes, filename: str, media_type: str) -> Response:
    return file_response(
        content,
        filename,
        media_type if media_type in DOCUMENT_MEDIA_TYPES else "application/octet-stream",
        etag=True,
    )


def diagram_response(
    svg: bytes | str,
    puml: str,
    filename: str,
    file_format: Literal["svg", "puml"],
    *,
    download: bool = False,
) -> Response:
    return file_response(
        svg if file_format == "svg" else puml,
        f"{filename}.{file_format}",
        SVG_MEDIA_TYPE if file_format == "svg" else PLANTUML_MEDIA_TYPE,
        disposition="attachment" if download else "inline",
    )


def file_response_spec(media_types: tuple[str, ...], *, etag: bool = False) -> dict[str, object]:
    headers: dict[str, object] = {
        **API_RESPONSE_HEADERS,
        "Content-Disposition": {
            "description": "inline or attachment; ASCII filename and RFC 8187 UTF-8 filename*",
            "schema": {"type": "string"},
        },
        "Content-Security-Policy": {
            "description": "Sandboxed files; SVG additionally permits sanitized inline styles",
            "schema": {"type": "string", "enum": [FILE_CSP, SVG_CSP]},
        },
    }
    if etag:
        headers["ETag"] = {
            "description": "Quoted SHA-256 of the exact response bytes; caching remains disabled",
            "schema": {"type": "string"},
        }
    return {
        "content": {
            mime: {"schema": {"type": "string", "format": "binary"}} for mime in media_types
        },
        "headers": headers,
    }


DIAGRAM_FILE_SPEC: Final[dict[str, object]] = file_response_spec(
    (SVG_MEDIA_TYPE, PLANTUML_MEDIA_TYPE)
)
DOCUMENT_FILE_SPEC: Final[dict[str, object]] = file_response_spec(DOCUMENT_MEDIA_TYPES, etag=True)

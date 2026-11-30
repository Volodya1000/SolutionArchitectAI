import hashlib
import io
import platform
import tarfile
from pathlib import Path
from unittest.mock import Mock

import pytest

from tools import install_quality_tools


def test_cached_archives_are_authenticated_and_binary_tampering_is_repaired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(install_quality_tools, "__file__", str(tmp_path / "tools/install.py"))
    payload: bytes = b"official pinned executable"
    stream: io.BytesIO = io.BytesIO()
    package: tarfile.TarFile
    with tarfile.open(fileobj=stream, mode="w:gz") as package:
        member: tarfile.TarInfo = tarfile.TarInfo("actionlint")
        member.size = len(payload)
        package.addfile(member, io.BytesIO(payload))
    archive: bytes = stream.getvalue()
    monkeypatch.setattr(
        install_quality_tools,
        "RELEASES",
        {
            "actionlint": (
                "test/actionlint",
                "v1",
                {
                    platform.system(): ("actionlint.tar.gz", hashlib.sha256(archive).hexdigest()),
                },
            ),
        },
    )
    download: Mock = Mock(side_effect=lambda *_args, **_kwargs: io.BytesIO(archive))
    monkeypatch.setattr(install_quality_tools.urllib.request, "urlopen", download)
    binary: Path = install_quality_tools.install("actionlint")
    assert binary.read_bytes() == payload
    assert download.call_count == 1
    binary.write_bytes(b"tampered executable")
    assert install_quality_tools.install("actionlint").read_bytes() == payload
    assert download.call_count == 1
    (binary.parent / "actionlint.tar.gz").write_bytes(b"tampered archive")
    assert install_quality_tools.install("actionlint").read_bytes() == payload
    assert download.call_count == 2

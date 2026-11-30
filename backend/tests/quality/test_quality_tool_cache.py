import hashlib
import json
import platform
from pathlib import Path
from unittest.mock import Mock

import pytest

from tools import install_quality_tools


def test_verified_tool_cache_avoids_download_and_detects_corruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(install_quality_tools, "__file__", str(tmp_path / "tools/install.py"))
    binary: Path = (
        tmp_path
        / ".build/quality-tools/actionlint"
        / ("actionlint.exe" if platform.system() == "Windows" else "actionlint")
    )
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"verified pinned executable")
    archive_digest: str = install_quality_tools.RELEASES["actionlint"][2][platform.system()][1]
    stamp: Path = binary.parent / "verified.json"
    stamp.write_text(
        json.dumps(
            {
                "archive_sha256": archive_digest,
                "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            }
        ),
        encoding="utf-8",
    )
    download: Mock = Mock(side_effect=OSError("network deliberately unavailable"))
    monkeypatch.setattr(install_quality_tools.urllib.request, "urlopen", download)
    assert install_quality_tools.install("actionlint") == binary
    download.assert_not_called()
    binary.write_bytes(b"corrupted executable")
    with pytest.raises(OSError, match="unavailable"):
        install_quality_tools.install("actionlint")
    assert download.call_count == 1


def test_cached_binary_from_another_pinned_archive_is_rejected(tmp_path: Path) -> None:
    binary: Path = tmp_path / "tool"
    binary.write_bytes(b"executable")
    stamp: Path = tmp_path / "verified.json"
    stamp.write_text(
        json.dumps(
            {
                "archive_sha256": "old",
                "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            }
        ),
        encoding="utf-8",
    )
    assert not install_quality_tools.verified_binary(binary, stamp, "new")

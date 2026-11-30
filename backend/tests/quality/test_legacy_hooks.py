import os
import shlex
import shutil
import subprocess  # nosec B404
from pathlib import Path

import pytest

from tools.remove_legacy_hooks import HOOK_TEMPLATE, remove_hooks


def git(root: Path, *arguments: str) -> str:
    executable: str | None = shutil.which("git")
    assert executable is not None
    return subprocess.run(  # nosec B603
        [executable, "-C", str(root), *arguments],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout.strip()


@pytest.fixture(name="repository")
def repository_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    tmp_path = tmp_path / "checkout with spaces"
    tmp_path.mkdir()
    git(tmp_path, "init")
    git(
        tmp_path,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.test",
        "commit",
        "--allow-empty",
        "-m",
        "initial",
    )
    return tmp_path


def test_worktree_migration_previews_shared_hooks_and_restores_foreign_backup(
    repository: Path, tmp_path: Path
) -> None:
    linked: Path = tmp_path / "linked"
    git(repository, "worktree", "add", "-b", "linked", str(linked))
    hook: Path = repository / ".git/hooks/pre-push"
    hook.write_text(
        HOOK_TEMPLATE.format(
            python=shlex.quote(str(repository / "backend/.venv" / launcher())), hook="pre-push"
        ),
        encoding="utf-8",
    )
    backup: Path = hook.with_name("pre-push.legacy")
    backup.write_bytes(b"#!/bin/sh\necho user hook\n")
    assert remove_hooks(linked) == [hook]
    assert hook.exists()
    assert backup.exists()
    assert remove_hooks(linked, apply=True) == [hook]
    assert hook.read_bytes() == b"#!/bin/sh\necho user hook\n"
    assert not backup.exists()
    assert not remove_hooks(linked, apply=True)


@pytest.mark.parametrize("alteration", ["foreign-venv", "custom-body", "symlink"])
def test_migration_preserves_unowned_hooks(repository: Path, alteration: str) -> None:
    hook: Path = repository / ".git/hooks/pre-commit"
    python: Path = repository / "backend/.venv" / launcher()
    if alteration == "foreign-venv":
        python = repository / "other/.venv/bin/python"
    contents: str = HOOK_TEMPLATE.format(python=shlex.quote(str(python)), hook="pre-commit")
    if alteration == "custom-body":
        contents += "echo custom\n"
    if alteration == "symlink":
        target: Path = repository / "user-hook"
        target.write_text(contents, encoding="utf-8")
        hook.symlink_to(target)
    else:
        hook.write_text(contents, encoding="utf-8")
    assert not remove_hooks(repository, apply=True)
    assert hook.read_text(encoding="utf-8") == contents


def test_configured_hooks_path_is_never_changed(repository: Path) -> None:
    git(repository, "config", "core.hooksPath", "custom-hooks")
    with pytest.raises(RuntimeError, match="hooksPath"):
        remove_hooks(repository, apply=True)
    assert git(repository, "config", "--get", "core.hooksPath") == "custom-hooks"


def launcher() -> str:
    return "Scripts/python.exe" if os.name == "nt" else "bin/python"


def test_symlinked_shared_hooks_directory_is_left_untouched(repository: Path) -> None:
    hooks: Path = repository / ".git/hooks"
    external: Path = repository / "user-managed-hooks"
    hooks.rename(external)
    hooks.symlink_to(external, target_is_directory=True)
    with pytest.raises(RuntimeError, match="Symlinked hooks"):
        remove_hooks(repository, apply=True)
    assert hooks.is_symlink()
    assert external.is_dir()


def test_unexpected_backup_type_preserves_project_hook(repository: Path) -> None:
    hook: Path = repository / ".git/hooks/pre-push"
    hook.write_text(
        HOOK_TEMPLATE.format(
            python=shlex.quote(str(repository / "backend/.venv" / launcher())), hook="pre-push"
        ),
        encoding="utf-8",
    )
    original: bytes = hook.read_bytes()
    hook.with_name("pre-push.legacy").mkdir()
    with pytest.raises(RuntimeError, match="legacy hook directory"):
        remove_hooks(repository, apply=True)
    assert hook.read_bytes() == original

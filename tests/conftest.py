"""Shared pytest isolation fixtures and Git helpers (host-hook & HOME/USERPROFILE safe)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolate_env_and_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate HOME, USERPROFILE, and global Git config/hooks across all OSes."""
    isolated_home = tmp_path / "_isolated_home"
    isolated_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(isolated_home))
    monkeypatch.setenv("USERPROFILE", str(isolated_home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def run_git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run a git command isolated from host hooks and global config."""
    cmd = ["git", "-c", "core.hooksPath=", *args]
    if args and args[0] == "commit" and "--no-verify" not in args:
        cmd.append("--no-verify")
    return subprocess.run(cmd, cwd=repo, check=True, capture_output=True, text=True)


def init_git_repo(repo: Path, files: dict[str, str] | None = None, message: str = "init") -> None:
    """Initialize a clean git repo with local identity and optional initial commit."""
    run_git(repo, "init")
    run_git(repo, "config", "user.email", "test@example.com")
    run_git(repo, "config", "user.name", "Test")
    if files:
        for rel, content in files.items():
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
        run_git(repo, "add", *files.keys())
        run_git(repo, "commit", "-m", message)

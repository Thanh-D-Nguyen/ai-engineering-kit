"""Pack-agnostic file-pointer context contracts and filesystem enumeration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from aek.core.glob import to_posix_rel

_IGNORED_SEGMENTS = frozenset(
    {".aek", ".git", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
)

SKIP_WALK_DIRS = frozenset(
    {
        ".git",
        ".aek",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "node_modules",
        ".venv",
        "venv",
        "build",
        "dist",
        "target",
    }
)


@dataclass(frozen=True)
class ContextPointer:
    """A bounded pointer to a relevant repository file (never inline contents)."""

    path: str
    reason: str
    size_bytes: int

    def to_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "reason": self.reason,
            "size_bytes": self.size_bytes,
        }


@dataclass(frozen=True)
class ContextHints:
    """Discovery inputs passed to a ContextProvider."""

    target_files: list[str]
    max_pointer_files: int = 12
    ignore_paths: list[str] = ()  # type: ignore[assignment]
    base_commit: str | None = None


class ContextProvider(Protocol):
    """Minimal 1-method ContextProvider protocol."""

    name: str

    def discover(self, repo_root: Path, hints: ContextHints) -> list[ContextPointer]:
        """Return bounded file pointers relevant to the current task."""


def is_internal_path(rel_path: str) -> bool:
    """Return True if ``rel_path`` falls inside AEK/Git/cache internal directories."""
    parts = rel_path.split("/")
    if any(part in _IGNORED_SEGMENTS for part in parts):
        return True
    return rel_path.endswith(".pyc")


def walk_repo_files(
    repo_root: Path,
    *,
    skip_dirs: frozenset[str] = SKIP_WALK_DIRS,
) -> list[str]:
    """Enumerate sorted POSIX-relative non-ignored files under ``repo_root``."""
    root = repo_root.resolve()
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in skip_dirs)
        for name in sorted(filenames):
            full = Path(dirpath) / name
            files.append(to_posix_rel(full, root))
    return files

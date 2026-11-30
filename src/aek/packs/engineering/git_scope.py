"""Git scope inspection and default Filesystem + Git context provider for engineering tasks."""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

from aek.core.context import ContextHints, ContextPointer, is_internal_path
from aek.core.glob import match_any_glob, to_posix_rel

MANIFEST_CANDIDATES = (
    "pyproject.toml",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "Makefile",
    "setup.py",
    "setup.cfg",
    "AGENTS.md",
)

_COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


def _run_git(repo_root: Path, args: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def is_git_repo(repo_root: Path) -> bool:
    """Return True if ``repo_root`` is inside a Git working tree."""
    res = _run_git(repo_root, ["rev-parse", "--is-inside-work-tree"])
    return bool(res and res.returncode == 0 and res.stdout.strip() == "true")


def get_git_head(repo_root: Path) -> str:
    """Return the current HEAD commit SHA, or ``UNCOMMITTED`` if none exists."""
    res = _run_git(repo_root, ["rev-parse", "HEAD"])
    if res and res.returncode == 0:
        sha = res.stdout.strip()
        if 7 <= len(sha) <= 40:
            return sha
    return "UNCOMMITTED"


def get_git_diff_digest(repo_root: Path) -> str:
    """Return a SHA-256 digest of staged and unstaged git diffs (excluding ``.aek``)."""
    if not is_git_repo(repo_root):
        return hashlib.sha256(b"NOT_A_GIT_REPO").hexdigest()

    def _diff_bytes(args: list[str]) -> bytes:
        try:
            res = subprocess.run(
                ["git", *args],
                cwd=str(repo_root),
                capture_output=True,
                text=False,
                timeout=10,
                check=False,
            )
            return res.stdout if res.returncode in (0, 1) else b""
        except (OSError, subprocess.SubprocessError):
            return b""

    staged = _diff_bytes(["diff", "--cached", "--no-ext-diff", "--", ".", ":(exclude).aek"])
    unstaged = _diff_bytes(["diff", "--no-ext-diff", "--", ".", ":(exclude).aek"])
    return hashlib.sha256(b"STAGED\0" + staged + b"\0UNSTAGED\0" + unstaged).hexdigest()


def list_repo_files(repo_root: Path) -> list[str] | None:
    """List tracked + untracked non-ignored files via ``git ls-files``, or ``None`` outside Git."""
    root = repo_root.resolve()
    if not is_git_repo(root):
        return None
    try:
        res = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard", "-z"],
            cwd=str(root),
            capture_output=True,
            text=False,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None

    files: set[str] = set()
    for raw_entry in res.stdout.split(b"\x00"):
        if not raw_entry:
            continue
        rel = to_posix_rel(raw_entry.decode("utf-8", errors="replace"))
        if rel and not is_internal_path(rel):
            files.add(rel)
    return sorted(files)


def get_git_changed_files(repo_root: Path, base_commit: str | None = None) -> list[str]:
    """Return sorted POSIX paths of working-tree and optional ``base_commit..HEAD`` changes."""
    if not is_git_repo(repo_root):
        return []

    changed: set[str] = set()
    head = get_git_head(repo_root)
    has_head = head != "UNCOMMITTED"

    if has_head:
        queries: list[list[str]] = [
            ["diff", "--name-only", "HEAD"],
            ["diff", "--name-only", "--cached"],
            ["ls-files", "--others", "--exclude-standard"],
        ]
        if (
            base_commit
            and base_commit != "UNCOMMITTED"
            and base_commit != head
            and _COMMIT_SHA_RE.fullmatch(base_commit)
        ):
            queries.append(["diff", "--name-only", f"{base_commit}..HEAD", "--"])

        for args in queries:
            res = _run_git(repo_root, args)
            if res and res.returncode == 0:
                for line in res.stdout.splitlines():
                    norm = to_posix_rel(line)
                    if norm and not is_internal_path(norm):
                        changed.add(norm)
    else:
        res = _run_git(repo_root, ["status", "--porcelain"])
        if res and res.returncode == 0:
            for line in res.stdout.splitlines():
                if len(line) < 4:
                    continue
                raw_path = line[3:].strip()
                if " -> " in raw_path:
                    raw_path = raw_path.split(" -> ", 1)[1].strip()
                norm = to_posix_rel(raw_path.strip('"'))
                if norm and not is_internal_path(norm):
                    changed.add(norm)

    return sorted(changed)


def is_working_tree_dirty(repo_root: Path) -> bool:
    """Return True if tracked or untracked non-ignored files are dirty in Git."""
    if not is_git_repo(repo_root):
        return False
    res = _run_git(repo_root, ["status", "--porcelain"])
    if not res or res.returncode != 0:
        return False
    for line in res.stdout.splitlines():
        if len(line) < 4:
            continue
        raw_path = line[3:].strip()
        norm = to_posix_rel(raw_path.strip('"'))
        if norm and not is_internal_path(norm):
            return True
    return False


def _sibling_test_candidates(rel_path: str) -> list[str]:
    p = Path(rel_path)
    stem = p.stem
    suffix = p.suffix
    parent = p.parent.as_posix()
    candidates: list[str] = []

    if stem.startswith("test_") or stem.endswith("_test") or ".test." in p.name or ".spec." in p.name:
        return candidates

    if suffix == ".py":
        candidates.extend(
            [
                f"tests/test_{stem}.py",
                f"tests/{stem}_test.py",
                f"{parent}/test_{stem}.py" if parent != "." else f"test_{stem}.py",
            ]
        )
    elif suffix in {".ts", ".tsx", ".js", ".jsx"}:
        candidates.extend(
            [
                f"{parent}/{stem}.test{suffix}" if parent != "." else f"{stem}.test{suffix}",
                f"{parent}/{stem}.spec{suffix}" if parent != "." else f"{stem}.spec{suffix}",
                f"tests/{stem}.test{suffix}",
            ]
        )
    elif suffix == ".go":
        candidates.append(f"{parent}/{stem}_test.go" if parent != "." else f"{stem}_test.go")

    return [to_posix_rel(c) for c in candidates]


class GitFilesystemContextProvider:
    """Default ContextProvider backed strictly by Git and local filesystem metadata."""

    name = "git-filesystem"

    def __init__(self, base_commit: str | None = None) -> None:
        self.base_commit = base_commit

    def discover(self, repo_root: Path, hints: ContextHints) -> list[ContextPointer]:
        root = repo_root.resolve()
        pointers: list[ContextPointer] = []
        seen: set[str] = set()
        ignore_patterns = list(hints.ignore_paths or [])

        def _try_add(rel_path: str, reason: str) -> None:
            if len(pointers) >= hints.max_pointer_files:
                return
            norm = to_posix_rel(rel_path, root)
            if not norm or norm in seen or is_internal_path(norm):
                return
            if ignore_patterns and match_any_glob(norm, ignore_patterns):
                return
            full = (root / norm).resolve()
            if not full.is_relative_to(root) or not full.is_file():
                return
            seen.add(norm)
            pointers.append(
                ContextPointer(
                    path=norm,
                    reason=reason,
                    size_bytes=full.stat().st_size,
                )
            )

        normalized_targets = [to_posix_rel(t, root) for t in hints.target_files if t.strip()]
        for target in normalized_targets:
            _try_add(target, "explicit target file")

        changed = get_git_changed_files(root, base_commit=self.base_commit)
        for path in changed:
            _try_add(path, "git modified/untracked file")

        for seed in [*normalized_targets, *changed]:
            for candidate in _sibling_test_candidates(seed):
                _try_add(candidate, f"sibling test for {seed}")

        for manifest in MANIFEST_CANDIDATES:
            _try_add(manifest, "top-level project manifest")

        return pointers

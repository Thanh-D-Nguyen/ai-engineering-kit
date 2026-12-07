"""Git plumbing for the loop: authoritative change sets, content-boundary checks, candidate trees.

The proposal diff is applied to a throwaway index (never the user's index or worktree) so Git itself
reports the exact paths, file modes and resulting tree. Only regular non-executable files may change.
"""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from aek.eval.source import digest_entries
from aek.improve.errors import LoopError

PACKAGE_PREFIX = "src/aek/"  # the AEK package a measured eval run executes
REGULAR_FILE_MODE = "100644"
_ABSENT_MODE = "000000"


def git(
    repo_root: Path, *args: str, input_text: str | None = None, env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=str(repo_root), input=input_text, env=env,
        capture_output=True, text=True, encoding="utf-8", check=False,
    )


def git_ok(repo_root: Path, *args: str, input_text: str | None = None, what: str) -> str:
    """Run git and return stdout; a non-zero exit raises a LoopError naming ``what`` (not the payload)."""
    proc = git(repo_root, *args, input_text=input_text)
    if proc.returncode != 0:
        raise LoopError(f"git {what} failed (exit {proc.returncode}).")
    return proc.stdout


def is_git_checkout(repo_root: Path) -> bool:
    return git(repo_root, "rev-parse", "--git-dir").returncode == 0


def head(repo_root: Path) -> str | None:
    proc = git(repo_root, "rev-parse", "--verify", "HEAD^{commit}")
    return proc.stdout.strip() if proc.returncode == 0 else None


@dataclass(frozen=True)
class FileModeChange:
    """One entry of ``git diff-tree --raw``: path with old/new mode (``000000`` = absent)."""

    path: str
    old_mode: str
    new_mode: str


@dataclass(frozen=True)
class CandidateTree:
    """Tree object Git produces by applying the proposal diff to ``base``, plus its exact changes."""

    base: str
    tree: str
    changes: tuple[FileModeChange, ...]

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(sorted({c.path for c in self.changes}))


def _raw_changes(repo_root: Path, old: str, new: str) -> tuple[FileModeChange, ...]:
    out = git_ok(repo_root, "diff-tree", "-r", "-z", "--no-renames", old, new, what="diff-tree")
    tokens = out.split("\0")
    changes: list[FileModeChange] = []
    for i in range(0, len(tokens) - 1, 2):
        meta, path = tokens[i], tokens[i + 1]
        if not meta:
            continue
        old_mode, new_mode = meta.lstrip(":").split(" ")[:2]
        changes.append(FileModeChange(path=path, old_mode=old_mode, new_mode=new_mode))
    return tuple(changes)


def candidate_tree(repo_root: Path, diff_text: str, base: str = "HEAD") -> CandidateTree:
    """Apply ``diff_text`` to ``base`` in a private index; never touches the user's index or worktree."""
    base_commit = git_ok(repo_root, "rev-parse", "--verify", f"{base}^{{commit}}", what="rev-parse").strip()
    with tempfile.TemporaryDirectory(prefix="aek-improve-idx-") as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        tree = ""
        for args, stdin in (
            (("read-tree", base_commit), None),
            (("apply", "--cached", "--whitespace=nowarn", "-"), diff_text),
            (("write-tree",), None),
        ):
            proc = git(repo_root, *args, input_text=stdin, env=env)
            if proc.returncode != 0:
                raise LoopError(f"git {args[0]} could not apply the proposal diff to {base}.")
            tree = proc.stdout.strip()
    return CandidateTree(base=base_commit, tree=tree, changes=_raw_changes(repo_root, base_commit, tree))


def content_boundary_reasons(repo_root: Path, change_set: CandidateTree, declared: Sequence[str]) -> list[str]:
    """Git's actual modes and resolved on-disk paths must stay within regular-file content."""
    reasons: list[str] = []
    if set(change_set.paths) != set(declared):
        reasons.append("diff paths disagree with the change set git applies (malformed or smuggled header)")
    for change in change_set.changes:
        if {change.old_mode, change.new_mode} - {REGULAR_FILE_MODE, _ABSENT_MODE}:
            reasons.append("change is not a regular non-executable file (mode/symlink/submodule refused)")
    root = repo_root.resolve()
    for rel in change_set.paths:
        cursor = root
        for part in rel.split("/"):
            cursor = cursor / part
            try:
                info = cursor.lstat()
            except FileNotFoundError:
                break
            if stat.S_ISLNK(info.st_mode):
                reasons.append("a touched path resolves through a symbolic link")
                break
            if cursor != root / rel and not stat.S_ISDIR(info.st_mode):
                reasons.append("a touched path has a non-directory parent")
                break
            if cursor == root / rel and not stat.S_ISREG(info.st_mode):
                reasons.append("a touched path is not a regular file on disk")
    return list(dict.fromkeys(reasons))


def package_digest_at(repo_root: Path, tree_ish: str) -> str:
    """``aek_source.package_digest`` of the AEK package inside a Git tree (same scheme as the harness)."""
    out = git_ok(repo_root, "ls-tree", "-r", "-z", tree_ish, "--", PACKAGE_PREFIX, what="ls-tree")
    entries = []
    for entry in filter(None, out.split("\0")):
        meta, path = entry.split("\t", 1)
        _mode, kind, blob = meta.split(" ")
        if kind == "blob":
            entries.append((path.removeprefix(PACKAGE_PREFIX), blob))
    return digest_entries(entries)

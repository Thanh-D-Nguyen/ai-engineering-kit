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
_MOUNT_POINT_TAG = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)


def git(
    repo_root: Path, *args: str, input_text: str | None = None, env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    # An approved diff can contain literal CR bytes in hunks. Text-mode pipes
    # translate newlines on Windows and can change the patch sent to Git.
    proc = subprocess.run(
        ["git", *args], cwd=repo_root, input=input_text.encode("utf-8") if input_text is not None else None,
        env=env, capture_output=True, check=False,
    )
    return subprocess.CompletedProcess(
        proc.args, proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"),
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
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == _MOUNT_POINT_TAG:
                reasons.append("a touched path resolves through a symbolic link or junction")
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


def _entries(repo_root: Path, tree_ish: str, paths: Sequence[str]) -> dict[str, str]:
    out = git_ok(repo_root, "ls-tree", "-z", tree_ish, "--", *paths, what="ls-tree")
    return {e.split("\t", 1)[1]: e.split("\t", 1)[0] for e in filter(None, out.split("\0"))}


def _worktree_matches(repo_root: Path, tree_ish: str, paths: Sequence[str]) -> bool:
    expected = _entries(repo_root, tree_ish, paths)
    present = [p for p in paths if (repo_root / p).is_file()]
    if set(present) != set(expected):
        return False
    actual = git_ok(repo_root, "hash-object", "--", *present, what="hash-object").split() if present else []
    return all(
        expected[p] == f"{REGULAR_FILE_MODE} blob {blob}" and not (repo_root / p).is_symlink()
        for p, blob in zip(present, actual, strict=True)
    )


def _restore(repo_root: Path, diff_text: str, paths: Sequence[str], *, reverse: bool) -> None:
    """Undo a worktree apply + staging of ``paths`` only; unrelated index/worktree entries are untouched."""
    git_ok(repo_root, "reset", "-q", "HEAD", "--", *paths, what="reset (restore index)")
    undo = ("apply", "--whitespace=nowarn", "-") if reverse else ("apply", "-R", "--whitespace=nowarn", "-")
    git_ok(repo_root, *undo, input_text=diff_text, what="apply (restore worktree)")
    if git_ok(repo_root, "status", "--porcelain", "-z", "--", *paths, what="status").strip("\0"):
        raise LoopError("restore left touched paths modified")


def committed_matches(repo_root: Path, commit: str, parent: str, paths: Sequence[str], expected_tree: str) -> bool:
    """``commit`` is a child of ``parent`` that changes exactly ``paths``, to their content in ``expected_tree``."""
    parents = git_ok(repo_root, "rev-list", "--parents", "-n", "1", commit, what="rev-list").split()
    if parents[1:] != [parent]:
        return False
    if {c.path for c in _raw_changes(repo_root, parent, commit)} != set(paths):
        return False
    return _entries(repo_root, commit, paths) == _entries(repo_root, expected_tree, paths)


def landed_commits(repo_root: Path, trailer: str) -> list[str]:
    """Commits reachable from HEAD whose message carries the exact ``trailer`` line (newest first)."""
    out = git_ok(repo_root, "log", "-F", f"--grep={trailer}", "--format=%H%x00%B%x01", "HEAD", what="log")
    found = []
    for entry in filter(None, (e.strip("\n") for e in out.split("\x01"))):
        sha, _, body = entry.partition("\0")
        if trailer in body.splitlines():
            found.append(sha.strip())
    return found


def _undo_commit(repo_root: Path, commit: str, parent: str, paths: Sequence[str]) -> None:
    """Take back a commit this process just made (only while HEAD is still that commit)."""
    git_ok(repo_root, "update-ref", "-m", "aek improve: undo unverified commit", "HEAD", parent, commit,
           what="update-ref (undo commit)")
    present = set(_entries(repo_root, parent, paths))
    for rel in paths:
        if rel in present:
            git_ok(repo_root, "checkout", parent, "--", rel, what="checkout (restore path)")
        else:
            git_ok(repo_root, "rm", "-q", "--cached", "--ignore-unmatch", "--", rel, what="rm (restore index)")
            (repo_root / rel).unlink(missing_ok=True)
    if git_ok(repo_root, "status", "--porcelain", "-z", "--", *paths, what="status").strip("\0"):
        raise LoopError("undo left touched paths modified")


def commit_patch(
    repo_root: Path, diff_text: str, paths: Sequence[str], *, message: str, expected_tree: str, reverse: bool = False,
    disable_hooks: bool = False,
) -> str:
    """Apply ``diff_text`` (or its reverse) to the worktree and commit exactly ``paths`` as one commit.

    Refuses over local changes to ``paths``; checks the result equals ``expected_tree`` for those
    paths both before committing and in the commit actually created (commit hooks run in between);
    on any failure after mutation (e.g. a rejecting or rewriting commit hook) restores ``paths`` to
    HEAD so no partial state blocks a retry. Other staged or unstaged work is never touched or committed.
    """
    if git_ok(repo_root, "status", "--porcelain", "-z", "--", *paths, what="status").strip("\0"):
        raise LoopError("Touched paths have uncommitted changes; refusing to apply over user work.")
    parent = head(repo_root)
    if parent is None:
        raise LoopError("Repository has no HEAD commit to apply onto.")
    direction = ("-R",) if reverse else ()
    git_ok(repo_root, "apply", "--check", *direction, "-", input_text=diff_text, what="apply --check")
    git_ok(repo_root, "apply", *direction, "-", input_text=diff_text, what="apply")
    try:
        if not _worktree_matches(repo_root, expected_tree, paths):
            raise LoopError("Applied content differs from the evaluated tree.")
        git_ok(repo_root, "add", "--", *paths, what="add")
        commit_config = ("-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgSign=false") if disable_hooks else ()
        proc = git(repo_root, *commit_config, "commit", "-q", "-m", message, "--", *paths)
        if proc.returncode != 0:
            error = LoopError(f"git commit failed (exit {proc.returncode}); touched paths were restored.")
            if proc.stderr.strip():
                error.add_note(proc.stderr.strip()[:2000])
            raise error
    except LoopError as exc:
        try:
            _restore(repo_root, diff_text, paths, reverse=reverse)
        except LoopError as restore_exc:
            raise LoopError(
                f"{exc} Restoring the touched paths also failed ({restore_exc}); recover them manually.",
            ) from exc
        raise
    commit = head(repo_root)
    if commit is None or commit == parent:
        raise LoopError("git commit produced no new HEAD.")
    expected_trailers = {line for line in message.splitlines() if line.startswith("AEK-Improve-")}
    body = git(repo_root, "show", "-s", "--format=%B", commit)
    trailers = git(repo_root, "interpret-trailers", "--parse", input_text=body.stdout)
    if (body.returncode or trailers.returncode or not expected_trailers <= set(trailers.stdout.splitlines())
            or not committed_matches(repo_root, commit, parent, paths, expected_tree)):
        try:
            _undo_commit(repo_root, commit, parent, paths)
        except LoopError as undo_exc:
            raise LoopError(
                f"Commit {commit} differs from the evaluated tree (altered by a commit hook?) and undoing it "
                f"failed ({undo_exc}); recover manually.",
            ) from None
        raise LoopError("The created commit differed from the evaluated tree (altered by a commit hook?); undone.")
    return commit

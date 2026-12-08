"""Hidden held-out task store (outside the repo, hash-locked) and leakage screening."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import yaml

from aek.core.io import atomic_write_text
from aek.improve.policy import IMPROVE_DIR

HELDOUT_LOCK = IMPROVE_DIR / "heldout.lock.json"
_SHINGLE = 6
_WORD_RE = re.compile(r"[a-z0-9_]+")
_DISTINCT_TOKEN_RE = re.compile(r"^(?=.*[0-9_])[a-z0-9_]{8,}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_MOUNT_POINT_TAG = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)


HELDOUT_WITHHELD = "heldout: held-out evidence is not admissible (details withheld)"
_HELDOUT_REASON_RE = re.compile(r"^(?:(?:baseline|candidate) )?heldout:")


def proposer_safe(reasons: Iterable[str]) -> list[str]:
    """The single proposer-visible projection of gate and intake reasons.

    Every held-out diagnostic (counts, completeness details, setup or binding mismatches) collapses
    into one generic reason. Only the agreed held-out floor boolean is published elsewhere.
    """
    return list(dict.fromkeys(HELDOUT_WITHHELD if _HELDOUT_REASON_RE.match(r) else r for r in reasons))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _strings(node: Any) -> Iterable[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():  # values only: schema keys are not held-out content
            yield from _strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)


@dataclass(frozen=True)
class HeldOutTask:
    """One hidden task file. Only its hash is ever recorded in the repository."""

    sha256: str
    task_id: str | None
    text: str


@dataclass(frozen=True)
class HeldOutStore:
    """Held-out tasks loaded from an operator-only directory outside the repository."""

    tasks: tuple[HeldOutTask, ...]

    @property
    def task_ids(self) -> frozenset[str]:
        return frozenset(t.task_id for t in self.tasks if t.task_id)

    @property
    def hashes(self) -> tuple[str, ...]:
        return tuple(sorted(t.sha256 for t in self.tasks))

    @property
    def digest(self) -> str:
        return _sha256("\n".join(self.hashes).encode("ascii"))


def _containment_parts(path: Path) -> tuple[str, ...]:
    # Keep the conservative case-insensitive comparison on every filesystem.
    return tuple(unicodedata.normalize("NFC", part).casefold() for part in path.parts)


def _resolve_operator_path(path: Path) -> tuple[Path, Path]:
    """Resolve the existing prefix strictly, preserving a prospective output suffix."""
    absolute = path.absolute()
    existing = None
    missing = []
    # Inspect the original components before realpath can collapse links followed by '..'.
    for entry in (absolute, *absolute.parents):
        try:
            info = entry.lstat()
        except FileNotFoundError:
            if existing is None:
                missing.append(entry.name)
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == _MOUNT_POINT_TAG:
            raise ValueError(HELDOUT_WITHHELD)
        if entry == absolute and stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
            raise ValueError(HELDOUT_WITHHELD)
        if existing is None:
            if missing and not stat.S_ISDIR(info.st_mode):
                raise ValueError(HELDOUT_WITHHELD)
            existing = entry
    if existing is None or ".." in missing:
        raise ValueError(HELDOUT_WITHHELD)
    resolved_prefix = existing.resolve(strict=True)
    resolved = resolved_prefix.joinpath(*reversed(missing))
    if resolved != Path(os.path.abspath(absolute)):
        raise ValueError(HELDOUT_WITHHELD)
    return resolved, resolved_prefix


def operator_paths(repo_root: Path) -> Callable[[Path], Path]:
    """Return a path check bound to one complete enumeration of proposer-visible worktrees."""
    try:
        proc = subprocess.run(
            ["git", "worktree", "list", "--porcelain", "-z"], cwd=repo_root,
            capture_output=True, encoding="utf-8", check=True,
        )
        roots = [Path(field.removeprefix("worktree ")).resolve(strict=True)
                 for field in proc.stdout.split("\0") if field.startswith("worktree ")]
        if not roots:
            raise ValueError("No Git worktrees enumerated.")
        roots.append(repo_root.resolve(strict=True))
        boundaries = {_containment_parts(root) for root in roots}
        root_ids = {(info.st_dev, info.st_ino) for info in (root.stat() for root in roots)}
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise ValueError(HELDOUT_WITHHELD) from None

    def check(path: Path) -> Path:
        try:
            resolved, existing = _resolve_operator_path(path)
            parts = _containment_parts(resolved)
            if any(parts[:len(boundary)] == boundary for boundary in boundaries):
                raise ValueError(HELDOUT_WITHHELD)
            # realpath can preserve a second spelling of the same directory (e.g. APFS firmlinks).
            for ancestor in (existing, *existing.parents):
                info = ancestor.stat()
                if (info.st_dev, info.st_ino) in root_ids:
                    raise ValueError(HELDOUT_WITHHELD)
            return resolved
        except (OSError, ValueError, RuntimeError):
            raise ValueError(HELDOUT_WITHHELD) from None

    return check


def ensure_outside_repo(operator_path: Path, repo_root: Path) -> Path:
    return operator_paths(repo_root)(operator_path)


def checked_tree(root: Path, check: Callable[[Path], Path]) -> Iterator[Path]:
    """Walk an operator artifact tree without silently skipping inaccessible entries."""
    pending = [check(root)]
    while pending:
        directory = pending.pop()
        for entry in directory.iterdir():
            path = check(entry)
            mode = path.stat().st_mode
            if stat.S_ISDIR(mode):
                pending.append(path)
            elif stat.S_ISREG(mode):
                yield path
            else:
                raise ValueError(HELDOUT_WITHHELD)


def check_run_artifacts(
    run_path: Path, run: dict[str, Any], check: Callable[[Path], Path] = Path.resolve,
) -> dict[str, Path]:
    """Check the run layout and provide the exact validated paths to sidecar readers."""
    root = run_path.parent
    resolved: dict[str, Path] = {}
    artifacts = root / "artifacts"
    if artifacts.exists() or artifacts.is_symlink():
        for _ in checked_tree(artifacts, check):
            pass
    for trial in run["trials"]:
        for ref in (trial.get("artifacts") or {}).values():
            if ref is not None:
                path = check(root / ref)
                if (not path.is_relative_to(root) or not path.is_file() or path.stat().st_nlink != 1
                        or Path(os.path.abspath(root / ref)) != path):
                    raise ValueError(HELDOUT_WITHHELD)
                resolved[ref] = path
    return resolved


def load_heldout_store(store_dir: Path, repo_root: Path, *, verify_lock: bool = True) -> HeldOutStore:
    """Read the operator store and verify its aggregate commitment."""
    try:
        tasks = tuple(
            _load_task(path) for path in sorted(checked_tree(store_dir, operator_paths(repo_root)))
            if path.suffix.lower() in (".yaml", ".yml", ".json", ".md", ".txt")
        )
        store = HeldOutStore(tasks=tasks)
        if not tasks or (verify_lock and read_heldout_lock_snapshot(repo_root)[0]["store_digest"] != store.digest):
            raise ValueError(HELDOUT_WITHHELD)
        return store
    except (OSError, ValueError, yaml.YAMLError):
        raise ValueError(HELDOUT_WITHHELD) from None


def _load_task(path: Path) -> HeldOutTask:
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    task_id: str | None = None
    if path.suffix.lower() in (".yaml", ".yml", ".json"):
        loaded = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
        if isinstance(loaded, dict) and isinstance(loaded.get("task_id"), str):
            task_id = loaded["task_id"]
        text = "\n".join(_strings(loaded))
    return HeldOutTask(sha256=_sha256(raw), task_id=task_id, text=text)


def read_heldout_lock_snapshot(repo_root: Path) -> tuple[dict[str, Any], str]:
    """Read the two public commitments and hash the exact lock bytes."""
    try:
        path = repo_root / HELDOUT_LOCK
        if path.resolve() != path.absolute() or path.stat().st_nlink != 1:
            raise ValueError(HELDOUT_WITHHELD)
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"))
        if (not isinstance(data, dict) or set(data) != {"store_digest", "fixture_digest"}
                or not all(isinstance(v, str) and _HEX64_RE.fullmatch(v) for v in data.values())):
            raise ValueError(HELDOUT_WITHHELD)
        return data, _sha256(raw)
    except (OSError, ValueError, RuntimeError):
        raise ValueError(HELDOUT_WITHHELD) from None


def write_heldout_lock(repo_root: Path, store: HeldOutStore, fixture_digest: str) -> Path:
    """Publish aggregate commitments only. Task-level records stay in the operator store."""
    path = repo_root / HELDOUT_LOCK
    if path.resolve() != path.absolute():
        raise ValueError(HELDOUT_WITHHELD)
    data = {"store_digest": store.digest, "fixture_digest": fixture_digest}
    atomic_write_text(path, json.dumps(data, indent=2) + "\n")
    return path


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _shingles(words: Sequence[str], size: int = _SHINGLE) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + size]) for i in range(len(words) - size + 1)}


def deterministic_leak_count(text: str, store: HeldOutStore) -> int:
    """Count held-out signals in ``text``: task ids, file hashes, 6-word shingles, distinctive tokens."""
    words = _words(text)
    word_set = set(words)
    lowered = text.lower()
    hits = 0
    for task in store.tasks:
        if task.task_id and re.search(r"(?<![a-z0-9_.-])" + re.escape(task.task_id.lower()) + r"(?![a-z0-9_-])", lowered):
            hits += 1
        if task.sha256[:12] in lowered:
            hits += 1
        task_words = _words(task.text)
        hits += len(_shingles(task_words) & _shingles(words))
        hits += len({w for w in task_words if _DISTINCT_TOKEN_RE.match(w)} & word_set)
    return hits


@dataclass(frozen=True)
class CriticVerdict:
    """Model-based leakage critic output (``leak`` plus a reason that must not quote held-out text)."""

    leak: bool
    reason: str = ""


class LeakageCritic(Protocol):
    """Trusted-side critic. It may see held-out content; its reason is never shown verbatim."""

    def assess(self, proposal_text: str, heldout_texts: Sequence[str]) -> CriticVerdict: ...


def leakage_detected(text: str, store: HeldOutStore, critic: LeakageCritic | None = None) -> bool:
    """True when the deterministic scan or the critic finds held-out content (no detail is returned)."""
    if deterministic_leak_count(text, store):
        return True
    return critic is not None and critic.assess(text, [t.text for t in store.tasks]).leak


class CommandCritic:
    """Model-based critic behind an external command: stdin JSON in, ``{"leak": bool}`` out. Fails closed."""

    def __init__(self, repo_root: Path, command: str) -> None:
        self.repo_root = repo_root
        self.command = command

    def assess(self, proposal_text: str, heldout_texts: Sequence[str]) -> CriticVerdict:
        from aek.quality.runner import run_deterministic_check

        payload = json.dumps({"proposal_text": proposal_text, "heldout_texts": list(heldout_texts)})
        result = run_deterministic_check(self.repo_root, {"command": self.command}, input_text=payload + "\n")
        try:
            verdict = json.loads(result.stdout or "")
        except ValueError:
            return CriticVerdict(leak=True, reason="critic produced no verdict (fail-closed)")
        if result.status != "PASS" or not isinstance(verdict, dict) or not isinstance(verdict.get("leak"), bool):
            return CriticVerdict(leak=True, reason="critic failed (fail-closed)")
        return CriticVerdict(leak=verdict["leak"], reason="critic verdict")

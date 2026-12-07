"""Hidden held-out task store (outside the repo, hash-locked) and leakage screening."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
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


def _ensure_outside_repo(store_dir: Path, repo_root: Path) -> Path:
    resolved = store_dir.resolve()
    try:
        resolved.relative_to(repo_root.resolve())
    except ValueError:
        return resolved
    raise ValueError("Held-out store must live outside the repository (proposer-visible tree).")


def load_heldout_store(store_dir: Path, repo_root: Path, *, verify_lock: bool = True) -> HeldOutStore:
    """Load ``*.yaml``/``*.yml``/``*.json``/``*.md``/``*.txt`` tasks; verify them against the lock."""
    root = _ensure_outside_repo(store_dir, repo_root)
    if not root.is_dir():
        raise FileNotFoundError(f"Held-out store not found: {root}")
    tasks: list[HeldOutTask] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".yaml", ".yml", ".json", ".md", ".txt"):
            continue
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        task_id: str | None = None
        if path.suffix.lower() in (".yaml", ".yml", ".json"):
            loaded = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
            if isinstance(loaded, dict) and isinstance(loaded.get("task_id"), str):
                task_id = loaded["task_id"]
            text = "\n".join(_strings(loaded))
        tasks.append(HeldOutTask(sha256=_sha256(raw), task_id=task_id, text=text))
    if not tasks:
        raise ValueError(f"Held-out store {root} contains no task files.")
    store = HeldOutStore(tasks=tuple(tasks))
    if verify_lock:
        locked = read_heldout_lock(repo_root)
        if tuple(sorted(locked)) != store.hashes:
            raise ValueError("Held-out store does not match .aek/improve/heldout.lock.json (tampered or stale).")
    return store


def read_heldout_lock(repo_root: Path) -> list[str]:
    path = repo_root / HELDOUT_LOCK
    if not path.is_file():
        raise FileNotFoundError("Held-out lock missing: run 'aek improve heldout-lock' as the operator.")
    data = json.loads(path.read_text(encoding="utf-8"))
    hashes = data.get("sha256") if isinstance(data, dict) else None
    if not isinstance(hashes, list) or not all(isinstance(h, str) for h in hashes):
        raise ValueError("Malformed held-out lock file.")
    return hashes


def write_heldout_lock(repo_root: Path, store: HeldOutStore) -> Path:
    """Record held-out tasks in the repository by hash only."""
    path = repo_root / HELDOUT_LOCK
    atomic_write_text(path, json.dumps({"sha256": list(store.hashes)}, indent=2) + "\n")
    return path


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _shingles(words: Sequence[str], size: int = _SHINGLE) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + size]) for i in range(len(words) - size + 1)}


def deterministic_leak_count(text: str, store: HeldOutStore) -> int:
    """Count held-out signals in ``text``: task ids, file hashes, 6-word shingles, distinctive tokens.

    Only the count is returned so the rejection reason never echoes held-out content.
    """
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


def screen_leakage(text: str, store: HeldOutStore | None, critic: LeakageCritic | None = None) -> list[str]:
    """Return generic rejection reasons (no held-out content) or ``[]`` when clean."""
    if store is None:
        return ["held-out store not supplied: leakage screening cannot run (fail-closed)"]
    reasons: list[str] = []
    hits = deterministic_leak_count(text, store)
    if hits:
        reasons.append(f"proposal references held-out content (deterministic scan: {hits} signal(s))")
    if critic is not None:
        verdict = critic.assess(text, [t.text for t in store.tasks])
        if verdict.leak:
            reasons.append("proposal references held-out content (critic)")
    return reasons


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

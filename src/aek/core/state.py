"""Pack-agnostic task state persistence, SHA-256 hashing, and phase invalidation."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aek.core.io import atomic_write_json, ensure_repo_contained_path
from aek.core.schemas import validate_against_schema

_MISSING_FILE_DIGEST = hashlib.sha256(b"AEK_MISSING_FILE").hexdigest()
_TASK_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


class TaskStateError(RuntimeError):
    """Raised when task state is missing, invalid, or cannot be resolved."""


def utc_now_iso() -> str:
    """Return current UTC timestamp in RFC 3339 format."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Compute SHA-256 hex digest of UTF-8 text."""
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file, or a deterministic sentinel if missing."""
    if not path.is_file():
        return _MISSING_FILE_DIGEST
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_repo_file(repo_root: Path, rel_path: str) -> str:
    """Resolve ``rel_path`` inside ``repo_root`` and compute SHA-256, rejecting escapes."""
    if "\x00" in rel_path:
        raise ValueError(f"Path contains invalid NUL byte: '{rel_path}'")
    root = repo_root.resolve()
    target = (root / rel_path).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Path escapes repository root: '{rel_path}'") from exc
    return sha256_file(target)


def diff_fingerprints(
    recorded: Mapping[str, str],
    current: Mapping[str, str],
) -> list[str]:
    """Return sorted keys whose SHA-256 digests differ between ``recorded`` and ``current``."""
    return sorted(
        key
        for key in set(recorded) | set(current)
        if recorded.get(key) != current.get(key)
    )


def validate_task_id(task_id: str) -> str:
    """Validate ``task_id`` against path traversal and schema identifier constraints."""
    if (
        not isinstance(task_id, str)
        or not task_id
        or "\x00" in task_id
        or ".." in task_id
        or "/" in task_id
        or "\\" in task_id
        or not _TASK_ID_RE.fullmatch(task_id)
    ):
        raise ValueError(
            f"Invalid task_id '{task_id}': must match ^[a-zA-Z0-9][a-zA-Z0-9._-]{{0,63}}$ without '..' or path separators."
        )
    return task_id


def tasks_root(repo_root: Path) -> Path:
    """Return the repository-contained ``.aek/tasks`` directory path."""
    return ensure_repo_contained_path(
        repo_root, repo_root.resolve() / ".aek" / "tasks", label=".aek/tasks"
    )


def task_dir(repo_root: Path, task_id: str) -> Path:
    """Return the validated repository-contained ``.aek/tasks/<task_id>`` directory."""
    validate_task_id(task_id)
    root = tasks_root(repo_root)
    resolved = ensure_repo_contained_path(
        repo_root, root / task_id, label=f".aek/tasks/{task_id}"
    )
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Task directory escapes .aek/tasks: '{task_id}'") from exc
    return resolved


def task_state_path(repo_root: Path, task_id: str) -> Path:
    """Return the validated ``.aek/tasks/<task_id>/state.json`` path."""
    return ensure_repo_contained_path(
        repo_root,
        task_dir(repo_root, task_id) / "state.json",
        label=f".aek/tasks/{task_id}/state.json",
    )


def resolve_task_id(repo_root: Path, requested_id: str | None = None) -> str:
    """Resolve explicit task ID or the single/most recently updated task in ``.aek/tasks``."""
    if requested_id:
        return requested_id

    root = tasks_root(repo_root)
    if not root.is_dir():
        raise TaskStateError("No AEK tasks exist yet. Run 'aek plan' first.")

    candidates = [
        p / "state.json"
        for p in root.iterdir()
        if p.is_dir() and (p / "state.json").is_file()
    ]
    if not candidates:
        raise TaskStateError("No AEK tasks found in .aek/tasks/. Run 'aek plan' first.")

    if len(candidates) == 1:
        return candidates[0].parent.name

    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    return latest.parent.name


def load_task_state(repo_root: Path, task_id: str | None = None) -> dict[str, Any]:
    """Load and validate ``.aek/tasks/<id>/state.json``."""
    resolved = resolve_task_id(repo_root, task_id)
    path = task_state_path(repo_root, resolved)
    if not path.is_file():
        raise TaskStateError(f"Task '{resolved}' not found at {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise TaskStateError(f"Invalid JSON in {path}: {exc}") from exc
    validate_against_schema(data, "task-state")
    return data


def save_task_state(repo_root: Path, state: dict[str, Any]) -> Path:
    """Validate and atomically persist ``.aek/tasks/<id>/state.json``."""
    state["updated_at"] = utc_now_iso()
    validate_against_schema(state, "task-state")
    path = task_state_path(repo_root, state["task_id"])
    atomic_write_json(path, state)
    return path


def mark_phase_completed(
    state: dict[str, Any],
    phase_id: str,
    *,
    inputs_fingerprint: dict[str, str],
    evidence: list[str] | None = None,
) -> dict[str, Any]:
    """Mark ``phase_id`` completed on ``state`` with ``inputs_fingerprint`` and ``evidence``."""
    for phase in state["phases"]:
        if phase["id"] == phase_id:
            phase["status"] = "completed"
            phase["inputs_fingerprint"] = inputs_fingerprint
            phase["completed_at"] = utc_now_iso()
            phase["invalidation_reason"] = None
            existing_ev = list(phase.get("evidence", []))
            for item in evidence or ():
                cleaned = str(item).strip()
                if cleaned and cleaned not in existing_ev:
                    existing_ev.append(cleaned)
            phase["evidence"] = existing_ev
            return phase
    valid = ", ".join(p["id"] for p in state["phases"])
    route_path = state.get("route", {}).get("path", "unknown")
    raise TaskStateError(f"Phase '{phase_id}' is not part of route {route_path} ({valid}).")


def invalidate_stale_phases(
    state: dict[str, Any],
    fingerprint_fn: Callable[[str], dict[str, str]],
) -> list[str]:
    """Recompute fingerprints for completed phases via ``fingerprint_fn``; mark changed ones stale."""
    stale_phases: list[str] = []
    for phase in state["phases"]:
        if phase["status"] != "completed":
            continue
        current_fp = fingerprint_fn(phase["id"])
        diff_keys = diff_fingerprints(phase["inputs_fingerprint"], current_fp)
        if diff_keys:
            phase["status"] = "stale"
            phase["invalidation_reason"] = f"inputs changed: {', '.join(diff_keys)}"
            stale_phases.append(phase["id"])
    return stale_phases

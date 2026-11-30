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
_RECORD_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")

JsonValidator = Callable[[dict[str, Any]], None]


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


def validate_record_id(record_id: str, *, label: str = "task_id") -> str:
    """Validate an identifier against path traversal and schema identifier constraints."""
    if (
        not isinstance(record_id, str)
        or not record_id
        or "\x00" in record_id
        or ".." in record_id
        or "/" in record_id
        or "\\" in record_id
        or not _RECORD_ID_RE.fullmatch(record_id)
    ):
        raise ValueError(
            f"Invalid {label} '{record_id}': must match ^[a-zA-Z0-9][a-zA-Z0-9._-]{{0,63}}$ without '..' or path separators."
        )
    return record_id


def validate_task_id(task_id: str) -> str:
    """Validate ``task_id`` against path traversal and schema identifier constraints."""
    return validate_record_id(task_id, label="task_id")


def state_root(repo_root: Path, base_dir: str | Path) -> Path:
    """Return a repository-contained base directory path for persisted state records."""
    root = repo_root.resolve()
    return ensure_repo_contained_path(
        root, root / base_dir, label=str(base_dir)
    )


def record_dir(repo_root: Path, record_id: str, *, base_dir: str | Path) -> Path:
    """Return the validated repository-contained ``<base_dir>/<record_id>`` directory."""
    validate_record_id(record_id, label="record_id")
    root = state_root(repo_root, base_dir)
    resolved = ensure_repo_contained_path(
        repo_root, root / record_id, label=f"{base_dir}/{record_id}"
    )
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Record directory escapes {base_dir}: '{record_id}'") from exc
    return resolved


def json_record_path(
    repo_root: Path,
    record_id: str,
    *,
    base_dir: str | Path,
    filename: str,
) -> Path:
    """Return the validated repository-contained ``<base_dir>/<record_id>/<filename>`` path."""
    if (
        not isinstance(filename, str)
        or not filename
        or "\x00" in filename
        or ".." in filename
        or "/" in filename
        or "\\" in filename
    ):
        raise ValueError(f"Invalid record filename '{filename}'")
    return ensure_repo_contained_path(
        repo_root,
        record_dir(repo_root, record_id, base_dir=base_dir) / filename,
        label=f"{base_dir}/{record_id}/{filename}",
    )


def resolve_record_id(
    repo_root: Path,
    requested_id: str | None = None,
    *,
    base_dir: str | Path,
    filename: str = "state.json",
    missing_dir_message: str | None = None,
    empty_dir_message: str | None = None,
) -> str:
    """Resolve an explicit record ID or the single/most recently updated record under ``base_dir``."""
    if requested_id:
        return requested_id

    root = state_root(repo_root, base_dir)
    if not root.is_dir():
        raise TaskStateError(missing_dir_message or f"No state records exist under {base_dir}.")

    candidates = [
        p / filename
        for p in root.iterdir()
        if p.is_dir() and (p / filename).is_file()
    ]
    if not candidates:
        raise TaskStateError(empty_dir_message or f"No state records found in {base_dir}/.")

    if len(candidates) == 1:
        return candidates[0].parent.name

    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    return latest.parent.name


def load_json_state(
    repo_root: Path,
    path: Path | str,
    *,
    schema_name: str | None = None,
    validator: JsonValidator | None = None,
    not_found_message: str | None = None,
) -> dict[str, Any]:
    """Load and optionally validate a repository-contained JSON state file."""
    target = ensure_repo_contained_path(repo_root, path, label=str(path))
    if not target.is_file():
        raise TaskStateError(not_found_message or f"State file not found at {target}")
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise TaskStateError(f"Invalid JSON in {target}: {exc}") from exc
    if not isinstance(data, dict):
        raise TaskStateError(f"State file {target} must contain a JSON object.")
    if validator is not None:
        validator(data)
    elif schema_name is not None:
        validate_against_schema(data, schema_name)
    return data


def save_json_state(
    repo_root: Path,
    path: Path | str,
    state: dict[str, Any],
    *,
    schema_name: str | None = None,
    validator: JsonValidator | None = None,
    touch_updated_at: bool = True,
) -> Path:
    """Optionally validate and atomically persist a repository-contained JSON state file."""
    if touch_updated_at:
        state["updated_at"] = utc_now_iso()
    if validator is not None:
        validator(state)
    elif schema_name is not None:
        validate_against_schema(state, schema_name)
    target = ensure_repo_contained_path(repo_root, path, label=str(path))
    atomic_write_json(target, state)
    return target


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
    route = state.get("route")
    route_path = route.get("path") if isinstance(route, Mapping) else None
    if route_path:
        raise TaskStateError(f"Phase '{phase_id}' is not part of route {route_path} ({valid}).")
    raise TaskStateError(f"Phase '{phase_id}' is not part of state phases ({valid}).")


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

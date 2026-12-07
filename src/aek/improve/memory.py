"""Append-only, hash-chained improvement memory (one JSONL record per loop event).

Appends are serialized with an exclusive lock, so concurrent writers never chain onto the same
predecessor. ``memory.head.json`` holds the chain head written after every append; reading
verifies the chain up to it, so tail truncation of the log alone is detected.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aek.core.io import atomic_write_text
from aek.core.schemas import validate_against_schema
from aek.improve.policy import IMPROVE_DIR

MEMORY_FILE = IMPROVE_DIR / "memory.jsonl"
HEAD_FILE = IMPROVE_DIR / "memory.head.json"
LOCK_FILE = IMPROVE_DIR / "memory.lock"
MEMORY_SCHEMA = "improve-memory-record"
_GENESIS = "0" * 64
TERMINAL_CONFIRMED = "confirmed"


@contextmanager
def _exclusive(path: Path) -> Iterator[None]:
    """Blocking exclusive lock held for one read-chain-append cycle."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield


def _canonical(record: dict[str, Any]) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _record_hash(record: dict[str, Any]) -> str:
    body = {k: v for k, v in record.items() if k != "record_hash"}
    return hashlib.sha256(_canonical(body)).hexdigest()


class ImprovementMemory:
    """Append-only store. There is deliberately no update or delete API."""

    def __init__(self, repo_root: Path) -> None:
        self.path = repo_root / MEMORY_FILE
        self.head_path = repo_root / HEAD_FILE
        self.lock_path = repo_root / LOCK_FILE

    def records(self) -> list[dict[str, Any]]:
        """Load all records and verify the hash chain and the recorded head (raises on tampering)."""
        out = self._chain()
        head = self._head()
        if head is None:
            if out:
                raise ValueError("Improvement memory head is missing (truncated or tampered memory state).")
            return out
        seq = head["seq"]
        if len(out) < seq or out[seq - 1]["record_hash"] != head["record_hash"]:
            raise ValueError("Improvement memory is shorter than or diverges from its recorded head (truncated).")
        return out

    def _head(self) -> dict[str, Any] | None:
        if not self.head_path.is_file():
            return None
        head = json.loads(self.head_path.read_text(encoding="utf-8"))
        if (not isinstance(head, dict) or not isinstance(head.get("seq"), int) or head["seq"] < 1
                or not isinstance(head.get("record_hash"), str)):
            raise ValueError("Malformed improvement memory head.")
        return head

    def _chain(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        out: list[dict[str, Any]] = []
        prev = _GENESIS
        with self.path.open("r", encoding="utf-8", newline="") as handle:
            for lineno, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                record = json.loads(line)
                validate_against_schema(record, MEMORY_SCHEMA)
                if record["seq"] != len(out) + 1 or record["prev_hash"] != prev:
                    raise ValueError(f"Improvement memory chain broken at line {lineno}.")
                if _record_hash(record) != record["record_hash"]:
                    raise ValueError(f"Improvement memory record tampered at line {lineno}.")
                prev = record["record_hash"]
                out.append(record)
        return out

    def append(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Validate, chain, and append one record under the lock (O_APPEND; never rewrites prior lines)."""
        with _exclusive(self.lock_path):
            return self._append_locked(entry)

    def _append_locked(self, entry: dict[str, Any]) -> dict[str, Any]:
        existing = self.records()
        record = dict(entry)
        record["seq"] = len(existing) + 1
        record["recorded_at"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        record["prev_hash"] = existing[-1]["record_hash"] if existing else _GENESIS
        record["record_hash"] = ""
        record["record_hash"] = _record_hash(record)
        validate_against_schema(record, MEMORY_SCHEMA)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n"
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, line.encode("utf-8"))
        finally:
            os.close(fd)
        atomic_write_text(self.head_path, json.dumps({"seq": record["seq"], "record_hash": record["record_hash"]}) + "\n")
        return record

    def latest_by_proposal(self) -> dict[str, dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for record in self.records():
            latest[record["proposal_id"]] = record
        return latest

    def round_for_components(self, components: Iterable[str]) -> int:
        """Annealing round for the edited components (canonical repo paths, never a proposer label):
        1 + the most distinct proposals on any of them since that component's last retained gain."""
        seen: dict[str, set[str]] = {c: set() for c in components}
        for record in self.records():
            touched = seen.keys() & set(record.get("files", []))
            retained_gain = (
                record["status"] == TERMINAL_CONFIRMED and record["disposition"] == "retain" and record["kind"] == "modify"
            )
            for component in touched:
                seen[component] = set() if retained_gain else seen[component] | {record["proposal_id"]}
        return 1 + max((len(ids) for ids in seen.values()), default=0)

    def relevant(self, *, target: str | None = None, paths: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        """Evidence-aware history for proposers: latest record per proposal touching target/paths."""
        out = []
        for record in self.latest_by_proposal().values():
            unfiltered = target is None and not paths
            if unfiltered or record["target"] == target or set(paths) & set(record.get("files", [])):
                out.append(record)
        return sorted(out, key=lambda r: r["seq"])

    def removal_candidates(self) -> list[dict[str, Any]]:
        """Applied components the evidence says to prune (regressed, no gain, or marked remove)."""
        out = []
        for record in self.latest_by_proposal().values():
            regressed = bool(record.get("commit")) and record["disposition"] == "remove"
            no_gain = record["status"] == TERMINAL_CONFIRMED and record["disposition"] == "revise"
            if regressed or no_gain:
                out.append(record)
        return sorted(out, key=lambda r: r["seq"])

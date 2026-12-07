"""Append-only, hash-chained improvement memory (one JSONL record per loop event).

Appends are serialized with an exclusive lock, so concurrent writers never chain onto the same
predecessor. ``memory.head.json`` holds the committed chain head; reading verifies the chain up to
it, so tail truncation of the log alone is detected.

Commit protocol (recoverable at every step, under the lock):

1. the head records an intent ``pending = {seq, record_hash, offset}`` next to the committed head
   (atomic replace; ``offset`` is the log size before the write);
2. the record line is appended to the log in full (short writes are completed, then fsynced);
3. the head is advanced to the new record and the intent cleared.

An interruption leaves either no trace (1 failed), a log ending at the committed head or at exactly
the pending record (2 or 3 failed: both are consistent states for readers), or a torn tail after
``offset`` that readers ignore. The next append rolls a fully written pending record forward and
truncates a torn tail; nothing committed is ever rewritten.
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
from threading import RLock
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


def _line(record: dict[str, Any]) -> bytes:
    return (json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _is_seq(value: Any, minimum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


class ImprovementMemory:
    """Append-only store. There is deliberately no update or delete API."""

    def __init__(self, repo_root: Path) -> None:
        self.path = repo_root / MEMORY_FILE
        self.head_path = repo_root / HEAD_FILE
        self.lock_path = repo_root / LOCK_FILE
        self._held = False
        self._mutex = RLock()

    @contextmanager
    def exclusive(self) -> Iterator[ImprovementMemory]:
        """Hold the append lock across a read-check-publish-append sequence (e.g. id reservation).

        Appends made through this instance inside the block reuse the held lock.
        """
        with self._mutex:
            if self._held:
                raise RuntimeError("Improvement memory lock is already held by this instance.")
            with _exclusive(self.lock_path):
                self._held = True
                try:
                    yield self
                finally:
                    self._held = False

    def records(self) -> list[dict[str, Any]]:
        """Load all records and verify the hash chain and the recorded head (raises on tampering)."""
        with self._mutex:
            if self._held:
                return self._state()[0]
            with self.exclusive():
                return self._state()[0]

    def _state(self) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """Committed records plus the interrupted-append repair still due (``None`` = consistent)."""
        head = self._head()
        data = self.path.read_bytes() if self.path.is_file() else b""
        if head is None:
            if data.strip():
                raise ValueError("Improvement memory head is missing (truncated or tampered memory state).")
            return [], None
        pending = head.get("pending")
        repair: dict[str, Any] | None = None
        if pending is not None:
            offset = pending["offset"]
            if len(data) < offset:
                raise ValueError("Improvement memory is shorter than its recorded head (truncated).")
            tail = data[offset:]
            out = self._chain(data[:offset])
            anchor = out[-1]["record_hash"] if out else _GENESIS
            if len(out) != head["seq"] or anchor != head["record_hash"]:
                raise ValueError("Improvement memory diverges from its recorded head (tampered).")
            record = self._tail_record(tail, out) if tail else None
            if record is not None and record["seq"] == pending["seq"] and record["record_hash"] == pending["record_hash"]:
                out.append(record)  # written in full before the interruption: committed
                repair = {"truncate": None}
            else:
                repair = {"truncate": offset if tail else None}  # never written, or torn: not committed
            return out, repair
        out = self._chain(data)
        seq = head["seq"]
        if len(out) < seq or (seq and out[seq - 1]["record_hash"] != head["record_hash"]):
            raise ValueError("Improvement memory is shorter than or diverges from its recorded head (truncated).")
        if pending is not None or len(out) != seq:
            raise ValueError("Improvement memory extends beyond its recorded head (tampered).")
        return out, repair

    @staticmethod
    def _tail_record(tail: bytes, chain: list[dict[str, Any]]) -> dict[str, Any] | None:
        """The single complete record line chaining onto ``chain``, or ``None`` if torn or invalid."""
        if tail.count(b"\n") != 1 or not tail.endswith(b"\n"):
            return None
        try:
            record = json.loads(tail.decode("utf-8"))
            validate_against_schema(record, MEMORY_SCHEMA)
        except ValueError:
            return None
        prev = chain[-1]["record_hash"] if chain else _GENESIS
        if record["seq"] != len(chain) + 1 or record["prev_hash"] != prev or _record_hash(record) != record["record_hash"]:
            return None
        return dict(record)

    def _head(self) -> dict[str, Any] | None:
        if not self.head_path.is_file():
            return None
        head = json.loads(self.head_path.read_text(encoding="utf-8"))
        pending = head.get("pending") if isinstance(head, dict) else None
        if (not isinstance(head, dict) or not _is_seq(head.get("seq"), 0)
                or not isinstance(head.get("record_hash"), str)
                or (head["seq"] == 0 and head["record_hash"] != _GENESIS)
                or not (pending is None or (
                    isinstance(pending, dict) and _is_seq(pending.get("seq"), head["seq"] + 1)
                    and pending["seq"] == head["seq"] + 1 and isinstance(pending.get("record_hash"), str)
                    and _is_seq(pending.get("offset"), 0)))):
            raise ValueError("Malformed improvement memory head.")
        return head

    def _chain(self, data: bytes) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        prev = _GENESIS
        for lineno, line in enumerate(data.decode("utf-8").splitlines(), start=1):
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
        """Validate, chain, and append one record under the lock (O_APPEND; never rewrites committed lines)."""
        with self._mutex:
            if self._held:
                return self._append_locked(entry)
            with self.exclusive():
                return self._append_locked(entry)

    def _write_head(self, seq: int, record_hash: str, pending: dict[str, Any] | None = None) -> None:
        head: dict[str, Any] = {"seq": seq, "record_hash": record_hash}
        if pending is not None:
            head["pending"] = pending
        atomic_write_text(self.head_path, json.dumps(head, sort_keys=True) + "\n")

    def _append_locked(self, entry: dict[str, Any]) -> dict[str, Any]:
        existing, repair = self._state()
        if repair is not None:  # recover an interrupted append before chaining onto it
            if repair["truncate"] is not None:
                os.truncate(self.path, repair["truncate"])
            self._write_head(len(existing), existing[-1]["record_hash"] if existing else _GENESIS)
        record = dict(entry)
        record["seq"] = len(existing) + 1
        record["recorded_at"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        record["prev_hash"] = existing[-1]["record_hash"] if existing else _GENESIS
        record["record_hash"] = ""
        record["record_hash"] = _record_hash(record)
        validate_against_schema(record, MEMORY_SCHEMA)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        offset = self.path.stat().st_size if self.path.is_file() else 0
        self._write_head(len(existing), record["prev_hash"],
                         {"seq": record["seq"], "record_hash": record["record_hash"], "offset": offset})
        payload = _line(record)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            written = 0
            while written < len(payload):  # os.write may return a short count
                n = os.write(fd, payload[written:])
                if n <= 0:
                    raise OSError("Improvement memory append wrote no bytes.")
                written += n
            os.fsync(fd)
        finally:
            os.close(fd)
        self._write_head(record["seq"], record["record_hash"])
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

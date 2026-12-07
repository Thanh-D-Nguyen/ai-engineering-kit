"""Append-only, hash-chained improvement memory (one JSONL record per loop event)."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aek.core.schemas import validate_against_schema
from aek.improve.policy import IMPROVE_DIR

MEMORY_FILE = IMPROVE_DIR / "memory.jsonl"
MEMORY_SCHEMA = "improve-memory-record"
_GENESIS = "0" * 64
TERMINAL_CONFIRMED = "confirmed"


def _canonical(record: dict[str, Any]) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _record_hash(record: dict[str, Any]) -> str:
    body = {k: v for k, v in record.items() if k != "record_hash"}
    return hashlib.sha256(_canonical(body)).hexdigest()


class ImprovementMemory:
    """Append-only store. There is deliberately no update or delete API."""

    def __init__(self, repo_root: Path) -> None:
        self.path = repo_root / MEMORY_FILE

    def records(self) -> list[dict[str, Any]]:
        """Load all records and verify the hash chain (raises on tampering)."""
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
        """Validate, chain, and append one record (O_APPEND; never rewrites prior lines)."""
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
        return record

    def latest_by_proposal(self) -> dict[str, dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for record in self.records():
            latest[record["proposal_id"]] = record
        return latest

    def round_for_target(self, target: str) -> int:
        """Annealing round: 1 + distinct proposals on ``target`` since its last confirmed improvement."""
        seen: list[str] = []
        for record in self.records():
            if record["target"] != target:
                continue
            if record["status"] == TERMINAL_CONFIRMED:
                seen = []
                continue
            if record["proposal_id"] not in seen:
                seen.append(record["proposal_id"])
        return len(seen) + 1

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

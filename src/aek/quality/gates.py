"""Pack-agnostic quality gate evidence persistence, check caching, and fail-closed aggregation."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aek.core.io import atomic_write_json, ensure_repo_contained_path
from aek.core.schemas import validate_against_schema
from aek.core.state import sha256_text
from aek.quality.runner import redact_check_text, run_deterministic_check

CACHE_FORMAT = sha256_text("engineering-check-v2")


@dataclass(frozen=True)
class SemanticUpdate:
    """Explicit semantic review status update from CLI."""

    gate_id: str
    status: str
    reviewer: str | None = None
    evidence_refs: tuple[str, ...] = ()
    notes: str | None = None


@dataclass(frozen=True)
class HumanDecisionUpdate:
    """Explicit human decision recording from CLI."""

    gate_id: str
    status: str
    decision: str | None = None
    rationale: str | None = None
    approver: str | None = None
    recorded_via: str = "non-interactive"


EvidenceValidator = Callable[[dict[str, Any]], None]


def load_evidence_file(
    repo_root: Path,
    path: Path | str,
    *,
    schema_name: str | None = None,
    validator: EvidenceValidator | None = None,
) -> dict[str, Any] | None:
    """Load a repository-contained JSON evidence file if present, optionally validating it."""
    target = ensure_repo_contained_path(repo_root, path, label=str(path))
    if not target.is_file():
        return None
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Evidence file {target} must contain a JSON object.")
    if validator is not None:
        validator(data)
    elif schema_name is not None:
        validate_against_schema(data, schema_name)
    return data


def save_evidence_file(
    repo_root: Path,
    path: Path | str,
    evidence: dict[str, Any],
    *,
    schema_name: str | None = None,
    validator: EvidenceValidator | None = None,
) -> Path:
    """Optionally validate and atomically persist a repository-contained JSON evidence file."""
    if validator is not None:
        validator(evidence)
    elif schema_name is not None:
        validate_against_schema(evidence, schema_name)
    target = ensure_repo_contained_path(repo_root, path, label=str(path))
    atomic_write_json(target, evidence)
    return target


def execute_deterministic_check_entry(
    repo_root: Path,
    check_spec: dict[str, Any],
    *,
    required: bool,
    inputs_fingerprint: dict[str, str],
    prior_entry: dict[str, Any] | None = None,
    no_cache: bool = False,
) -> dict[str, Any]:
    """Execute ``check_spec`` or reuse a matching cached PASS entry."""
    if (
        not no_cache
        and inputs_fingerprint.get("aek:cacheable") == CACHE_FORMAT
        and inputs_fingerprint.get("aek:cache_format") == CACHE_FORMAT
        and prior_entry is not None
        and prior_entry.get("status") == "PASS"
        and prior_entry.get("inputs_fingerprint") == inputs_fingerprint
    ):
        reused = dict(prior_entry)
        reused["required"] = required
        reused["cached"] = True
        return reused

    res = run_deterministic_check(repo_root, check_spec)
    return {
        "id": check_spec["id"],
        "kind": check_spec["kind"],
        "required": required,
        "status": res.status,
        "command": redact_check_text(check_spec["command"], check_spec),
        "exit_code": res.exit_code,
        "duration_ms": res.duration_ms,
        "executed_at": res.executed_at,
        "output_tail": res.output_tail,
        "reason": res.reason,
        "cached": False,
        "inputs_fingerprint": inputs_fingerprint,
    }


def _effective_gate_status(item: dict[str, Any]) -> str:
    if item.get("recorded_via") == "non-interactive":
        return "NOT_RUN"
    return str(item["status"])


def aggregate_overall_status(
    deterministic: list[dict[str, Any]],
    semantic: list[dict[str, Any]],
    human_decisions: list[dict[str, Any]],
    stale: bool,
) -> str:
    """Compute fail-closed ``overall_status`` across all three verification categories."""
    all_items = [*deterministic, *semantic, *human_decisions]
    if not all_items:
        return "NOT_RUN"

    req_items = [item for item in all_items if item.get("required", True)]
    if any(_effective_gate_status(item) == "FAIL" for item in req_items):
        return "FAIL"

    has_incomplete_required = any(
        _effective_gate_status(item) in ("NOT_RUN", "PARTIAL") for item in req_items
    )
    any_pass_or_partial = any(
        _effective_gate_status(item) in ("PASS", "PARTIAL") for item in all_items
    )

    if has_incomplete_required or stale:
        return "PARTIAL" if any_pass_or_partial else "NOT_RUN"

    return "PASS"


def exit_code_for_status(overall_status: str) -> int:
    """Return CLI exit code: 0 only for PASS, 1 for FAIL, 2 for PARTIAL or NOT_RUN."""
    if overall_status == "PASS":
        return 0
    if overall_status == "FAIL":
        return 1
    return 2

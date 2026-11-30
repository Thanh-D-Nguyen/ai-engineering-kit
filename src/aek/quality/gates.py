"""Pack-agnostic quality gate evidence persistence, check caching, and fail-closed aggregation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aek.core.io import atomic_write_json, ensure_repo_contained_path
from aek.core.schemas import validate_against_schema
from aek.core.state import task_dir
from aek.quality.runner import run_deterministic_check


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


def evidence_file_path(repo_root: Path, task_id: str) -> Path:
    """Return the repository-contained ``.aek/tasks/<task_id>/evidence.json`` path."""
    return ensure_repo_contained_path(
        repo_root,
        task_dir(repo_root, task_id) / "evidence.json",
        label=f".aek/tasks/{task_id}/evidence.json",
    )


def load_evidence(repo_root: Path, task_id: str) -> dict[str, Any] | None:
    """Load existing ``evidence.json`` if present, validating against schema."""
    path = evidence_file_path(repo_root, task_id)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    validate_against_schema(data, "evidence")
    return data


def save_evidence(repo_root: Path, evidence: dict[str, Any]) -> Path:
    """Validate and atomically persist ``.aek/tasks/<task_id>/evidence.json``."""
    validate_against_schema(evidence, "evidence")
    path = evidence_file_path(repo_root, evidence["task_id"])
    atomic_write_json(path, evidence)
    return path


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
        "command": check_spec["command"],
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

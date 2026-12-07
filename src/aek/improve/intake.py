"""Failure intake: turn evolve-suite eval runs into a proposer-visible failure bundle."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aek.core.io import redact_secrets
from aek.core.schemas import validate_against_schema
from aek.eval.validate import validate_eval_run
from aek.improve.heldout import HeldOutStore, deterministic_leak_count

BUNDLE_SCHEMA = "improve-failure-bundle"
_EXCERPT_BYTES = 4000


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _excerpt(run_dir: Path, trial: dict[str, Any], heldout: HeldOutStore) -> str | None:
    """Tail of the trial's recorded agent output, if stored inside the run dir and free of held-out content."""
    artifacts = trial.get("artifacts") or {}
    for key in ("transcript_path",):
        rel = artifacts.get(key)
        if not isinstance(rel, str) or not rel:
            continue
        candidate = (run_dir / rel).resolve()
        try:
            candidate.relative_to(run_dir.resolve())
        except ValueError:
            continue
        if candidate.is_file():
            text = redact_secrets(candidate.read_text(encoding="utf-8", errors="replace")[-_EXCERPT_BYTES:])
            return None if deterministic_leak_count(text, heldout) else text
    return None


def build_failure_bundle(
    run_paths: Sequence[Path], *, arm: str, heldout: HeldOutStore | None,
) -> dict[str, Any]:
    """Collect failed trials. Runs containing any held-out task are refused (never proposer-visible)."""
    if heldout is None:
        raise ValueError("Failure intake requires the held-out store to prove no held-out task leaks.")
    runs: list[dict[str, str]] = []
    failures: list[dict[str, Any]] = []
    for n, path in enumerate(run_paths, start=1):
        # Refusals name the run by position only: a filename or a validator diagnostic may carry
        # held-out content (proposer-safe projection, as for gate reasons).
        try:
            raw = path.read_bytes()
            data = validate_eval_run(json.loads(raw.decode("utf-8")))
        except (OSError, ValueError):
            raise ValueError(f"Eval run #{n} could not be loaded or schema-validated (details withheld).") from None
        if any(str(t["task_id"]) in heldout.task_ids for t in data["trials"]):
            raise ValueError(f"Eval run #{n} contains held-out tasks; it cannot feed the proposer.")
        runs.append({"run_id": data["run_id"], "sha256": hashlib.sha256(raw).hexdigest()})
        for trial in data["trials"]:
            if trial["arm"] != arm:
                continue
            outcomes = trial["outcomes"]
            if outcomes["acceptance_status"] == "PASS" and outcomes["regression_status"] in ("PASS", "NOT_APPLICABLE"):
                continue
            failures.append({
                "eval_run_id": data["run_id"],
                "task_id": trial["task_id"],
                "trial_index": trial["trial_index"],
                "acceptance_status": outcomes["acceptance_status"],
                "regression_status": outcomes["regression_status"],
                "excerpt": _excerpt(path.parent, trial, heldout),
            })
    bundle = {
        "schema_version": "1.0",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "arm": arm,
        "eval_runs": runs,
        "failures": failures,
    }
    validate_against_schema(bundle, BUNDLE_SCHEMA)
    return bundle


def load_failure_bundle(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    validate_against_schema(data, BUNDLE_SCHEMA)
    return data

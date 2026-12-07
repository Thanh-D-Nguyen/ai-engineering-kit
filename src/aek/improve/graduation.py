"""Capability -> regression graduation for eval fixture tasks (saturated capability tasks graduate)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aek.core.io import atomic_write_text
from aek.eval.spec import EvalFixtureSpec
from aek.improve.policy import IMPROVE_DIR
from aek.improve.stats import task_outcomes

GRADUATIONS_FILE = IMPROVE_DIR / "graduations.json"


def _ledger(repo_root: Path) -> dict[str, Any]:
    path = repo_root / GRADUATIONS_FILE
    if not path.is_file():
        return {"graduated": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("graduated"), list):
        raise ValueError("Malformed graduation ledger.")
    return data


def effective_suite(repo_root: Path, fixture_name: str, task_id: str, declared: str) -> str:
    """Declared suite tag, overridden to 'regression' once the task has graduated."""
    for entry in _ledger(repo_root)["graduated"]:
        if entry["fixture"] == fixture_name and entry["task_id"] == task_id:
            return "regression"
    return declared


def balance_report(fixture: EvalFixtureSpec) -> dict[str, Any]:
    """Should / should-not balance; capability tasks lacking a counterpart are listed."""
    should = [t.task_id for t in fixture.tasks if t.polarity == "should"]
    should_not = [t.task_id for t in fixture.tasks if t.polarity == "should-not"]
    unpaired = [t.task_id for t in fixture.tasks if t.suite == "capability" and t.counterpart is None]
    return {"should": len(should), "should_not": len(should_not), "capability_without_counterpart": unpaired}


def graduation_candidates(
    repo_root: Path, fixture: EvalFixtureSpec, runs: Sequence[dict[str, Any]], *, arm: str, min_runs: int,
) -> list[dict[str, Any]]:
    """Capability tasks that passed every trial in at least ``min_runs`` runs (and never failed)."""
    if min_runs < 1:
        raise ValueError("min_runs must be >= 1")
    out = []
    for task in fixture.tasks:
        if effective_suite(repo_root, fixture.fixture_name, task.task_id, task.suite) != "capability":
            continue
        seen = 0
        saturated = True
        for run in runs:
            trials = task_outcomes(run, arm).get(task.task_id)
            if not trials:
                continue
            seen += 1
            saturated = saturated and all(trials)
        if saturated and seen >= min_runs:
            out.append({
                "fixture": fixture.fixture_name,
                "task_id": task.task_id,
                "runs": seen,
                "has_reference_solution": task.reference_solution is not None,
            })
    return out


def record_graduations(repo_root: Path, candidates: Sequence[dict[str, Any]]) -> Path:
    """Append graduated tasks to the ledger (never removes earlier graduations)."""
    ledger = _ledger(repo_root)
    known = {(e["fixture"], e["task_id"]) for e in ledger["graduated"]}
    stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    for cand in candidates:
        if (cand["fixture"], cand["task_id"]) not in known:
            ledger["graduated"].append({**cand, "graduated_at": stamp})
    path = repo_root / GRADUATIONS_FILE
    atomic_write_text(path, json.dumps(ledger, indent=2) + "\n")
    return path

"""Capability -> regression graduation for eval fixture tasks (saturated capability tasks graduate).

Graduation is an evidence consumer like the gates: its runs must pass the shared admissibility
checks (``aek.improve.evidence.evidence_set_reasons``), and every ledger decision is bound to the
fixture revision and the exact task definition it was measured on.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aek.core.io import atomic_write_text
from aek.eval.spec import EvalFixtureSpec, fixture_fingerprint
from aek.improve.errors import LoopError
from aek.improve.evidence import (
    GRADUATIONS_FILE,
    LEDGER_BINDING,
    _effective_suite,
    effective_suite,
    evidence_set_reasons,
    graduation_ledger,
    visible_inventory,
)
from aek.improve.gitops import is_git_checkout, package_digest_at
from aek.improve.memory import _exclusive
from aek.improve.stats import task_outcomes

__all__ = [
    "GRADUATIONS_FILE",
    "balance_report",
    "effective_suite",
    "graduation_candidates",
    "record_graduations",
]

RunSnapshot = tuple[Mapping[str, Any], str]  # schema-validated run + SHA-256 of its exact file bytes


def balance_report(fixture: EvalFixtureSpec) -> dict[str, Any]:
    """Should / should-not balance; capability tasks lacking a counterpart are listed."""
    should = [t.task_id for t in fixture.tasks if t.polarity == "should"]
    should_not = [t.task_id for t in fixture.tasks if t.polarity == "should-not"]
    unpaired = [t.task_id for t in fixture.tasks if t.suite == "capability" and t.counterpart is None]
    return {"should": len(should), "should_not": len(should_not), "capability_without_counterpart": unpaired}


def graduation_candidates(
    repo_root: Path, fixture: EvalFixtureSpec, runs: Sequence[RunSnapshot], *, arm: str, min_runs: int,
) -> list[dict[str, Any]]:
    """Capability tasks that passed every trial in each of at least ``min_runs`` admissible runs.

    Runs must be distinct, complete REAL runs of the current HEAD source on this fixture's exact
    inputs, with one shared setup. Graduating every remaining capability task is refused: the evolve
    suite must be replenished with new capability tasks first.
    """
    if min_runs < 1:
        raise ValueError("min_runs must be >= 1")
    if not is_git_checkout(repo_root):
        raise LoopError("git checkout required to bind graduation evidence to the current AEK source (fail-closed)")
    fingerprint = fixture_fingerprint(fixture)
    evolve = visible_inventory(repo_root, fixture, fingerprint)["evolve"]
    reasons = evidence_set_reasons(runs, evolve, arm, package_digest_at(repo_root, "HEAD"), what="graduation")
    if reasons:
        raise LoopError("Graduation evidence refused: " + "; ".join(reasons))
    if len(runs) < min_runs:
        return []
    outcomes = [task_outcomes(dict(run), arm) for run, _ in runs]
    out = []
    for task in fixture.tasks:
        if task.task_id not in evolve.task_ids or not all(all(o[task.task_id]) for o in outcomes):
            continue
        out.append({
            "fixture": fixture.fixture_name,
            "task_id": task.task_id,
            "base_commit": fixture.base_commit,
            "resolved_commit": fingerprint["resolved_commit"],
            "definition_sha256": fingerprint["tasks"][task.task_id]["definition_sha256"],
            "fixture_digest": fingerprint["fixture_digest"],
            "runs": len(runs),
            "run_sha256": sorted(sha for _, sha in runs),
            "has_reference_solution": task.reference_solution is not None,
        })
    if out and {c["task_id"] for c in out} == evolve.task_ids:
        raise LoopError(
            "Graduating every remaining capability task would leave no evolve suite: add new capability "
            "tasks to the fixture (replenish the evolve suite) before graduating the last ones.",
        )
    return out


def record_graduations(
    repo_root: Path, candidates: Sequence[Mapping[str, Any]], *, fixture: EvalFixtureSpec,
) -> Path:
    """Validate and append candidates against the current ledger in one transaction."""
    fingerprint = fixture_fingerprint(fixture)
    expected = {
        (fixture.fixture_name, task.task_id, fingerprint["resolved_commit"],
         fingerprint["tasks"][task.task_id]["definition_sha256"])
        for task in fixture.tasks if task.suite == "capability"
    }
    path = repo_root / GRADUATIONS_FILE
    with _exclusive(path.with_suffix(".lock")):
        ledger = graduation_ledger(repo_root)
        known = {tuple(e.get(k) for k in LEDGER_BINDING) for e in ledger["graduated"] if isinstance(e, dict)}
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        for cand in candidates:
            key = tuple(cand.get(k) for k in LEDGER_BINDING)
            if not all(isinstance(v, str) and v for v in key) or key not in expected:
                raise ValueError("Graduation entries must bind fixture, task, fixture revision and task definition.")
            if key not in known:
                ledger["graduated"].append({**cand, "graduated_at": stamp})
                known.add(key)
        if not any(_effective_suite(ledger, fingerprint, t.task_id, t.suite) == "capability" for t in fixture.tasks):
            raise LoopError("Graduation would leave no evolve suite: replenish the evolve suite first.")
        atomic_write_text(path, json.dumps(ledger, indent=2) + "\n")
    return path

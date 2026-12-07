"""Evidence admissibility: which eval runs may feed the gates, and the noise floor they rely on.

A run is admissible only if it is REAL, records the AEK source it executed and its experiment inputs
(a self-consistent fixture fingerprint equal to the expected one), covers the suite's complete task
inventory (graduated tasks included in regression) with exactly trials 1..k per task, and every
trial actually ran its applicable checks. Reasons never name held-out tasks.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aek.eval.spec import EvalFixtureSpec, fixture_digest
from aek.improve.errors import LoopError
from aek.improve.graduation import effective_suite
from aek.improve.heldout import HeldOutStore
from aek.improve.policy import ImprovePolicy

# Controls that must be identical between compared runs (aek_version may differ).
HELD_CONSTANT = (
    "agent_name", "agent_version", "model_id", "reasoning_effort", "timeout_seconds",
    "max_turns", "budget_limit_usd", "trials_per_arm",
)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class SuiteInventory:
    """Expected task inventory of one suite and the fixture fingerprint its runs must carry."""

    name: str
    task_ids: frozenset[str]
    fixture_digest: str
    other_visible: frozenset[str] = frozenset()  # tasks of the sibling visible suite (same fixture)


def visible_inventory(
    repo_root: Path, fixture: EvalFixtureSpec, fingerprint: Mapping[str, Any],
) -> dict[str, SuiteInventory]:
    """Evolve = capability tasks; regression = declared + graduated regression tasks."""
    evolve: set[str] = set()
    regression: set[str] = set()
    for task in fixture.tasks:
        suite = effective_suite(repo_root, fixture.fixture_name, task.task_id, task.suite)
        (regression if suite == "regression" else evolve).add(task.task_id)
    if not evolve or not regression:
        raise LoopError("Eval fixture must define capability (evolve) and regression tasks.")
    digest = str(fingerprint["fixture_digest"])
    return {
        "evolve": SuiteInventory("evolve", frozenset(evolve), digest, frozenset(regression)),
        "regression": SuiteInventory("regression", frozenset(regression), digest, frozenset(evolve)),
    }


def expected_inventory(
    repo_root: Path, fixture: EvalFixtureSpec, fingerprint: Mapping[str, Any], heldout: HeldOutStore,
    heldout_fixture_digest: str,
) -> dict[str, SuiteInventory]:
    """Visible suites plus held-out = the whole store, run from the operator's locked held-out fixture."""
    inventory = visible_inventory(repo_root, fixture, fingerprint)
    if (inventory["evolve"].task_ids | inventory["regression"].task_ids) & heldout.task_ids:
        raise LoopError("Eval fixture contains held-out tasks; held-out tasks must stay hidden.")
    return {**inventory, "heldout": SuiteInventory("heldout", heldout.task_ids, heldout_fixture_digest)}


def experiment_reasons(run: Mapping[str, Any], inventory: SuiteInventory) -> list[str]:
    """The run's recorded experiment inputs are self-consistent and are the expected fixture's."""
    label = inventory.name
    exp = run.get("experiment")
    if not isinstance(exp, Mapping):
        return [f"{label}: run does not record its experiment inputs (experiment)"]
    reasons = []
    if fixture_digest(dict(exp)) != exp["fixture_digest"]:
        reasons.append(f"{label}: recorded experiment inputs are internally inconsistent")
    elif exp["fixture_digest"] != inventory.fixture_digest:
        reasons.append(f"{label}: run used different fixture inputs (manifest, prompts, graders or hidden files)")
    if not str(exp["resolved_commit"]).startswith(str(exp["base_commit"])):
        reasons.append(f"{label}: resolved fixture commit does not match the fixture's base commit")
    return reasons


def trial_complete(trial: Mapping[str, Any]) -> bool:
    """Applicable checks ran and no infrastructure error/timeout (else the trial is not evidence)."""
    outcomes = trial["outcomes"]
    runner = trial.get("runner")
    return (
        outcomes["acceptance_status"] != "NOT_RUN"
        and outcomes["regression_status"] != "NOT_RUN"
        and isinstance(runner, Mapping)
        and runner.get("infra_error") is False
        and not runner.get("timed_out")
    )


def run_reasons(run: Mapping[str, Any], inventory: SuiteInventory, arm: str) -> list[str]:
    """Why ``run`` is not admissible evidence for ``inventory`` (empty = admissible)."""
    label = inventory.name
    reasons: list[str] = []
    if run["run_mode"] != "REAL":
        reasons.append(f"{label}: run is not REAL (dry runs are never comparative evidence)")
    if not isinstance(run.get("aek_source"), Mapping):
        reasons.append(f"{label}: run does not record the AEK source it executed (aek_source)")
    reasons += experiment_reasons(run, inventory)
    recorded = run.get("experiment")
    exp: Mapping[str, Any] = recorded if isinstance(recorded, Mapping) else {}
    trials = [t for t in run["trials"] if t["arm"] == arm]
    snapshots = {(t["fixture_name"], t["base_commit"]) for t in trials}
    if snapshots != {(exp.get("fixture_name"), exp.get("base_commit"))}:
        reasons.append(f"{label}: trials do not come from the expected fixture snapshot")
    seen = {str(t["task_id"]) for t in trials}
    missing = len(inventory.task_ids - seen)
    unexpected = len(seen - inventory.task_ids - inventory.other_visible)
    if missing or unexpected:
        detail = "" if label == "heldout" else f" ({missing} missing, {unexpected} unexpected)"
        reasons.append(f"{label}: task inventory incomplete{detail}")
    k = int(run["controls"]["trials_per_arm"])
    indices: dict[str, list[int]] = {}
    for trial in trials:
        if trial["task_id"] in inventory.task_ids:
            indices.setdefault(str(trial["task_id"]), []).append(int(trial["trial_index"]))
    if any(sorted(v) != list(range(1, k + 1)) for v in indices.values()):
        reasons.append(f"{label}: trials are not exactly 1..{k} per task (duplicate or missing trials)")
    incomplete = sum(1 for t in trials if t["task_id"] in inventory.task_ids and not trial_complete(t))
    if incomplete:
        reasons.append(f"{label}: {incomplete} trial(s) incomplete (check NOT_RUN, infrastructure error or timeout)")
    return reasons


def restrict(run: Mapping[str, Any], inventory: SuiteInventory) -> dict[str, Any]:
    """The run limited to the suite's own tasks (a full-fixture run may serve evolve and regression)."""
    return {**run, "trials": [t for t in run["trials"] if t["task_id"] in inventory.task_ids]}


def source_digest(run: Mapping[str, Any]) -> str | None:
    source = run.get("aek_source")
    return source.get("package_digest") if isinstance(source, Mapping) else None


def held_constant(run: Mapping[str, Any]) -> dict[str, Any]:
    return {key: run["controls"].get(key) for key in HELD_CONSTANT}


def setup_reasons(baseline: Mapping[str, Any], candidate: Mapping[str, Any]) -> list[str]:
    """Compared runs must share held-constant controls and the exact experiment inputs."""
    reasons = [
        f"held-constant control '{key}' differs between baseline and candidate"
        for key in HELD_CONSTANT if baseline["controls"].get(key) != candidate["controls"].get(key)
    ]
    if baseline.get("experiment") != candidate.get("experiment"):
        reasons.append(
            "experiment inputs (fixture inputs, resolved commit, profile, adapter or permission mode) "
            "differ between baseline and candidate"
        )
    return reasons


def noise_run_reasons(runs: Sequence[Mapping[str, Any]], inventory: SuiteInventory, arm: str, digest: str) -> list[str]:
    """A/A repeats: >=2 distinct complete REAL runs of the same unchanged snapshot with matching controls."""
    reasons: list[str] = []
    if len(runs) < 2:
        reasons.append("noise floor needs at least 2 repeat runs of the unchanged pack")
    if len({r["run_id"] for r in runs}) != len(runs):
        reasons.append("noise repeat runs must be distinct eval runs")
    for run in runs:
        reasons += run_reasons(run, inventory, arm)
    if {source_digest(r) for r in runs} != {digest}:
        reasons.append("noise repeat runs must all execute the current unchanged AEK source (HEAD)")
    if any(setup_reasons(runs[0], r) for r in runs[1:]):
        reasons.append("noise repeat runs differ in held-constant controls or experiment inputs")
    return list(dict.fromkeys(reasons))


def validate_noise_record(data: Mapping[str, Any], policy: ImprovePolicy) -> float:
    """Re-check a stored noise floor before use; returns the floor or raises ``LoopError``."""
    floor = data.get("noise_floor")
    if not isinstance(floor, (int, float)) or isinstance(floor, bool):
        floor = math.nan
    valid = (
        math.isfinite(floor) and policy.min_noise_floor <= floor <= 1
        and data.get("arm") == policy.arm
        and isinstance(data.get("package_digest"), str) and bool(_HEX64.match(data["package_digest"]))
        and isinstance(data.get("fixture_digest"), str) and bool(_HEX64.match(data["fixture_digest"]))
        and isinstance(data.get("controls"), dict) and isinstance(data.get("experiment"), dict)
        and isinstance(data.get("runs"), list) and len(data["runs"]) >= 2
        and all(isinstance(r, dict) and isinstance(r.get("sha256"), str) and _HEX64.match(r["sha256"])
                for r in data["runs"])
        and len({r["sha256"] for r in data["runs"]}) == len(data["runs"])
    )
    if not valid:
        raise LoopError("Stored noise floor is malformed or was estimated for another arm/policy: re-run 'noise'.")
    return float(floor)


def noise_provenance_reasons(data: Mapping[str, Any], *, package_digest: str, baseline: Mapping[str, Any]) -> list[str]:
    """The stored floor was measured on the evaluated baseline source, fixture inputs and setup."""
    reasons = []
    if data["package_digest"] != package_digest:
        reasons.append("noise floor was not measured on the evaluated baseline AEK source: re-run 'noise'")
    if data["fixture_digest"] != (baseline.get("experiment") or {}).get("fixture_digest"):
        reasons.append("noise floor was measured on different eval fixture inputs")
    if data["controls"] != held_constant(baseline) or data["experiment"] != baseline.get("experiment"):
        reasons.append("noise floor was measured under different held-constant controls or experiment inputs")
    return reasons

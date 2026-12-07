"""Screening (allowlist, budget, leakage, noise floor, complexity) and evaluation gates."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from aek.improve.heldout import HeldOutStore, LeakageCritic, screen_leakage
from aek.improve.policy import ImprovePolicy
from aek.improve.proposal import Proposal, check_budget, check_complexity, check_paths
from aek.improve.stats import (
    geometric_mean,
    paired_effect,
    suite_pass_metrics,
    task_outcomes,
)

REQUIRED_SUITES = ("evolve", "regression", "heldout")
# Controls that must be identical between baseline and candidate runs (aek_version may differ).
_HELD_CONSTANT = (
    "agent_name", "agent_version", "model_id", "reasoning_effort", "timeout_seconds",
    "max_turns", "budget_limit_usd", "trials_per_arm",
)


@dataclass
class ScreeningResult:
    passed: bool
    reasons: list[str]
    budget: dict[str, int]
    complexity: dict[str, Any]
    noise_floor: float | None
    removal_candidates: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "reasons": self.reasons,
            "budget": self.budget,
            "complexity": self.complexity,
            "noise_floor": self.noise_floor,
            "removal_candidates": self.removal_candidates,
        }


def screen(
    proposal: Proposal,
    *,
    repo_root: Path,
    policy: ImprovePolicy,
    round_no: int,
    heldout: HeldOutStore | None,
    noise_floor: float | None,
    failure_bundle: Mapping[str, Any] | None = None,
    critic: LeakageCritic | None = None,
    git_paths: Sequence[str] | None = None,
    removal_candidates: Sequence[str] = (),
) -> ScreeningResult:
    """Deterministic, fail-closed pre-eval screen. Any reason rejects the proposal."""
    reasons = check_paths(proposal, policy)
    if git_paths is not None and set(git_paths) != set(proposal.diff.paths):
        reasons.append("diff paths disagree with 'git apply --numstat' (malformed or smuggled header)")
    budget = policy.budget_for_round(round_no)
    reasons += check_budget(proposal, budget)
    reasons += screen_leakage(proposal.proposer_text(), heldout, critic)
    if noise_floor is None:
        reasons.append("noise floor not estimated: run 'aek improve noise' first (fail-closed)")
    elif proposal.kind == "modify" and proposal.predicted_delta <= noise_floor:
        reasons.append(
            f"claimed effect {proposal.predicted_delta:+.4f} is not above the noise floor {noise_floor:.4f}"
        )
    complexity_reasons, complexity = check_complexity(proposal, repo_root, policy)
    reasons += complexity_reasons
    if failure_bundle is not None:
        known = {(f["eval_run_id"], f["task_id"]) for f in failure_bundle["failures"]}
        for ev in proposal.data["evidence"]:
            if (ev["eval_run_id"], ev["task_id"]) not in known:
                reasons.append(f"evidence citation not found in failure bundle: {ev['eval_run_id']}/{ev['task_id']}")
    return ScreeningResult(
        passed=not reasons,
        reasons=reasons,
        budget={"round": budget.round, "max_files": budget.max_files, "max_changed_lines": budget.max_changed_lines},
        complexity=complexity,
        noise_floor=noise_floor,
        removal_candidates=list(removal_candidates),
    )


def check_controls(baseline: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
    reasons = []
    for key in _HELD_CONSTANT:
        if baseline["controls"].get(key) != candidate["controls"].get(key):
            reasons.append(f"held-constant control '{key}' differs between baseline and candidate")
    if baseline["run_id"] == candidate["run_id"]:
        reasons.append("baseline and candidate must be distinct eval runs")
    return reasons


@dataclass
class EvaluationResult:
    verdict: str  # eligible | vetoed | below_noise_floor | not_run
    reasons: list[str]
    observed: dict[str, Any] | None
    suite_floors: dict[str, bool]
    visible_metrics: dict[str, Any]
    aggregate: dict[str, float] | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "reasons": self.reasons,
            "observed_effect": self.observed,
            "suite_floors": self.suite_floors,
            "metrics": self.visible_metrics,
            "aggregate_geometric_mean": self.aggregate,
        }


def evaluate(
    suites: Mapping[str, tuple[dict[str, Any], dict[str, Any]]],
    *,
    policy: ImprovePolicy,
    noise_floor: float | None,
) -> EvaluationResult:
    """Paired A/B gates. Order: completeness -> controls -> regression veto -> per-suite floors -> effect.

    Held-out results are reduced to a single boolean floor; no held-out task ids or rates are returned.
    """
    missing = [s for s in REQUIRED_SUITES if s not in suites]
    if missing or noise_floor is None:
        why = [f"missing suite run(s): {', '.join(missing)}"] if missing else []
        if noise_floor is None:
            why.append("noise floor not estimated")
        return EvaluationResult("not_run", why, None, {}, {}, None)

    reasons: list[str] = []
    for name in REQUIRED_SUITES:
        reasons += [f"{name}: {r}" for r in check_controls(*suites[name])]
    if reasons:
        return EvaluationResult("not_run", reasons, None, {}, {}, None)

    outcomes = {
        name: (task_outcomes(base, policy.arm), task_outcomes(cand, policy.arm))
        for name, (base, cand) in suites.items() if name in REQUIRED_SUITES
    }
    for name, (old, new) in outcomes.items():
        if not old or not new:
            reasons.append(f"{name}: no '{policy.arm}' trials in baseline or candidate run")
        elif set(old) != set(new):
            reasons.append(f"{name}: baseline and candidate cover different task sets")
    if reasons:
        return EvaluationResult("not_run", reasons, None, {}, {}, None)

    visible = {
        name: {
            "baseline": suite_pass_metrics(outcomes[name][0], policy.pass_k),
            "candidate": suite_pass_metrics(outcomes[name][1], policy.pass_k),
        }
        for name in ("evolve", "regression")
    }
    rates = {
        name: (
            suite_pass_metrics(old, policy.pass_k)["pass_rate"],
            suite_pass_metrics(new, policy.pass_k)["pass_rate"],
        )
        for name, (old, new) in outcomes.items()
    }
    floors = {
        "regression": all(all(v) for v in outcomes["regression"][1].values()),
        "evolve": rates["evolve"][1] >= rates["evolve"][0],
        "heldout": rates["heldout"][1] >= rates["heldout"][0] - policy.heldout_tolerance,
    }
    aggregate = {
        "baseline": geometric_mean([rates[s][0] for s in REQUIRED_SUITES]),
        "candidate": geometric_mean([rates[s][1] for s in REQUIRED_SUITES]),
    }
    effect = paired_effect(*outcomes["evolve"])
    observed = {**effect.to_dict(), "noise_floor": noise_floor}

    if not floors["regression"]:
        return EvaluationResult(
            "vetoed", ["regression suite failure vetoes the proposal regardless of evolve gains"],
            observed, floors, visible, aggregate,
        )
    failed = [s for s in ("evolve", "heldout") if not floors[s]]
    if failed:
        return EvaluationResult(
            "vetoed", [f"per-suite floor failed: {s}" for s in failed], observed, floors, visible, aggregate,
        )
    if aggregate["candidate"] < aggregate["baseline"]:
        return EvaluationResult(
            "vetoed", ["aggregate geometric mean decreased"], observed, floors, visible, aggregate,
        )
    if effect.effect <= noise_floor or effect.ci_low <= 0:
        return EvaluationResult(
            "below_noise_floor",
            [(f"observed evolve effect {effect.effect:+.4f} (95% CI {effect.ci_low:+.4f}..{effect.ci_high:+.4f}) "
              f"is not above noise floor {noise_floor:.4f} with CI excluding 0")],
            observed, floors, visible, aggregate,
        )
    return EvaluationResult("eligible", [], observed, floors, visible, aggregate)


def evaluate_removal(result: EvaluationResult) -> EvaluationResult:
    """A pure removal is eligible if no floor regresses; it need not beat the noise floor."""
    if result.verdict == "below_noise_floor" and result.observed and result.observed["effect"] >= -float(
        result.observed["noise_floor"] or 0
    ):
        return EvaluationResult("eligible", [], result.observed, result.suite_floors, result.visible_metrics,
                                result.aggregate)
    return result


class PairwiseJudge(Protocol):
    """Judge sees two anonymized outputs and returns 'A', 'B' or 'tie'."""

    def prefer(self, task_id: str, output_a: str, output_b: str) -> str: ...


def blind_compare(
    judge: PairwiseJudge,
    pairs: Sequence[tuple[str, str, str]],
    *,
    seed: str,
) -> dict[str, Any]:
    """Blind A/B: (task_id, old, new) pairs are shuffled into A/B slots; the mapping is hidden from the judge."""
    rng = random.Random(seed)
    new_wins = old_wins = ties = 0
    for task_id, old, new in pairs:
        new_is_a = rng.random() < 0.5
        choice = judge.prefer(task_id, new if new_is_a else old, old if new_is_a else new)
        if choice not in ("A", "B", "tie"):
            raise ValueError(f"Judge returned invalid preference {choice!r}")
        if choice == "tie":
            ties += 1
        elif (choice == "A") == new_is_a:
            new_wins += 1
        else:
            old_wins += 1
    total = max(1, len(pairs))
    return {"new_win_rate": round(new_wins / total, 4), "old_win_rate": round(old_wins / total, 4),
            "tie_rate": round(ties / total, 4), "n": len(pairs)}

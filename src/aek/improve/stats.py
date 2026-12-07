"""Eval-run statistics for the loop: pass@k / pass^k, paired effect with CI, noise floor."""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

_Z95 = 1.96
_PASSING_REGRESSION = ("PASS", "NOT_APPLICABLE")


def task_outcomes(eval_run: dict[str, Any], arm: str) -> dict[str, list[bool]]:
    """Per-task trial successes for ``arm``: acceptance PASS and the regression check PASS (or not applicable).

    A regression check that did not run never counts as passing. Incomplete trials (NOT_RUN,
    infrastructure error) are rejected before scoring by ``aek.improve.evidence``.
    """
    out: dict[str, list[bool]] = {}
    for trial in eval_run.get("trials", []):
        if trial.get("arm") != arm:
            continue
        outcomes = trial["outcomes"]
        ok = outcomes["acceptance_status"] == "PASS" and outcomes["regression_status"] in _PASSING_REGRESSION
        out.setdefault(str(trial["task_id"]), []).append(ok)
    return out


def _comb(n: int, k: int) -> int:
    return math.comb(n, k) if 0 <= k <= n else 0


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased pass@k: probability at least one of k sampled trials succeeds."""
    if k > n:
        raise ValueError(f"k={k} exceeds trials={n}")
    return 1.0 - _comb(n - c, k) / _comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float:
    """pass^k: probability all k sampled trials succeed (reliability)."""
    if k > n:
        raise ValueError(f"k={k} exceeds trials={n}")
    return _comb(c, k) / _comb(n, k)


def suite_pass_metrics(outcomes: dict[str, list[bool]], ks: Sequence[int]) -> dict[str, Any]:
    """Mean pass rate plus pass@k and pass^k (reported separately) across tasks."""
    if not outcomes:
        return {"tasks": 0, "pass_rate": None, "pass_at_k": {}, "pass_hat_k": {}}
    min_n = min(len(v) for v in outcomes.values())
    at: dict[str, float] = {}
    hat: dict[str, float] = {}
    for k in ks:
        if k > min_n:
            continue
        at[str(k)] = round(statistics.mean(pass_at_k(len(v), sum(v), k) for v in outcomes.values()), 4)
        hat[str(k)] = round(statistics.mean(pass_hat_k(len(v), sum(v), k) for v in outcomes.values()), 4)
    rate = statistics.mean(sum(v) / len(v) for v in outcomes.values())
    return {"tasks": len(outcomes), "pass_rate": round(rate, 4), "pass_at_k": at, "pass_hat_k": hat}


@dataclass(frozen=True)
class PairedEffect:
    """Mean per-task pass-rate difference (new - old) with a normal-approximation 95% CI."""

    effect: float
    ci_low: float
    ci_high: float
    n_tasks: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "effect": round(self.effect, 4),
            "ci_low": round(self.ci_low, 4),
            "ci_high": round(self.ci_high, 4),
            "n_tasks": self.n_tasks,
        }


def paired_effect(old: dict[str, list[bool]], new: dict[str, list[bool]]) -> PairedEffect:
    """Pair by task id. With <2 paired tasks the CI is maximal so the effect can never pass."""
    common = sorted(set(old) & set(new))
    if not common:
        raise ValueError("No paired tasks between baseline and candidate runs.")
    diffs = [sum(new[t]) / len(new[t]) - sum(old[t]) / len(old[t]) for t in common]
    mean = statistics.mean(diffs)
    if len(diffs) < 2:
        return PairedEffect(mean, -1.0, 1.0, len(diffs))
    half = _Z95 * statistics.stdev(diffs) / math.sqrt(len(diffs))
    return PairedEffect(mean, mean - half, mean + half, len(diffs))


def estimate_noise_floor(repeat_runs: Sequence[dict[str, list[bool]]], minimum: float) -> float:
    """Noise floor from repeat runs of the UNCHANGED pack: the largest |A/A paired effect|."""
    if len(repeat_runs) < 2:
        raise ValueError("Noise floor needs at least 2 repeat runs of the unchanged pack.")
    worst = 0.0
    for a, b in combinations(repeat_runs, 2):
        worst = max(worst, abs(paired_effect(a, b).effect))
    return round(max(minimum, worst), 4)


def geometric_mean(values: Sequence[float], eps: float = 1e-3) -> float:
    """Aggregate per-suite rates so that one collapsing suite drags the whole score down."""
    if not values:
        raise ValueError("geometric mean of no values")
    return round(math.exp(statistics.mean(math.log(max(eps, v)) for v in values)), 4)

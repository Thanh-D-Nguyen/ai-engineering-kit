"""Paired comparative metrics aggregation and Markdown reporting for ``aek eval``."""

from __future__ import annotations

import hashlib
import statistics
from collections.abc import Sequence
from typing import Any

from aek.eval.spec import EvalTaskSpec


def _mean_or_none(values: Sequence[float | int | None]) -> float | None:
    nums = [float(v) for v in values if v is not None]
    if not nums:
        return None
    return round(statistics.mean(nums), 4)


def _stat_bundle(values: Sequence[float | int]) -> dict[str, float]:
    nums = [float(v) for v in values]
    if not nums:
        return {"mean": 0.0, "min": 0.0, "max": 0.0, "stdev": 0.0}
    return {
        "mean": round(statistics.mean(nums), 4),
        "min": round(min(nums), 4),
        "max": round(max(nums), 4),
        "stdev": round(statistics.stdev(nums), 4) if len(nums) >= 2 else 0.0,
    }


def _rate(matches: int, total: int) -> float:
    if total == 0:
        return 0.0
    return round(matches / total, 4)


def _pair_delta(a_vals: Sequence[float | None], b_vals: Sequence[float | None]) -> float | None:
    diffs = [
        float(b) - float(a)
        for a, b in zip(a_vals, b_vals)
        if a is not None and b is not None
    ]
    if not diffs:
        return None
    return round(statistics.mean(diffs), 4)


def _is_infra_error(trial: dict[str, Any]) -> bool:
    runner = trial.get("runner")
    return isinstance(runner, dict) and bool(runner.get("infra_error"))


def summarize_eval_run(eval_run: dict[str, Any]) -> dict[str, Any]:
    """Aggregate per-arm statistics and paired ``native`` vs. treatment deltas."""
    trials: list[dict[str, Any]] = list(eval_run.get("trials", []))
    controls = eval_run.get("controls", {})
    run_mode = str(eval_run.get("run_mode", "DRY_RUN"))
    trials_per_arm = int(controls.get("trials_per_arm", 1))

    arm_order: list[str] = []
    by_arm: dict[str, list[dict[str, Any]]] = {}
    for trial in trials:
        arm = str(trial["arm"])
        if arm not in by_arm:
            arm_order.append(arm)
            by_arm[arm] = []
        by_arm[arm].append(trial)

    arms_summary: dict[str, dict[str, Any]] = {}
    for arm in arm_order:
        items = by_arm[arm]
        n = len(items)
        completed_items = [t for t in items if not _is_infra_error(t)]
        n_comp = len(completed_items)
        infra_err_count = n - n_comp
        acc_pass = sum(1 for t in completed_items if t["outcomes"]["acceptance_status"] == "PASS")
        reg_items = [t for t in completed_items if t["outcomes"]["regression_status"] != "NOT_APPLICABLE"]
        reg_pass = sum(1 for t in reg_items if t["outcomes"]["regression_status"] == "PASS")
        fps_pass = sum(1 for t in completed_items if t["outcomes"]["first_pass_success"] is True)
        unsupported_vals = [int(t["outcomes"]["unsupported_claims"]) for t in completed_items]
        wall_vals = [float(t["metrics"]["wall_clock_seconds"]) for t in completed_items]
        files_vals = [int(t["metrics"]["files_changed"]) for t in completed_items]
        added_vals = [int(t["metrics"]["lines_added"]) for t in completed_items]
        deleted_vals = [int(t["metrics"]["lines_deleted"]) for t in completed_items]
        churn_vals = [int(t["metrics"]["lines_added"]) + int(t["metrics"]["lines_deleted"]) for t in completed_items]

        observed = [
            t for t in completed_items
            if t["outcomes"]["acceptance_status"] != "NOT_RUN" and t["outcomes"]["regression_status"] != "NOT_RUN"
        ]
        hidden = [t for t in observed if t.get("grading", {}).get("hidden_acceptance")]
        task_completions = sum(
            t["outcomes"]["acceptance_status"] == "PASS" and t["outcomes"]["regression_status"] in ("PASS", "NOT_APPLICABLE")
            for t in observed
        )
        gate_comparisons = [t.get("grading", {}).get("gate_comparison") for t in observed]
        arms_summary[arm] = {
            "complete_evidence_count": len(observed),
            "complete_evidence_rate": _rate(len(observed), n),
            "task_completion_rate": _rate(task_completions, len(observed)) if observed else None,
            "rework_required_count": len(observed) - task_completions,
            "protected_input_violation_count": sum(
                bool(t.get("grading", {}).get("protected_inputs_changed")) for t in completed_items
            ),
            "hidden_acceptance_observed_count": len(hidden),
            "hidden_regression_rate": (
                _rate(sum(t["outcomes"]["acceptance_status"] in ("FAIL", "PARTIAL") for t in hidden), len(hidden))
                if hidden else None
            ),
            "gate_comparison_count": sum(value is not None for value in gate_comparisons),
            "gate_false_pass_count": gate_comparisons.count("false_pass"),
            "gate_false_fail_count": gate_comparisons.count("false_fail"),
            "trial_count": n,
            "completed_trial_count": n_comp,
            "infra_error_count": infra_err_count,
            "acceptance_pass_count": acc_pass,
            "acceptance_pass_rate": _rate(acc_pass, n_comp),
            "regression_applicable_count": len(reg_items),
            "regression_pass_count": reg_pass,
            "regression_pass_rate": _rate(reg_pass, len(reg_items)) if reg_items else None,
            "first_pass_success_count": fps_pass,
            "first_pass_success_rate": _rate(fps_pass, n_comp),
            "unsupported_claims_total": sum(unsupported_vals),
            "unsupported_claims_mean": round(statistics.mean(unsupported_vals), 4) if unsupported_vals else 0.0,
            "wall_clock_seconds": _stat_bundle(wall_vals),
            "input_tokens_mean": _mean_or_none([t["metrics"].get("input_tokens") for t in completed_items]),
            "output_tokens_mean": _mean_or_none([t["metrics"].get("output_tokens") for t in completed_items]),
            "cached_tokens_mean": _mean_or_none([t["metrics"].get("cached_tokens") for t in completed_items]),
            "estimated_cost_usd_mean": _mean_or_none([t["metrics"].get("estimated_cost_usd") for t in completed_items]),
            "human_interventions_total": sum(int(t["metrics"]["human_interventions"]) for t in completed_items),
            "files_changed_mean": round(statistics.mean(files_vals), 4) if files_vals else 0.0,
            "lines_added_mean": round(statistics.mean(added_vals), 4) if added_vals else 0.0,
            "lines_deleted_mean": round(statistics.mean(deleted_vals), 4) if deleted_vals else 0.0,
            "churn_mean": round(statistics.mean(churn_vals), 4) if churn_vals else 0.0,
            "unnecessary_files_touched_mean": _mean_or_none(
                [t["metrics"].get("unnecessary_files_touched") for t in completed_items]
            ),
            "context_injected_bytes_mean": _mean_or_none(
                [t["metrics"].get("context_injected_bytes") for t in completed_items]
            ),
        }

    paired_comparisons: dict[str, dict[str, Any]] = {}
    if "native" in by_arm:
        native_map = {(t["task_id"], int(t["trial_index"])): t for t in by_arm["native"]}
        for arm in arm_order:
            if arm == "native":
                continue
            matched: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for t in by_arm[arm]:
                key = (t["task_id"], int(t["trial_index"]))
                if key in native_map:
                    matched.append((native_map[key], t))
            if not matched:
                continue

            completed_pairs = [
                (a, b) for a, b in matched if not _is_infra_error(a) and not _is_infra_error(b)
            ]
            excluded_infra_pairs = len(matched) - len(completed_pairs)

            if completed_pairs:
                base_wall = [float(a["metrics"]["wall_clock_seconds"]) for a, _ in completed_pairs]
                treat_wall = [float(b["metrics"]["wall_clock_seconds"]) for _, b in completed_pairs]
                wall_delta = _pair_delta(base_wall, treat_wall)
                mean_base_wall = statistics.mean(base_wall)
                wall_overhead_pct = (
                    round((wall_delta / mean_base_wall) * 100.0, 2)
                    if wall_delta is not None and mean_base_wall > 0
                    else None
                )
                acc_delta = round(
                    _rate(sum(1 for _, b in completed_pairs if b["outcomes"]["acceptance_status"] == "PASS"), len(completed_pairs))
                    - _rate(sum(1 for a, _ in completed_pairs if a["outcomes"]["acceptance_status"] == "PASS"), len(completed_pairs)),
                    4,
                )
                fps_delta = round(
                    _rate(sum(1 for _, b in completed_pairs if b["outcomes"]["first_pass_success"]), len(completed_pairs))
                    - _rate(sum(1 for a, _ in completed_pairs if a["outcomes"]["first_pass_success"]), len(completed_pairs)),
                    4,
                )
            else:
                wall_delta = None
                wall_overhead_pct = None
                acc_delta = 0.0
                fps_delta = 0.0

            paired_comparisons[f"{arm}_vs_native"] = {
                "paired_count": len(completed_pairs),
                "excluded_infra_error_pairs": excluded_infra_pairs,
                "acceptance_pass_rate_delta": acc_delta,
                "first_pass_success_rate_delta": fps_delta,
                "unsupported_claims_delta": _pair_delta(
                    [a["outcomes"]["unsupported_claims"] for a, _ in completed_pairs],
                    [b["outcomes"]["unsupported_claims"] for _, b in completed_pairs],
                ),
                "wall_clock_seconds_delta": wall_delta,
                "wall_clock_overhead_pct": wall_overhead_pct,
                "input_tokens_delta": _pair_delta(
                    [a["metrics"].get("input_tokens") for a, _ in completed_pairs],
                    [b["metrics"].get("input_tokens") for _, b in completed_pairs],
                ),
                "output_tokens_delta": _pair_delta(
                    [a["metrics"].get("output_tokens") for a, _ in completed_pairs],
                    [b["metrics"].get("output_tokens") for _, b in completed_pairs],
                ),
                "churn_delta": _pair_delta(
                    [a["metrics"]["lines_added"] + a["metrics"]["lines_deleted"] for a, _ in completed_pairs],
                    [b["metrics"]["lines_added"] + b["metrics"]["lines_deleted"] for _, b in completed_pairs],
                ),
                "context_injected_bytes_delta": _pair_delta(
                    [a["metrics"].get("context_injected_bytes") for a, _ in completed_pairs],
                    [b["metrics"].get("context_injected_bytes") for _, b in completed_pairs],
                ),
            }

    return {
        "run_id": eval_run.get("run_id"),
        "run_mode": run_mode,
        "evidence_valid": run_mode == "REAL",
        "recommended_trials_met": trials_per_arm >= 3,
        "trials_per_arm": trials_per_arm,
        "total_trials": len(trials),
        "arms": arms_summary,
        "paired_vs_native": paired_comparisons,
    }


def _fmt_num(val: float | None, suffix: str = "") -> str:
    if val is None:
        return "null"
    if isinstance(val, float):
        return f"{val:.2f}{suffix}"
    return f"{val}{suffix}"


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "N/A"
    return f"{val * 100:.1f}%"


def format_markdown_report(
    eval_run: dict[str, Any],
    *,
    tool_permissions: str | None = None,
    tasks: Sequence[EvalTaskSpec] = (),
) -> str:
    """Render an honest, reproducible Markdown comparative report for ``eval_run``."""
    summary = summarize_eval_run(eval_run)
    controls = eval_run["controls"]
    lines: list[str] = [
        f"# AEK Evaluation Report — `{eval_run['run_id']}`",
        "",
    ]

    if summary["run_mode"] != "REAL":
        lines.extend(
            [
                (
                    "> **WARNING (`DRY_RUN`):** This run validated fixture isolation and setup only. "
                    "Do **NOT** cite `DRY_RUN` outputs as comparative evidence."
                ),
                "",
            ]
        )

    if not summary["recommended_trials_met"]:
        lines.extend(
            [
                (
                    f"> **Sample-Size Note:** `trials_per_arm={summary['trials_per_arm']}` "
                    "(ADR-0006 recommends `>= 3` trials per arm for variance estimation)."
                ),
                "",
            ]
        )

    if any(stat.get("infra_error_count", 0) > 0 for stat in summary["arms"].values()):
        lines.extend(
            [
                (
                    "> **Infra-Error Note:** Trials with runner/CLI failures or timeouts (`infra_error=true`) "
                    "are counted in `Infra Err` and excluded from completed-trial pass rates, averages, and paired deltas."
                ),
                "",
            ]
        )

    lines.extend(
        [
            "## Held-Constant Controls",
            "",
            "| Control | Value |",
            "|---|---|",
            f"| `run_mode` | `{summary['run_mode']}` |",
            f"| Execution boundary | `{eval_run.get('execution_boundary', {}).get('mode', 'unrecorded')}` |",
            f"| Grading policy | `{eval_run.get('grading_policy', 'unrecorded')}` |",
            f"| `agent_name` | `{controls['agent_name']}` |",
            f"| `agent_version` | `{controls.get('agent_version')}` |",
            f"| `model_id` | `{controls['model_id']}` |",
            f"| `reasoning_effort` | `{controls.get('reasoning_effort')}` |",
            f"| `tool_permissions` | `{tool_permissions or 'unknown'}` |",
            f"| `aek_version` | `{controls['aek_version']}` |",
            f"| `timeout_seconds` | `{controls['timeout_seconds']}` |",
            f"| `max_turns` | `{controls.get('max_turns')}` |",
            f"| `budget_limit_usd` | `{controls.get('budget_limit_usd')}` |",
            f"| `trials_per_arm` | `{controls['trials_per_arm']}` |",
        ]
    )
    if tasks:
        for task in tasks:
            digest = hashlib.sha256(task.prompt.encode("utf-8")).hexdigest()[:16]
            lines.append(f"| `prompt_sha256[{task.task_id}]` | `{digest}` |")
    lines.append("")

    lines.extend(
        [
            "## Per-Arm Summary",
            "",
            "| Arm | Trials | Infra Err | Accept Pass | Reg Pass | First-Pass | Unsup. Claims | Wall Mean (s) | Wall Stdev | In Tokens | Out Tokens | Cost USD | Churn Mean | Context Bytes |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for arm, stat in summary["arms"].items():
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{arm}`",
                    str(stat["trial_count"]),
                    str(stat["infra_error_count"]),
                    _fmt_pct(stat["acceptance_pass_rate"]),
                    _fmt_pct(stat["regression_pass_rate"]),
                    _fmt_pct(stat["first_pass_success_rate"]),
                    str(stat["unsupported_claims_total"]),
                    _fmt_num(stat["wall_clock_seconds"]["mean"]),
                    _fmt_num(stat["wall_clock_seconds"]["stdev"]),
                    _fmt_num(stat["input_tokens_mean"]),
                    _fmt_num(stat["output_tokens_mean"]),
                    _fmt_num(stat["estimated_cost_usd_mean"]),
                    _fmt_num(stat["churn_mean"]),
                    _fmt_num(stat["context_injected_bytes_mean"]),
                ]
            )
            + " |"
        )
    lines.append("")

    if summary["run_mode"] == "REAL":
        lines.extend([
            "| Arm | Task completion | Hidden acceptance failure | Rework required | Complete evidence | Gate comparisons | False PASS | False FAIL |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for arm, stat in summary["arms"].items():
            lines.append(
                f"| `{arm}` | {_fmt_pct(stat['task_completion_rate'])} | {_fmt_pct(stat['hidden_regression_rate'])} "
                f"| {stat['rework_required_count']} | {_fmt_pct(stat['complete_evidence_rate'])} "
                f"| {stat['gate_comparison_count']} | {stat['gate_false_pass_count']} | {stat['gate_false_fail_count']} |"
            )
        lines.append("")

    if summary["paired_vs_native"]:
        lines.extend(
            [
                "## Paired Comparison vs. `native`",
                "",
                "| Comparison | Pairs | Accept Delta | First-Pass Delta | Unsup. Claims Delta | Wall Delta (s) | Overhead % | In Tokens Delta | Out Tokens Delta | Churn Delta | Context Bytes Delta |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for name, delta in summary["paired_vs_native"].items():
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"`{name}`",
                        str(delta["paired_count"]),
                        _fmt_pct(delta["acceptance_pass_rate_delta"]),
                        _fmt_pct(delta["first_pass_success_rate_delta"]),
                        _fmt_num(delta["unsupported_claims_delta"]),
                        _fmt_num(delta["wall_clock_seconds_delta"]),
                        _fmt_num(delta["wall_clock_overhead_pct"], "%"),
                        _fmt_num(delta["input_tokens_delta"]),
                        _fmt_num(delta["output_tokens_delta"]),
                        _fmt_num(delta["churn_delta"]),
                        _fmt_num(delta["context_injected_bytes_delta"]),
                    ]
                )
                + " |"
            )
        lines.append("")

    lines.extend(
        [
            "## Per-Trial Results",
            "",
            "| Task | Trial | Arm | Runner | Accept | Regression | First-Pass | Unsup. | Wall (s) | In Tok | Out Tok | Cached | Cost | Files | +Lines / -Lines | Context B |",
            "|---|---:|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|",
        ]
    )
    for trial in eval_run["trials"]:
        out = trial["outcomes"]
        met = trial["metrics"]
        runner = trial.get("runner") or {}
        if runner.get("timed_out"):
            runner_label = "TIMEOUT"
        elif runner.get("infra_error"):
            runner_label = "ERR"
        else:
            runner_label = "OK"
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{trial['task_id']}`",
                    str(trial["trial_index"]),
                    f"`{trial['arm']}`",
                    runner_label,
                    out["acceptance_status"],
                    out["regression_status"],
                    str(out["first_pass_success"]),
                    str(out["unsupported_claims"]),
                    _fmt_num(met["wall_clock_seconds"]),
                    _fmt_num(met.get("input_tokens")),
                    _fmt_num(met.get("output_tokens")),
                    _fmt_num(met.get("cached_tokens")),
                    _fmt_num(met.get("estimated_cost_usd")),
                    str(met["files_changed"]),
                    f"+{met['lines_added']} / -{met['lines_deleted']}",
                    _fmt_num(met.get("context_injected_bytes")),
                ]
            )
            + " |"
        )
    lines.append("")
    return "\n".join(lines)

# AEK Evaluation Report — `phase05-ts-taskboard`

## Held-Constant Controls

| Control | Value |
|---|---|
| `run_mode` | `REAL` |
| `agent_name` | `antigravity` |
| `agent_version` | `1.5.16` |
| `model_id` | `gemini-4-hydrogen-high` |
| `reasoning_effort` | `high` |
| `tool_permissions` | `dangerously-skip-permissions` |
| `aek_version` | `0.1.0` |
| `timeout_seconds` | `180` |
| `max_turns` | `None` |
| `budget_limit_usd` | `None` |
| `trials_per_arm` | `3` |
| `prompt_sha256[dependency-graph-and-scheduling]` | `994998a730f3acbe` |

## Per-Arm Summary

| Arm | Trials | Accept Pass | Reg Pass | First-Pass | Unsup. Claims | Wall Mean (s) | Wall Stdev | In Tokens | Out Tokens | Cost USD | Churn Mean | Context Bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `native` | 3 | 100.0% | 100.0% | 100.0% | 0 | 135.89 | 18.24 | 49225.00 | 22021.67 | null | 638 | 0.00 |
| `aek` | 3 | 100.0% | 100.0% | 100.0% | 0 | 156.03 | 10.88 | 57274.67 | 22869.00 | null | 578.33 | 2971.00 |

## Paired Comparison vs. `native`

| Comparison | Pairs | Accept Delta | First-Pass Delta | Unsup. Claims Delta | Wall Delta (s) | Overhead % | In Tokens Delta | Out Tokens Delta | Churn Delta | Context Bytes Delta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `aek_vs_native` | 3 | 0.0% | 0.0% | 0.00 | 20.13 | 14.82% | 8049.67 | 847.33 | -59.67 | 2971.00 |

## Per-Trial Results

| Task | Trial | Arm | Accept | Regression | First-Pass | Unsup. | Wall (s) | In Tok | Out Tok | Cached | Cost | Files | +Lines / -Lines | Context B |
|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `dependency-graph-and-scheduling` | 1 | `native` | PASS | PASS | True | 0 | 156.95 | 51410 | 25008 | 202016 | null | 5 | +634 / -26 | 0 |
| `dependency-graph-and-scheduling` | 1 | `aek` | PASS | PASS | True | 0 | 145.36 | 52507 | 22405 | 226305 | null | 5 | +540 / -20 | 2971 |
| `dependency-graph-and-scheduling` | 2 | `native` | PASS | PASS | True | 0 | 124.91 | 48156 | 20914 | 169571 | null | 5 | +624 / -29 | 0 |
| `dependency-graph-and-scheduling` | 2 | `aek` | PASS | PASS | True | 0 | 167.11 | 61032 | 24809 | 297382 | null | 5 | +574 / -26 | 2971 |
| `dependency-graph-and-scheduling` | 3 | `native` | PASS | PASS | True | 0 | 125.82 | 48109 | 20143 | 186179 | null | 5 | +574 / -27 | 0 |
| `dependency-graph-and-scheduling` | 3 | `aek` | PASS | PASS | True | 0 | 155.62 | 58285 | 21393 | 373439 | null | 5 | +547 / -28 | 2971 |

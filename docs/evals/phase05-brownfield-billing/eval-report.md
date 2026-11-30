# AEK Evaluation Report — `phase05-brownfield-billing`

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
| `prompt_sha256[fix-legacy-invoice-billing]` | `f355e98196bde617` |

## Per-Arm Summary

| Arm | Trials | Accept Pass | Reg Pass | First-Pass | Unsup. Claims | Wall Mean (s) | Wall Stdev | In Tokens | Out Tokens | Cost USD | Churn Mean | Context Bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `native` | 3 | 100.0% | 100.0% | 100.0% | 0 | 100.08 | 5.58 | 44632.00 | 15749.33 | null | 317.67 | 0.00 |
| `aek` | 3 | 100.0% | 100.0% | 100.0% | 0 | 121.72 | 10.51 | 50878.00 | 16636.67 | null | 318.33 | 3018.00 |

## Paired Comparison vs. `native`

| Comparison | Pairs | Accept Delta | First-Pass Delta | Unsup. Claims Delta | Wall Delta (s) | Overhead % | In Tokens Delta | Out Tokens Delta | Churn Delta | Context Bytes Delta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `aek_vs_native` | 3 | 0.0% | 0.0% | 0.00 | 21.65 | 21.63% | 6246.00 | 887.33 | 0.67 | 3018.00 |

## Per-Trial Results

| Task | Trial | Arm | Accept | Regression | First-Pass | Unsup. | Wall (s) | In Tok | Out Tok | Cached | Cost | Files | +Lines / -Lines | Context B |
|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `fix-legacy-invoice-billing` | 1 | `native` | PASS | PASS | True | 0 | 98.14 | 42701 | 14281 | 135515 | null | 4 | +271 / -35 | 0 |
| `fix-legacy-invoice-billing` | 1 | `aek` | PASS | PASS | True | 0 | 133.82 | 55709 | 17299 | 326179 | null | 4 | +290 / -35 | 3018 |
| `fix-legacy-invoice-billing` | 2 | `native` | PASS | PASS | True | 0 | 106.37 | 47825 | 17354 | 130806 | null | 4 | +308 / -35 | 0 |
| `fix-legacy-invoice-billing` | 2 | `aek` | PASS | PASS | True | 0 | 116.50 | 48715 | 16159 | 237334 | null | 4 | +290 / -34 | 3018 |
| `fix-legacy-invoice-billing` | 3 | `native` | PASS | PASS | True | 0 | 95.72 | 43370 | 15613 | 135758 | null | 4 | +268 / -36 | 0 |
| `fix-legacy-invoice-billing` | 3 | `aek` | PASS | PASS | True | 0 | 114.84 | 48210 | 16452 | 242999 | null | 4 | +270 / -36 | 3018 |

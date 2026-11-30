# AEK Evaluation Report — `phase05-py-textstats-post-opt`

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
| `prompt_sha256[fix-word-normalization]` | `6ad5e64c5767ca3e` |

## Per-Arm Summary

| Arm | Trials | Accept Pass | Reg Pass | First-Pass | Unsup. Claims | Wall Mean (s) | Wall Stdev | In Tokens | Out Tokens | Cost USD | Churn Mean | Context Bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `native` | 3 | 100.0% | 100.0% | 100.0% | 0 | 46.81 | 8.28 | 31367.33 | 4613.00 | null | 68.33 | 0.00 |
| `aek` | 3 | 100.0% | 100.0% | 100.0% | 0 | 41.62 | 2.12 | 27933.33 | 4213.67 | null | 61.33 | 3222.00 |

## Paired Comparison vs. `native`

| Comparison | Pairs | Accept Delta | First-Pass Delta | Unsup. Claims Delta | Wall Delta (s) | Overhead % | In Tokens Delta | Out Tokens Delta | Churn Delta | Context Bytes Delta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `aek_vs_native` | 3 | 0.0% | 0.0% | 0.00 | -5.19 | -11.09% | -3434.00 | -399.33 | -7.00 | 3222.00 |

## Per-Trial Results

| Task | Trial | Arm | Accept | Regression | First-Pass | Unsup. | Wall (s) | In Tok | Out Tok | Cached | Cost | Files | +Lines / -Lines | Context B |
|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `fix-word-normalization` | 1 | `native` | PASS | PASS | True | 0 | 47.60 | 31100 | 4532 | 91761 | null | 2 | +65 / -6 | 0 |
| `fix-word-normalization` | 1 | `aek` | PASS | PASS | True | 0 | 39.51 | 27220 | 4141 | 55109 | null | 2 | +57 / -6 | 3222 |
| `fix-word-normalization` | 2 | `native` | PASS | PASS | True | 0 | 54.66 | 32349 | 5038 | 89242 | null | 2 | +63 / -6 | 0 |
| `fix-word-normalization` | 2 | `aek` | PASS | PASS | True | 0 | 43.74 | 29310 | 4182 | 72837 | null | 2 | +56 / -6 | 3222 |
| `fix-word-normalization` | 3 | `native` | PASS | PASS | True | 0 | 38.16 | 30653 | 4269 | 70061 | null | 2 | +59 / -6 | 0 |
| `fix-word-normalization` | 3 | `aek` | PASS | PASS | True | 0 | 41.60 | 27270 | 4318 | 55003 | null | 2 | +53 / -6 | 3222 |

# AEK Evaluation Report — `phase05-py-textstats`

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
| `native` | 3 | 100.0% | 100.0% | 100.0% | 0 | 48.93 | 6.07 | 31716.00 | 5034.33 | null | 64 | 0.00 |
| `aek` | 3 | 100.0% | 100.0% | 100.0% | 0 | 61.84 | 2.86 | 34219.33 | 5844.33 | null | 69.33 | 2971.00 |

## Paired Comparison vs. `native`

| Comparison | Pairs | Accept Delta | First-Pass Delta | Unsup. Claims Delta | Wall Delta (s) | Overhead % | In Tokens Delta | Out Tokens Delta | Churn Delta | Context Bytes Delta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `aek_vs_native` | 3 | 0.0% | 0.0% | 0.00 | 12.91 | 26.38% | 2503.33 | 810.00 | 5.33 | 2971.00 |

## Per-Trial Results

| Task | Trial | Arm | Accept | Regression | First-Pass | Unsup. | Wall (s) | In Tok | Out Tok | Cached | Cost | Files | +Lines / -Lines | Context B |
|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `fix-word-normalization` | 1 | `native` | PASS | PASS | True | 0 | 43.14 | 28995 | 4707 | 71582 | null | 2 | +67 / -6 | 0 |
| `fix-word-normalization` | 1 | `aek` | PASS | PASS | True | 0 | 65.12 | 32674 | 5883 | 136963 | null | 2 | +62 / -6 | 2971 |
| `fix-word-normalization` | 2 | `native` | PASS | PASS | True | 0 | 48.40 | 30942 | 4737 | 70147 | null | 2 | +46 / -6 | 0 |
| `fix-word-normalization` | 2 | `aek` | PASS | PASS | True | 0 | 60.55 | 33835 | 5394 | 115801 | null | 2 | +71 / -6 | 2971 |
| `fix-word-normalization` | 3 | `native` | PASS | PASS | True | 0 | 55.25 | 35211 | 5659 | 113610 | null | 2 | +61 / -6 | 0 |
| `fix-word-normalization` | 3 | `aek` | PASS | PASS | True | 0 | 59.84 | 36149 | 6256 | 138178 | null | 2 | +57 / -6 | 2971 |

# AEK Evaluation Report — `phase05-py-ledger`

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
| `prompt_sha256[multi-currency-ledger-report]` | `c25fd19699d7f319` |

## Per-Arm Summary

| Arm | Trials | Accept Pass | Reg Pass | First-Pass | Unsup. Claims | Wall Mean (s) | Wall Stdev | In Tokens | Out Tokens | Cost USD | Churn Mean | Context Bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `native` | 3 | 66.7% | 100.0% | 66.7% | 0 | 83.58 | 69.77 | 37147.00 | 12088.33 | null | 356 | 0.00 |
| `aek` | 3 | 100.0% | 100.0% | 100.0% | 0 | 129.02 | 7.03 | 49578.33 | 19447.00 | null | 545 | 2971.00 |
| `ablation:no-routing` | 3 | 100.0% | 100.0% | 100.0% | 0 | 137.23 | 15.19 | 50849.33 | 18465.33 | null | 534.33 | 2904.00 |
| `ablation:no-skills` | 3 | 100.0% | 100.0% | 100.0% | 0 | 117.04 | 4.00 | 46166.33 | 17622.67 | null | 563.67 | 616.00 |
| `ablation:no-gates` | 3 | 100.0% | 100.0% | 100.0% | 0 | 142.00 | 17.23 | 52898.67 | 21183.67 | null | 563.33 | 2816.00 |

## Paired Comparison vs. `native`

| Comparison | Pairs | Accept Delta | First-Pass Delta | Unsup. Claims Delta | Wall Delta (s) | Overhead % | In Tokens Delta | Out Tokens Delta | Churn Delta | Context Bytes Delta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `aek_vs_native` | 3 | 33.3% | 33.3% | 0.00 | 45.44 | 54.37% | 12431.33 | 7358.67 | 189.00 | 2971.00 |
| `ablation:no-routing_vs_native` | 3 | 33.3% | 33.3% | 0.00 | 53.65 | 64.18% | 13702.33 | 6377.00 | 178.33 | 2904.00 |
| `ablation:no-skills_vs_native` | 3 | 33.3% | 33.3% | 0.00 | 33.46 | 40.03% | 9019.33 | 5534.33 | 207.67 | 616.00 |
| `ablation:no-gates_vs_native` | 3 | 33.3% | 33.3% | 0.00 | 58.42 | 69.90% | 15751.67 | 9095.33 | 207.33 | 2816.00 |

## Per-Trial Results

| Task | Trial | Arm | Accept | Regression | First-Pass | Unsup. | Wall (s) | In Tok | Out Tok | Cached | Cost | Files | +Lines / -Lines | Context B |
|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `multi-currency-ledger-report` | 1 | `native` | PASS | PASS | True | 0 | 112.12 | 66796 | 17601 | 140796 | null | 5 | +530 / -31 | 0 |
| `multi-currency-ledger-report` | 1 | `aek` | PASS | PASS | True | 0 | 132.34 | 50213 | 20411 | 219612 | null | 5 | +486 / -28 | 2971 |
| `multi-currency-ledger-report` | 1 | `ablation:no-routing` | PASS | PASS | True | 0 | 147.21 | 51362 | 18659 | 224454 | null | 5 | +474 / -30 | 2904 |
| `multi-currency-ledger-report` | 1 | `ablation:no-skills` | PASS | PASS | True | 0 | 112.69 | 42806 | 16781 | 127317 | null | 5 | +517 / -30 | 616 |
| `multi-currency-ledger-report` | 1 | `ablation:no-gates` | PASS | PASS | True | 0 | 160.45 | 55923 | 22678 | 270842 | null | 5 | +541 / -39 | 2816 |
| `multi-currency-ledger-report` | 2 | `native` | PASS | PASS | True | 0 | 134.56 | 44645 | 18664 | 126868 | null | 5 | +476 / -31 | 0 |
| `multi-currency-ledger-report` | 2 | `aek` | PASS | PASS | True | 0 | 133.78 | 52971 | 20245 | 258894 | null | 5 | +560 / -27 | 2971 |
| `multi-currency-ledger-report` | 2 | `ablation:no-routing` | PASS | PASS | True | 0 | 119.75 | 48655 | 17341 | 221441 | null | 5 | +503 / -40 | 2904 |
| `multi-currency-ledger-report` | 2 | `ablation:no-skills` | PASS | PASS | True | 0 | 120.57 | 48392 | 17751 | 196428 | null | 5 | +524 / -29 | 616 |
| `multi-currency-ledger-report` | 2 | `ablation:no-gates` | PASS | PASS | True | 0 | 126.32 | 49788 | 19475 | 228622 | null | 5 | +509 / -29 | 2816 |
| `multi-currency-ledger-report` | 3 | `native` | FAIL | PASS | False | 0 | 4.07 | 0 | 0 | 0 | null | 0 | +0 / -0 | 0 |
| `multi-currency-ledger-report` | 3 | `aek` | PASS | PASS | True | 0 | 120.94 | 45551 | 17685 | 172324 | null | 5 | +506 / -28 | 2971 |
| `multi-currency-ledger-report` | 3 | `ablation:no-routing` | PASS | PASS | True | 0 | 144.72 | 52531 | 19396 | 266610 | null | 5 | +526 / -30 | 2904 |
| `multi-currency-ledger-report` | 3 | `ablation:no-skills` | PASS | PASS | True | 0 | 117.85 | 47301 | 18336 | 167535 | null | 5 | +559 / -32 | 616 |
| `multi-currency-ledger-report` | 3 | `ablation:no-gates` | PASS | PASS | True | 0 | 139.23 | 52985 | 21398 | 259201 | null | 5 | +544 / -28 | 2816 |

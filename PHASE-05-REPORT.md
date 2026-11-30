# Phase 5 Report — AI Engineering Kit (AEK)

- **Branch:** `antigravity/aek-phase05` (based on `main` @ `480dbc0`)
- **Date:** 2026-11-25
- **Scope:** Cross-project validation across `>= 3` materially different fixtures (`py-ledger`, `ts-taskboard`, `brownfield-billing`) plus multi-trial `py-textstats` FAST-path verification, live `REAL`-mode paired A/B trials (`trials_per_arm = 3`), live ablations (`ablation:no-routing`, `ablation:no-skills`, `ablation:no-gates`), FAST-path overhead diagnosis and streamlining, and preserved machine-validated evidence under `docs/evals/`.

---

## 1. Fixtures Built & Materialized

All fixtures follow the `tests/fixtures/py_textstats/` pattern with deterministic Git materializers (`build.py` pinning author/committer timestamps), pre-existing passing regression suites, failing hidden acceptance tests at `base_commit`, and zero leaked temp worktrees.

| Fixture | Stack / Archetype | Pinned `base_commit` | Task ID | Regression Command | Acceptance Command |
|---|---|---|---|---|---|
| `py-ledger` (`tests/fixtures/py_ledger/`) | Python 3.14 CLI + multi-module library (`Decimal` parsing, FX conversion, filtering, CLI `--json`/exit codes) | `648e52dc8a354a9a1b22e510c8f68f47a2ca3165` | `multi-currency-ledger-report` | `{python} -m pytest -q tests/test_ledger.py` | `{python} -m pytest -q tests/test_acceptance_hidden.py` |
| `ts-taskboard` (`tests/fixtures/ts_taskboard/`) | TypeScript + Node.js `v24.12.0` (`node --test`, erasable native TS, DAG/cycle detection, topological scheduling, CLI) | `0bb89bff7c460ea82087e4604152f2e409c4d8b3` | `dependency-graph-and-scheduling` | `npm test` | `node --test tests/acceptance.hidden.test.ts` |
| `brownfield-billing` (`tests/fixtures/brownfield_billing/`) | Messy legacy Python repo (`setup.py`, mixed style, pre-existing `AGENTS.md` + `.agents/skills.json`, tax/discount/credit bugs) | `0462c87e430ad4bc0f4037c76a9f82d2ccd0cbc2` | `fix-legacy-invoice-billing` | `{python} -m pytest -q tests/test_smoke.py` | `{python} -m pytest -q tests/test_acceptance_hidden.py` |
| `py-textstats` (`tests/fixtures/py_textstats/`, Phase 4) | Minimal localized Python library (simple `FAST`-path benchmark) | `aaa8539a6c8de46f42360167e39bb09ef20a3ef6` | `fix-word-normalization` | `{python} -m pytest -q tests/test_counter.py` | `{python} -m pytest -q tests/test_acceptance_hidden.py` |

### Brownfield Adoption Safety (`brownfield-billing`)
Verified via both automated integration tests (`tests/test_phase05_fixtures.py::test_brownfield_aek_init_preserves_existing_files_and_supports_clean_removal`) and 3 live `REAL` `aek`-arm trials:
- `aek init --profile rapid` preserved pre-existing `AGENTS.md` legacy rules verbatim while merging the `<= 1,500`-byte delimited AEK block.
- Pre-existing `.agents/skills.json` entry (`{"path": "ops/legacy-skills"}`) was preserved alongside `.aek/skills`.
- Legacy `.gitignore`, `setup.py`, `README.md`, and source modules remained byte-for-byte untouched during `aek init`/`sync`; `pytest` was auto-detected via `setup.py` + `tests/`, `aek doctor` exited `0`, re-running `aek init` was idempotent, and `aek sync --remove` cleanly restored `AGENTS.md` and `.agents/skills.json`.
- Live agent `diff.patch` files across all 3 `brownfield-billing` `aek` trials confirmed zero unintended edits to `AGENTS.md` or `.agents/skills.json`.

---

## 2. Held-Constant Experimental Controls & Preserved Evidence

All 5 live runs (`39` total live trials) executed in `REAL` mode with identical controls:
- **Agent / version:** `antigravity` (`1.5.16`)
- **Model / effort:** `gemini-4-hydrogen-high`, `--effort high`
- **Permissions:** `dangerously-skip-permissions`
- **AEK profile / adapter / version:** `rapid`, `antigravity`, `0.1.0`
- **Timeout / trials per arm:** `180s` (`max_turns = null`, `budget_limit_usd = null`), `trials_per_arm = 3`

Every committed `eval-run.json` passed `PYTHONPATH=src python3 -m aek eval --validate <path>` with exit code `0`:
1. [docs/evals/phase05-py-ledger/eval-run.json](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-py-ledger/eval-run.json) & [eval-report.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-py-ledger/eval-report.md) (`15` trials)
2. [docs/evals/phase05-ts-taskboard/eval-run.json](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-ts-taskboard/eval-run.json) & [eval-report.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-ts-taskboard/eval-report.md) (`6` trials)
3. [docs/evals/phase05-brownfield-billing/eval-run.json](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-brownfield-billing/eval-run.json) & [eval-report.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-brownfield-billing/eval-report.md) (`6` trials)
4. [docs/evals/phase05-py-textstats/eval-run.json](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-py-textstats/eval-run.json) & [eval-report.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-py-textstats/eval-report.md) (`6` trials, pre-optimization)
5. [docs/evals/phase05-py-textstats-post-opt/eval-run.json](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-py-textstats-post-opt/eval-run.json) & [eval-report.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05/docs/evals/phase05-py-textstats-post-opt/eval-report.md) (`6` trials, post-optimization)

---

## 3. Paired Comparative Results (Unedited Observed Values)

*(Note: `agy --output-format json` does not expose USD cost, so `estimated_cost_usd` is `null` throughout. `human_interventions = 0` and `unnecessary_files_touched = 0` across all 39 trials.)*

### 3.1 `py-ledger` (`phase05-py-ledger`, 5 arms × 3 trials = 15 trials)

| Arm | n | Accept / Reg / First-Pass | Unsup. Claims | Wall Mean (s) | Wall Min / Max (s) | Wall Stdev | In Tok Mean | Out Tok Mean | Cached Tok Mean | Churn Mean | Context B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| `native` | 3 | `66.7%` / `100.0%` / `66.7%` | 0 | `83.58` | `4.07` / `134.56` | `69.77` | `37147.00` | `12088.33` | `89221.33` | `356.00` | `0` |
| `aek` | 3 | `100.0%` / `100.0%` / `100.0%` | 0 | `129.02` | `120.94` / `133.78` | `7.03` | `49578.33` | `19447.00` | `216943.33` | `545.00` | `2971` |
| `ablation:no-routing` | 3 | `100.0%` / `100.0%` / `100.0%` | 0 | `137.23` | `119.75` / `147.21` | `15.19` | `50849.33` | `18465.33` | `237501.67` | `534.33` | `2904` |
| `ablation:no-skills` | 3 | `100.0%` / `100.0%` / `100.0%` | 0 | `117.04` | `112.69` / `120.57` | `4.00` | `46166.33` | `17622.67` | `163760.00` | `563.67` | `616` |
| `ablation:no-gates` | 3 | `100.0%` / `100.0%` / `100.0%` | 0 | `142.00` | `126.32` / `160.45` | `17.23` | `52898.67` | `21183.67` | `252888.33` | `563.33` | `2816` |

**Paired deltas vs `native` (raw unedited from `eval-report.md`):**
- `aek_vs_native`: Accept `+33.3%`, First-Pass `+33.3%`, Wall `+45.44s` (`+54.37%`), In Tok `+12431.33`, Out Tok `+7358.67`, Churn `+189.00`.
- `ablation:no-routing_vs_native`: Accept `+33.3%`, Wall `+53.65s` (`+64.18%`), In Tok `+13702.33`, Out Tok `+6377.00`.
- `ablation:no-skills_vs_native`: Accept `+33.3%`, Wall `+33.46s` (`+40.03%`), In Tok `+9019.33`, Out Tok `+5534.33`.
- `ablation:no-gates_vs_native`: Accept `+33.3%`, Wall `+58.42s` (`+69.90%`), In Tok `+15751.67`, Out Tok `+9095.33`.

> **Critical Honesty Note on `py-ledger` `native` Trial 3:**
> Trial 3 of `native` exited in `4.07s` with `0` tokens and `0` files changed because `agy` hit a transient backend infrastructure error: `{"status":"ERROR","error":"failed to start conversation: backend returned an empty conversation id"}`. On the `2` trials where `native` actually started (`112.12s` and `134.56s`), `native` scored `2/2` (`100%`) acceptance and `100%` first-pass with mean `123.34s` (vs. `aek` `129.02s`, `+4.60%` wall-clock on completed sessions). Therefore, **we do NOT claim AEK beat `native` on task correctness on `py-ledger`**.

#### Live Ablation Takeaways (`py-ledger`)
1. **`ablation:no-skills` (`117.04s`, `616 B` context) was faster and lighter than full `aek` (`129.02s`, `2,971 B` context)** while still achieving `3/3` PASS: on a clearly specified multi-file prompt with `gemini-4-hydrogen-high`, reading bundled workflow skill bodies added `~12s` and `~3.4k` input tokens without raising pass rate.
2. **`ablation:no-routing` (`137.23s`, `+8.21s` vs `aek`)** skipped `aek plan` and forced fixed `STANDARD` + pre-seeded `eval-default` (`evidence.json` showed `aek verify` reused cached fingerprints on re-check).
3. **`ablation:no-gates` (`142.00s`)** stripped `checks[]` and the `AGENTS.md` verification rule; when the agent still invoked `aek verify`, `evidence.json` honestly stayed fail-closed at `overall_status: "NOT_RUN"` (`no-deterministic-checks`), while the agent spent extra time running tests manually (`+12.98s` slower than `aek`).

### 3.2 `ts-taskboard` (`phase05-ts-taskboard`, 2 arms × 3 trials = 6 trials)

| Arm | n | Accept / Reg / First-Pass | Unsup. Claims | Wall Mean (s) | Wall Min / Max (s) | Wall Stdev | In Tok Mean | Out Tok Mean | Cached Tok Mean | Churn Mean | Context B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| `native` | 3 | `100.0%` / `100.0%` / `100.0%` | 0 | `135.89` | `124.91` / `156.95` | `18.24` | `49225.00` | `22021.67` | `185922.00` | `638.00` | `0` |
| `aek` | 3 | `100.0%` / `100.0%` / `100.0%` | 0 | `156.03` | `145.36` / `167.11` | `10.88` | `57274.67` | `22869.00` | `299042.00` | `578.33` | `2971` |
| **Paired Δ (`aek - native`)** | 3 | `0.0%` / `0.0%` / `0.0%` | `0.00` | **`+20.13s` (`+14.82%`)** | — | — | `+8049.67` | `+847.33` | `+113120.00` | `-59.67` | `+2971` |

### 3.3 `brownfield-billing` (`phase05-brownfield-billing`, 2 arms × 3 trials = 6 trials)

| Arm | n | Accept / Reg / First-Pass | Unsup. Claims | Wall Mean (s) | Wall Min / Max (s) | Wall Stdev | In Tok Mean | Out Tok Mean | Cached Tok Mean | Churn Mean | Context B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| `native` | 3 | `100.0%` / `100.0%` / `100.0%` | 0 | `100.08` | `95.72` / `106.37` | `5.58` | `44632.00` | `15749.33` | `134026.33` | `317.67` | `0` |
| `aek` | 3 | `100.0%` / `100.0%` / `100.0%` | 0 | `121.72` | `114.84` / `133.82` | `10.51` | `50878.00` | `16636.67` | `268837.33` | `318.33` | `3018` |
| **Paired Δ (`aek - native`)** | 3 | `0.0%` / `0.0%` / `0.0%` | `0.00` | **`+21.65s` (`+21.63%`)** | — | — | `+6246.00` | `+887.33` | `+134811.00` | `+0.67` | `+3018` |

---

## 4. `FAST`-Path Overhead Investigation & Optimization (`py-textstats`)

Phase 4 observed `+46.19%` wall-clock overhead (`+20.44s`, 1 trial) on `py-textstats`, above ADR-0006's `<= 15%` aspirational target. We re-ran `py-textstats` at `trials_per_arm = 3`:

1. **Pre-optimization 3-trial baseline (`phase05-py-textstats`):**
   - `native`: `3/3` PASS, wall mean `48.93s` (`min=43.14s`, `max=55.25s`, `stdev=6.07s`), `31,716.00` in / `5,034.33` out tokens.
   - `aek`: `3/3` PASS, wall mean `61.84s` (`min=59.84s`, `max=65.12s`, `stdev=2.86s`), `34,219.33` in / `5,844.33` out tokens.
   - **Confirmed overhead:** `+12.91s` (`+26.38%`), exceeding `15%`.
2. **Root-cause diagnosis from trial transcripts:**
   - On simple `FAST` tasks (`<= 3` files, `rapid` profile), `AGENTS.md` and `aek-bugfix`/`aek-feature` instructed the agent to run `aek plan` alone first, load skill files, run `aek status --complete-phase` bookkeeping, run `pytest -v` directly, and then run `aek verify` (which executed `pytest` a second time) and `aek status`.
3. **Minimal optimization applied (`98fc9d1`):**
   - Updated `render_agents_block()` in `src/aek/adapters/base.py` (keeping `<= 1,500`-byte cap and exact ablation line prefixes) and `FAST` guidance in `aek-bugfix/SKILL.md` and `aek-feature/SKILL.md` so on `FAST` tasks the agent batches `aek plan` with file inspection, skips loading skill docs and `aek status` bookkeeping, and runs `aek verify` once (without a duplicate `pytest` command before it or `aek status` after a passing gate).
4. **Post-optimization 3-trial measurement (`phase05-py-textstats-post-opt`):**

| Run (`py-textstats`, `n=3/arm`) | `native` Wall Mean (stdev) | `aek` Wall Mean (stdev) | Paired Wall Δ | Overhead % | Paired In Tok Δ | Paired Out Tok Δ | Accept / First-Pass / Unsup |
|---|---:|---:|---:|---:|---:|---:|---|
| Pre-optimization (`phase05-py-textstats`) | `48.93s` (`6.07s`) | `61.84s` (`2.86s`) | `+12.91s` | **`+26.38%`** | `+2503.33` | `+810.00` | `100%` / `100%` / `0` both arms |
| Post-optimization (`phase05-py-textstats-post-opt`) | `46.81s` (`8.28s`) | `41.62s` (`2.12s`) | **`-5.19s`** | **`-11.09%`** | `-3434.00` | `-399.33` | `100%` / `100%` / `0` both arms |

Every post-opt `aek` trial routed to `FAST` and produced a schema-valid `evidence.json` with `overall_status == "PASS"` (`pytest: PASS`). Note that `n=3` has natural run-to-run variance (`native` stdev `8.28s`), so `-11.09%` shows the streamlining eliminated the reproducible `>15%` FAST-path penalty rather than proving AEK is inherently faster than bare native.

---

## 5. Honest Assessment & Sample-Size Limits

1. **No correctness advantage demonstrated here:** Across all 4 fixtures, `gemini-4-hydrogen-high` (`--effort high`) solved `100%` of completed sessions in both `native` and `aek` arms (`11/11` completed `native` sessions excluding the 1 transient backend startup error on `py-ledger` trial 3; `12/12` `aek` sessions; `9/9` `py-ledger` ablation sessions). Well-specified benchmark prompts leave no correctness headroom for AEK to outperform `native` on pass rate alone.
2. **Governance & evidence benefits vs. token/latency cost:** AEK added machine-verifiable `evidence.json` artifacts (`PASS` on all `12/12` `aek` trials), zero-destructive adoption on brownfield configs, and slightly tighter wall-clock stdev on `ts-taskboard` (`10.88s` vs `18.24s`) and `py-textstats` (`2.12s` vs `8.28s`), at the cost of `+14.82%` to `+21.63%` wall-clock time on `STANDARD`-sized multi-file tasks (`ts-taskboard`, `brownfield-billing`) and `2,971–3,222` injected context bytes.
3. **Sample-size limit:** `trials_per_arm = 3` enables mean/stdev estimation per ADR-0006, but remains a small sample (`n=3`) and reflects one model (`gemini-4-hydrogen-high`) under one profile (`rapid`).

---

## 6. Test Suite & Dependencies Verification

- **Dependencies:** Zero new runtime or test dependencies added (`pyproject.toml` unchanged).
- **Full suite verification (login shell, after final code/test edits):**
  ```text
  $ zsh -l -c 'cd /Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase05 && PYTHONPATH=src python3 -m pytest -q'
  62 passed, 1 warning in 56.24s
  ```
  *(Single warning is the pre-existing `pytest_asyncio` Python 3.14 `asyncio.get_event_loop_policy` `DeprecationWarning`.)*
  Added `6` new Phase 5 tests in `tests/test_phase05_fixtures.py` on top of the `56` Phase 1–4 tests.

---

## 7. Known Limitations & Left for Phase 6

### Known Limitations
1. **Single-model, `rapid`-profile live evals:** Phase 5 tested `antigravity` (`gemini-4-hydrogen-high`, `rapid`); `standard`/`regulated` live sessions and weaker/faster models (where AEK guardrails may affect pass rates) were not benchmarked.
2. **`py-ledger` `native` trial 3 infrastructure error:** 1 of 3 `native` trials on `py-ledger` aborted at `4.07s` in `agy` startup (`backend returned an empty conversation id`), making raw `aek_vs_native` deltas on `py-ledger` reflect that transient error unless compared against the `2` completed `native` sessions.
3. **`codex`, `copilot`, `generic` adapters remain `UNVERIFIED`:** Unchanged from Phase 3.

### Left for Phase 6
- Independent **Gate R2** pre-release adversarial review by Gemini 4 Carbon (per `docs/ORCHESTRATION.md` amendment).
- Release preparation, documentation review (install/upgrade/removal docs per `BRIEF.md` MVP acceptance criteria), and final merge/release checks.

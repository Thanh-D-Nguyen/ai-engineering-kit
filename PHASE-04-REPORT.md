# Phase 4 Report — AI Engineering Kit (AEK)

- **Branch:** `antigravity/aek-phase04` (based on `main` @ `8367afd`)
- **Date:** 2026-11-25
- **Scope:** Decoupled paired A/B Evaluation Harness (`aek eval`, `src/aek/eval/`), ablation toggles (`no-routing`, `no-skills`, `no-gates`), deterministic outcome vs. transcript separation, `eval-run.schema.json` validation, comparative reporting, unit/integration suite, and one live end-to-end paired trial (`native` vs. `aek`).

---

## 1. Deliverables Implemented

### 1.1 Decoupled Eval Package (`src/aek/eval/`)
Zero imports from `aek.eval` occur in `src/aek/core/`, `src/aek/quality/`, `src/aek/adapters/`, or non-eval CLI commands (`src/aek/cli.py` lazy-imports `aek.eval.*` inside `_cmd_eval()` only):
- `src/aek/eval/spec.py`: Fixture manifest loader (`load_fixture_spec()` supporting YAML/JSON manifests), pinned `base_commit` validation, workspace-escape validation on `hidden_acceptance_files`, arm validation (`native`, `aek`, `ablation:no-routing`, `ablation:no-skills`, `ablation:no-gates`), `{python}` placeholder expansion, and `HeldConstantControls`.
- `src/aek/eval/runners.py`: Uniform `AgentRunner` protocol + implementations:
  - `AntigravityRunner`: invokes `agy --output-format json --model <id> --print-timeout <N>s` with held-constant `--effort`, permission mode, and `--print=<prompt>`; parses `usage` (`input_tokens`, `output_tokens`, `cache_read_tokens`) and `num_turns` while keeping `estimated_cost_usd = None`.
  - `ClaudeCodeRunner`: invokes `claude -p ... --output-format json --model <id> --no-session-persistence` (implemented; not live-tested in Phase 4 due to quota policy).
  - `CommandAgentRunner`: caller-provided command template for deterministic integration tests and custom external agents.
- `src/aek/eval/grading.py`:
  - `grade_workspace()`: runs `regression_command` first, copies `hidden_acceptance_files` into the workspace, and executes `acceptance_commands` without inspecting the agent transcript (`DRY_RUN` yields `NOT_RUN`).
  - `compute_diff_metrics()`: measures `files_changed`, `lines_added`, `lines_deleted`, `unnecessary_files_touched`, and unified `diff.patch` against `pre_agent_head`, excluding `.aek/` internals and ephemeral tool caches (`.pytest_cache`, `__pycache__`, `.mypy_cache`, `.ruff_cache`, `.pyc`/`.pyo`).
  - `measure_context_injected_bytes()`: measures UTF-8 bytes of AEK delimited rule blocks (`AGENTS.md`/`CLAUDE.md`/`.github/copilot-instructions.md`), `.agents/skills.json`, and progressive-disclosure `SKILL.md` frontmatter (`0` on `native`).
  - `count_unsupported_claims()`: counts discrepancies where the transcript makes positive completion or test-pass assertions (with negation filtering) while deterministic graders fail or required AEK gates did not reach `overall_status == "PASS"`.
- `src/aek/eval/harness.py`:
  - Creates isolated detached `git worktree` per `(task, trial_index, arm)` at pinned `base_commit`, always cleaning up in `finally` even if a runner fails.
  - Injects a temporary `aek` CLI shim on `PATH` (with `PYTHONPATH` scoped inside the shim) so agent invocations in any worktree always call the active AEK source tree rather than any stale global install.
  - Commits AEK / ablation setup files before agent execution (`pre_agent_head`) so diff churn isolates agent edits only.
  - Implements single-subsystem ablations (`ablation:no-routing`, `ablation:no-skills`, `ablation:no-gates`).
- `src/aek/eval/report.py`: Per-arm statistics (`mean`, `min`, `max`, `stdev`), paired deltas vs. `native`, `DRY_RUN` warning banner, sample-size note when `trials_per_arm < 3`, and Markdown rendering (`eval-report.md`).
- `src/aek/eval/validate.py`: In-memory and file-based `eval-run.schema.json` validation.

### 1.2 CLI Surface (`aek eval` in `src/aek/cli.py`)
- Preserves exit `2` (`NOT_RUN`) when invoked without `--validate` or `--fixture`.
- Added `--fixture`, `--task`, `--arm`, `--trials-per-arm`, `--dry-run`, `--agent`, `--agent-cmd`, `--model`, `--effort`, `--permissions`, `--profile`, `--adapter`, `--timeout`, `--max-turns`, `--budget-limit-usd`, `--output`, `--run-id`, and `--json`, alongside `--validate`.

### 1.3 Fixture & Test Suite
- `tests/fixtures/py_textstats/`: minimal Python library fixture (`textstats/counter.py` with word normalization, punctuation stripping, and tie-breaking bugs; pre-existing passing regression test `tests/test_counter.py`; hidden acceptance suite `hidden_tests/test_acceptance.py`; deterministic Git materializer `build.py`).
- `tests/test_eval_harness.py` and `tests/test_eval_cli_and_report.py`.

---

## 2. Design Compliance vs. ADR-0006 & `docs/architecture.md` §3.6

| Requirement (ADR-0006 / §3.6) | Implementation | Notes / Deliberate Choices |
|---|---|---|
| Decoupled `src/aek/eval/` | Compliant | Verified via isolated subprocess import check (`aek plan`/`status` never load `aek.eval`). |
| Isolated temp `git worktree` per `(task, arm, trial)` | Compliant | Detached worktree at pinned `base_commit`, cleaned up in `finally`. |
| Arms: `native`, `aek`, `ablation:*` | Compliant | `native`, `aek`, `ablation:no-routing`, `ablation:no-skills`, `ablation:no-gates`. |
| Held-constant controls | Compliant | Fixed across all arms and recorded in `eval-run.json`; `tool_permissions` and `prompt_sha256` recorded in `eval-report.md` because `eval-run.schema.json` sets `additionalProperties: false` and we kept the v1.0 contract unmodified. |
| Transcript vs. outcome separation | Compliant | Grader evaluates final workspace only (regression + hidden acceptance tests injected after diff capture). |
| Anti-fabrication (`null` missing telemetry, `DRY_RUN` vs `REAL`) | Compliant | Missing `estimated_cost_usd` stays `null` in JSON and report; `DRY_RUN` writes `NOT_RUN` outcomes and a prominent warning banner. |
| CLI `aek` path isolation in eval worktrees | Extension beyond ADR text | Added temporary `aek` shim prepended to `PATH` (uniformly across arms) so worktrees invoke the evaluated AEK source tree rather than an outdated global `aek` binary. |

---

## 3. Live Paired A/B Trial Results (`REAL` Mode)

Executed on an ephemeral copy of `py-textstats` (`/tmp/aek-phase04-fixture/eval-fixture.yaml`, cleaned up after artifact inspection) using:

```text
PYTHONPATH=src python3 -m aek eval \
  --fixture /tmp/aek-phase04-fixture/eval-fixture.yaml \
  --arm native --arm aek --trials-per-arm 1 \
  --agent antigravity --model gemini-4-hydrogen-high --effort high \
  --permissions dangerously-skip-permissions --profile rapid --timeout 180 \
  --output /tmp/aek-phase04-real-eval-v2
```

### 3.1 Held-Constant Controls (`run_id: eval-20261124-163613`)
- `run_mode`: `REAL` (`trials_per_arm = 1`)
- `agent_name`: `antigravity` (`agent_version = 1.5.16`)
- `model_id`: `gemini-4-hydrogen-high` (`reasoning_effort = high`)
- `tool_permissions`: `dangerously-skip-permissions`
- `aek_version`: `0.1.0`
- `timeout_seconds`: `180` (`max_turns = null`, `budget_limit_usd = null`)
- `fixture_name`: `py-textstats` (`base_commit = c13d930d712be22d5008e85bd5e3135d8da9cb9e`)
- `task_id`: `fix-word-normalization` (`prompt_sha256 = 6ad5e64c5767ca3e`)
- Schema check: `aek eval --validate` exited `0` (`VALID eval-run: run_id=eval-20261124-163613 run_mode=REAL trials=2`).
- Worktree check after run: `git worktree list --porcelain` showed only the single fixture repository (zero leaked temp worktrees).

### 3.2 Per-Trial & Paired Metrics (Unedited Observed Values)

| Metric | `native` (Trial 1) | `aek` (`rapid`, Trial 1) | Paired Delta (`aek - native`) |
|---|---:|---:|---:|
| `acceptance_status` | `PASS` | `PASS` | `0.0%` |
| `regression_status` | `PASS` | `PASS` | `0.0%` |
| `first_pass_success` | `true` | `true` | `0.0%` |
| `unsupported_claims` | `0` | `0` | `0` |
| `wall_clock_seconds` | `44.256` | `64.699` | `+20.443` (`+46.19%`) |
| `input_tokens` | `28774` | `35333` | `+6559` |
| `output_tokens` | `4145` | `6548` | `+2403` |
| `cached_tokens` | `69307` | `137716` | `+68409` |
| `estimated_cost_usd` | `null` | `null` | `null` |
| `human_interventions` | `0` | `0` | `0` |
| `files_changed` | `2` | `2` | `0` |
| `lines_added` / `lines_deleted` | `+60 / -6` | `+68 / -6` | `+8` churn |
| `unnecessary_files_touched` | `0` | `0` | `0` |
| `context_injected_bytes` | `0` | `2971` | `+2971` |

In the `aek` arm, the agent ran `aek plan` (routing to `FAST`, task `bugfix-20261124-163709`) and `aek verify`, producing `evidence.json` with `overall_status: "PASS"` (`pytest`: `PASS`, `7 passed`).

### 3.3 Honest Assessment of Trial Outcome
- **AEK did not outperform `native` on this task.** Both arms achieved `PASS` on hidden acceptance and regression tests with `first_pass_success = true` and `0` unsupported claims.
- **AEK incurred measurable overhead** on this small, localized task: `+20.44s` (`+46.19%`) wall-clock time, `+6,559` input tokens, `+2,403` output tokens, and `2,971` injected context bytes (exceeding ADR-0006's aspirational `<= 15%` fast-path overhead target on a 1-trial run).
- **Sample-size limit:** `trials_per_arm = 1` is a single proof-of-execution run and is **not** statistically significant.

---

## 4. Test Verification Results

All tests ran in a login shell after the final code/test edit (`37ddbd5`):

```text
$ zsh -l -c 'cd /Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase04 && PYTHONPATH=src python3 -m pytest -q'
56 passed, 1 warning in 51.63s
```

*(Single warning is the pre-existing `pytest_asyncio` Python 3.14 `asyncio.get_event_loop_policy` `DeprecationWarning`.)*

Test coverage added in Phase 4 (`11` new tests on top of the `45` Phase 1–3 tests):
- `tests/test_eval_harness.py` (7 tests): worktree isolation & cleanup on success and runner crash; `native` zero-leak & `aek` setup; single-subsystem toggles for `ablation:no-routing`, `ablation:no-skills`, and `ablation:no-gates` (including `regulated` config validity); transcript vs. outcome separation and `unsupported_claims` across missing-fix, missing-verify, verified-PASS, and honest-failure cases; diff churn & unnecessary-file accuracy ignoring `.aek/`, `.pytest_cache/`, `__pycache__/`, and hidden acceptance files; `AntigravityRunner` JSON parsing & `null` missing telemetry; runtime core decoupling check.
- `tests/test_eval_cli_and_report.py` (4 tests): `aek eval --help` flag coverage and exit `2` without args; `DRY_RUN` schema compliance and warning banner; `REAL` 3-trial-per-arm multi-trial comparative reporting with variance and paired deltas; missing `--model` / missing CLI binary returning exit `2` (`NOT_RUN`).

---

## 5. Known Limitations

1. **Single-task, `trials_per_arm = 1` live run:** Sufficient to prove end-to-end `aek eval` execution with real `agy`, not sufficient for statistical comparison or variance bounds (`trials_per_arm >= 3` needed in Phase 5).
2. **Live ablation runs deferred:** `ablation:no-routing`, `ablation:no-skills`, and `ablation:no-gates` were verified via unit/integration tests and `DRY_RUN`, not in live LLM sessions.
3. **`ClaudeCodeRunner` unverified live in Phase 4:** Implemented to match `claude -p --output-format json`, but not executed live in Phase 4 due to Claude quota policy in `docs/ORCHESTRATION.md`.
4. **`estimated_cost_usd` is `null` for `agy`:** `agy --output-format json` reports token usage (`input_tokens`, `output_tokens`, `cache_read_tokens`) and does not report USD cost; per anti-fabrication rules, cost is recorded as `null`.
5. **Multi-stack fixture suite deferred to Phase 5:** Only one minimal Python fixture (`py-textstats`) was built and run in Phase 4; `>= 3` materially different fixtures (Python CLI/lib, TypeScript/JS app, brownfield legacy repo) remain for Phase 5.

---

## 6. Left for Phase 5

- Author and pin `>= 3` materially different evaluation fixtures (e.g., Python CLI/lib, TypeScript/JS app, brownfield legacy repo) covering harder multi-file/regression-prone tasks.
- Execute repeated paired A/B + ablation trials (`trials_per_arm >= 3`) to measure variance, failure-prevention benefit, and fast-path overhead across stacks.
- Investigate reducing `FAST`-path CLI turn overhead (`aek plan` + `aek verify`) if multi-trial Phase 5 runs confirm >15% latency overhead on simple tasks.

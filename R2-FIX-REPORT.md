# Gate R2 Fix Report (`antigravity/aek-r2-fixes`)

- **Branch:** `antigravity/aek-r2-fixes` (based on `main` @ `91ab6af`)
- **Specification:** `docs/reviews/R2-REVIEW.md` (Gate R2 Carbon review: `2 P0`, `4 P1`, `5 P2`, `3 P3`)
- **Status:** All `2 P0`, `4 P1`, `5 P2`, and `3 P3` findings fixed and verified. Large structural refactors (`Adapter` boilerplate dedup, `workflows.py` trim) deliberately left open per task instructions.

---

## Per-Finding Disposition

### P0 (Release Blockers)

| ID | Finding & Probe | Fix Applied | Regression Test |
|---|---|---|---|
| **P0-1** | `sensitive_path` human gate bypassed when task starts on `DEEP` (`src/aek/core/state.py`, `src/aek/quality/gates.py`, **Probe 1**) | Removed the `PATH_ORDER[current_path] < PATH_ORDER["DEEP"]` guard around sensitive-path detection in `detect_and_apply_escalations` (`src/aek/core/state.py`). Newly touched `sensitive_paths` are always merged into `state["classification"]["signals"]["sensitive_paths_matched"]`, `risk` is set to `"high"`, and an escalation record is emitted regardless of `current_path`. Also updated `_active_human_triggers` (`src/aek/quality/gates.py`) to match live `changed_files` directly against `config.sensitive_paths`. | `tests/test_r2_regressions.py::test_r2_p0_1_probe1_deep_task_touching_sensitive_path_requires_human_approval` |
| **P0-2** | Symlinked `.aek/tasks` or adapter/skill directories escape `repo_root` on write (`src/aek/core/state.py`, `src/aek/adapters/antigravity.py`, `src/aek/adapters/base.py`, **Probes 4A & 4B**) | Added shared `ensure_repo_contained_path(repo_root, target, label=...)` in `src/aek/core/io.py` that walks every path component forward from `repo_root.resolve()` and enforces resolved containment under `repo_root.resolve()`. Wired into `tasks_root`, `task_dir`, `task_state_path`, `project_config_path`, `ensure_aek_gitignore`, `evidence_file_path`, `workspace_skills_dir`, `AntigravityAdapter` (`plan_sync`/`apply_sync`/`remove_sync`/`doctor_check`, pre-validating all targets before any file write), and all `adapters/base.py` managed rules & staged skills helpers. | `tests/test_r2_regressions.py::test_r2_p0_2_probes_4a_4b_symlink_write_containment` |

### P1 (Acceptance-Criteria / Hardening Fixes)

| ID | Finding & Probe | Fix Applied | Regression Test |
|---|---|---|---|
| **P1-1** | Required semantic gate dismissed via `NOT_APPLICABLE` with zero refs/notes (`src/aek/quality/gates.py`, **Probe 3**) | Updated `run_verify` in `src/aek/quality/gates.py` to reject `NOT_APPLICABLE` on `architecture-and-requirements` whenever `route.path` is in `require_semantic_review_on` without a `check_waiver` covering `require_semantic_review_on` (and reset any prior unwaived `NOT_APPLICABLE` entry to `NOT_RUN`). Required non-empty `--notes` for any `NOT_APPLICABLE` semantic update (custom or waived). Also clears stale `NOT_RUN` default entries when `require_semantic_review_on` is waived. | `tests/test_r2_regressions.py::test_r2_p1_1_probe3_semantic_not_applicable_rejected_on_required_gate` |
| **P1-2** | `FAST` non-code task editing code files bypasses `min_path_for_code` (`src/aek/core/state.py`, **Probe 2**) | Updated `detect_and_apply_escalations` (`src/aek/core/state.py`) to evaluate `any(not is_non_code_path(p) for p in all_scope)` and escalate `target_path` to at least `effective_policy["min_path_for_code"]` (merging phases and re-selecting skills). | `tests/test_r2_regressions.py::test_r2_p1_2_probe2_fast_docs_task_editing_code_escalates_to_min_path_for_code` |
| **P1-3** | `_detect_python_executable` bakes AEK's own venv `sys.executable` into `.aek/project.yaml`; missing `pytest` reports `FAIL` (`src/aek/core/config.py`, `src/aek/quality/runner.py`, **Spot-Check #4**) | Changed `_detect_python_executable` (`src/aek/core/config.py`) to emit portable relative `.venv/bin/python` / `.venv/bin/python3` / `.venv\Scripts\python.exe` if the target repo has `.venv`, else `python3` (`python` on Windows), never `sys.executable`. Updated `run_deterministic_check` (`src/aek/quality/runner.py`) to detect `python -m <mod>` failing with empty stdout and `No module named <mod>` on stderr and report `NOT_RUN` instead of `FAIL`, while keeping real test `ModuleNotFoundError` failures as `FAIL`. | `tests/test_r2_regressions.py::test_r2_p1_3_spot_check_4_portable_python_and_missing_pytest_is_not_run`, `tests/test_p2_p3_regressions.py::test_p2_pytest_detection_uses_portable_commands_and_127_is_not_run` |
| **P1-4** | `redact_secrets` misses `AWS_SECRET_ACCESS_KEY`, JSON-quoted/escaped secrets, basic-auth URLs, and `*_TOKEN`/`*_SECRET` (`src/aek/core/io.py`, **Probe 5**) | Added `_BASIC_AUTH_URL_RE` (`https://user:pass@host`) and extended `_ENV_SECRET_RE` + `_replace_env_secret` (`src/aek/core/io.py`) to cover `SECRET_ACCESS_KEY`, `*_TOKEN`, `*_SECRET` (preserving word boundaries so `input_tokens` / `output_tokens` / `sha256` are untouched), JSON-quoted keys (`{"api_key": "..."}`), and JSON-escaped quotes (`API_KEY=\"...\"`). | `tests/test_r2_regressions.py::test_r2_p1_4_probe5_secret_redaction_covers_aws_json_escaped_basic_auth_and_tokens` |

### P2 Fixes

| ID | Finding & Probe | Fix Applied | Regression Test |
|---|---|---|---|
| **P2-1** | Case-sensitive `sensitive_paths` bypass on macOS/Windows (`src/aek/core/glob.py`, `src/aek/core/router.py`, `src/aek/core/state.py`, `src/aek/quality/gates.py`, **Probe 4C**) | Added `_canonicalize_existing_case` in `resolve_repo_rel` (on macOS/Windows) and `ignore_case=True` support in `posix_glob_match` / `match_any_glob`, enabled for all `sensitive_paths` checks in `classify_and_route`, `detect_and_apply_escalations`, and `_active_human_triggers`. | `tests/test_r2_regressions.py::test_r2_p2_1_probe4c_case_insensitive_sensitive_paths` |
| **P2-2** | `evaluate_evidence_staleness` ignores `profile`, `route_path`, and missing semantic/human gates (`src/aek/quality/gates.py`, **Probe 7**) | Extended `evaluate_evidence_staleness` to flag `evidence["profile"] != config.profile`, `evidence["route_path"] != state["route"]["path"]`, missing/unwaived-`NOT_APPLICABLE` `architecture-and-requirements` when required, and missing active human decision gates. | `tests/test_r2_regressions.py::test_r2_p2_2_probe7_evidence_staleness_detects_route_profile_and_gate_changes` |
| **P2-3** | Windows `quote_command_arg` leaves `cmd.exe` metacharacters unquoted (`src/aek/core/io.py`, **Probe 6**) | Added `_quote_windows_cmd_arg` (called by `quote_command_arg` on `os.name == "nt"`) to reject `\r`/`\n`/`\x00`, quote arguments containing `cmd.exe` metacharacters (`&|<>^()%!"`), double trailing backslashes, and escape `%` as `%%`. | `tests/test_r2_regressions.py::test_r2_p2_3_and_p3_1_probe6_windows_quoting_and_eval_runner_safety` |
| **P2-4** | Eval harness discards runner error/timeout and leaves `aek-verification-before-completion` staged in `ablation:no-gates` (`contracts/eval-run.schema.json`, `src/aek/assets/schemas/eval-run.schema.json`, `src/aek/eval/harness.py`, `src/aek/eval/report.py`) | Added optional `runner.{exit_code,timed_out,error,infra_error}` object to `eval-run.schema.json` (both `contracts/` and bundled `src/aek/assets/schemas/`), populated it in `_execute_single_trial`, separated `infra_error_count` / excluded infra-error trials from completed averages and paired deltas in `summarize_eval_run` and `format_markdown_report`, and removed `aek-verification-before-completion` in `ablation:no-gates`. | `tests/test_r2_regressions.py::test_r2_p2_4_eval_infra_errors_separated_and_no_gates_unstages_verification_skill` |
| **P2-5** | `NON_CODE_EXTENSIONS`/`NON_CODE_FILENAMES` misclassify `requirements.txt`, `CODEOWNERS`, `.mdx`, `.svg` (`src/aek/core/glob.py`, **Probe 8**) | Removed `.mdx`, `.svg`, and `CODEOWNERS` from non-code sets, and explicitly classified `CMakeLists.txt`, `requirements*.txt`, and `constraints*.txt` as code in `is_non_code_path`. | `tests/test_r2_regressions.py::test_r2_p2_5_probe8_non_code_classification_tightened` |

### P3 Fixes

| ID | Finding & Probe | Fix Applied | Regression Test |
|---|---|---|---|
| **P3-1** | `ClaudeCodeRunner` omits `--` before prompt; runners silently drop unsupported control flags (`src/aek/eval/runners.py`, `src/aek/eval/harness.py`, **Probe 6**) | Updated `ClaudeCodeRunner.build_command` to emit `["claude", "-p", ..., "--", request.prompt]` and added explicit rejection (`ValueError`) for unsupported controls (`AntigravityRunner`: `max_turns`, `budget_limit_usd`; `ClaudeCodeRunner`: `reasoning_effort`, `budget_limit_usd`), enforced up front in `run_eval` via `validate_runner_controls`. | `tests/test_r2_regressions.py::test_r2_p2_3_and_p3_1_probe6_windows_quoting_and_eval_runner_safety` |
| **P3-2** | `AntigravityAdapter.apply_sync` never prunes removed skills; uncommitted `aek init` files trigger noisy scope expansion (`src/aek/adapters/antigravity.py`, `docs/INSTALL.md`, `README.md`) | Added stale-skill pruning in `AntigravityAdapter.plan_sync` and `apply_sync` (with containment verification), and documented committing `aek init` setup files in `docs/INSTALL.md` and `README.md` before starting tasks. | `tests/test_r2_regressions.py::test_r2_p3_2_and_p3_3_skill_pruning_and_fast_verify_progress` |
| **P3-3** | Dead `allow_downgrade` / `_has_recorded_downgrade_waiver` code; `FAST` completed tasks show `1/3` steps (`src/aek/core/state.py`, `src/aek/quality/gates.py`, `src/aek/core/workflows.py`) | Removed unreachable `_has_recorded_downgrade_waiver` and `allow_downgrade` parameter from `src/aek/core/state.py`. Updated `run_verify` (`src/aek/quality/gates.py`) to mark pending `inspect`/`modify` phases `"skipped"` when `FAST` verification passes, and updated `summarize_workflow_progress` (`src/aek/core/workflows.py`) to count `"skipped"` phases as done. | `tests/test_r2_regressions.py::test_r2_p3_2_and_p3_3_skill_pruning_and_fast_verify_progress` |

---

## Verification Summary

1. **Full Test Suite (Login Shell):**
   - Command: `zsh -l -c 'PYTHONPATH=src python3 -m pytest -q'`
   - Result: **`80 passed, 1 warning in 69.41s`** (pre-existing `pytest_asyncio` Python 3.14 `DeprecationWarning`; `68` existing tests including 2 updated for portable `python3 -m pytest -q` + `12` new Gate R2 regression tests in `tests/test_r2_regressions.py`).
2. **Preserved Phase 5 Eval Artifacts Schema Check:**
   - Command: `zsh -l -c 'for f in docs/evals/phase05-*/eval-run.json; do PYTHONPATH=src python3 -m aek eval --validate "$f" || exit 1; done'`
   - Result: All 5 files validated cleanly (`phase05-brownfield-billing`, `phase05-py-ledger`, `phase05-py-textstats-post-opt`, `phase05-py-textstats`, `phase05-ts-taskboard`).
3. **Clean-Checkout Live Spot-Check #4:**
   - Materialized `git archive HEAD` into a clean temp dir, created a fresh venv and ran `pip install`, initialized a Python target repo without `.venv` via `aek init --profile rapid`:
     - `.aek/project.yaml` recorded `command: python3 -m pytest -q` (no AEK venv path).
     - `aek doctor` passed (`rc=0`).
     - `aek verify --task t1 --json` under the fresh venv without `pytest` exited `2` with `overall_status: "NOT_RUN"`, `deterministic[0].status: "NOT_RUN"`, and `reason: "Python module 'pytest' not installed (No module named pytest)"` (never `rc=1` / `FAIL`).
     - `aek sync --remove` restored `AGENTS.md` byte-for-byte.

---

## Deliberately Left Open

- **Duplicate directory-adapter boilerplate (`src/aek/adapters/{claude_code,codex,copilot}.py`)** and **479-line `workflows.py` step metadata trim (`src/aek/core/workflows.py`):** Per task instructions, these large "Remove / Simplify" refactors were left open rather than rewriting working module structure during a targeted R2 fix round.
- **Historical Phase 5 `docs/evals/phase05-*/eval-run.json` & `eval-report.md`:** Preserved historical Phase 5 eval artifacts were left untouched (all 5 pass schema validation under the updated `eval-run.schema.json`).

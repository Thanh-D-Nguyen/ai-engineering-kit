# Post-Hardening Fix Report — `antigravity/aek-ph-fixes`

- **Base commit:** `main` @ `b0d38ec` (`docs/reviews/POST-HARDENING-CLAUDE-REVIEW.md`, verdict **FAIL**: `2 P0`, `2 P1`, `3 P2`, `6 P3`)
- **Branch:** `antigravity/aek-ph-fixes` (local commits only — not pushed; pending coordinator merge and full OS × Python CI re-check)
- **Scope:** Fixed **only** the `2 P0`, `2 P1`, and `3 P2` findings (`7/7`). All `6 P3` items were left untouched per task scope.
- **Verification summary:**
  - Python `3.11.15` clean venv (`/tmp/aek311`): `aek --version` → `aek 0.1.0`; `pytest -q` → **`89 passed`** (`83` baseline + `6` new tests in `tests/test_post_hardening_regressions.py`).
  - Python `3.14.7` login shell (`PYTHONPATH=src python3 -m pytest -q`): **`89 passed, 1 warning`** (pre-existing `pytest_asyncio` deprecation warning).
  - `ruff check src`: **`All checks passed!`** (both local and `/tmp/aek311`).
  - `mypy src/aek --ignore-missing-imports`: **`Success: no issues found in 31 source files`** (both local and `/tmp/aek311`).
  - `/opt/homebrew/bin/python3.11 -m py_compile` across all `.py` files in `src/`: exit `0`.

---

## Findings Fixed

### P0-1 — Code must import and run on Python 3.11 (declared minimum)
- **Commits:** `0823ee1`, `1708664`
- **Root cause:**
  1. `src/aek/core/io.py:167` placed `"\\"` inside an f-string expression (`f'"{quoted}{"\\" * trailing}"'`), which uses PEP 701 syntax (Python 3.12+) and raises `SyntaxError` on Python 3.11.
  2. During full-suite verification on Python 3.11, `test_r2_p1_3_spot_check_4_portable_python_and_missing_pytest_is_not_run` uncovered a second Python 3.11 incompatibility: Python 3.13+ `venv` writes `.venv/.gitignore` (`*`), whereas Python 3.11 `venv` does not, causing `git ls-files --others --exclude-standard` in `get_git_changed_files()` (`src/aek/core/context.py`) to surface `.venv/bin/python` (a symlink to the host Python binary) and fail `ensure_repo_contained_path()` during `aek verify`. (`SKIP_WALK_DIRS` in `src/aek/quality/gates.py` already ignored `.venv`, while `_IGNORED_SEGMENTS` in `src/aek/core/context.py` did not.)
- **Files changed:**
  - `src/aek/core/io.py` — hoisted `backslashes = "\\" * trailing` out of the f-string expression in `_quote_windows_cmd_arg`.
  - `src/aek/core/context.py` — added `".venv"` to `_IGNORED_SEGMENTS`.
  - `pyproject.toml` — added `[tool.ruff]` with `target-version = "py311"`.
- **Regression tests:** Existing suite + `tests/test_r2_regressions.py::test_r2_p1_3_spot_check_4_portable_python_and_missing_pytest_is_not_run` verified end-to-end inside a clean Python 3.11.15 venv.
- **Evidence:**
  - `find src -name '*.py' -print0 | xargs -0 /opt/homebrew/bin/python3.11 -m py_compile` → exit `0`.
  - `/tmp/aek311/bin/pip install -e ".[dev]"` → `Successfully installed ... aek-0.1.0 ...`.
  - `/tmp/aek311/bin/aek --version` → `aek 0.1.0`.
  - `/tmp/aek311/bin/pytest -q` → `89 passed in 87.33s (0:01:27)`.

### P0-2 — Auto-detected checks must not silently use the unsafe `watch_paths` fingerprint
- **Commit:** `8963a6f`
- **Root cause:** `detect_project_checks` in `src/aek/core/config.py` emitted `watch_paths` on auto-detected `pytest`, `ruff`, `go-test`, and `cargo-test` checks. When `watch_paths` is set, `compute_check_fingerprint` hashes only matched paths and omits `aek:git_head` and `aek:git_diff`, so edits to test fixtures, data files, or config files outside those globs never invalidated a cached `PASS`.
- **Files changed:**
  - `src/aek/core/config.py` — removed `watch_paths` from all auto-generated check entries (`pytest`, `ruff`, `go-test`, `cargo-test`) so auto-detected checks default to the git-diff fallback fingerprint (`aek:git_head` + `aek:git_diff` + changed files).
  - `docs/architecture.md` (§3.2 B) & `docs/INSTALL.md` (§7) — documented that auto-detected checks omit `watch_paths` and that explicit `watch_paths` opt-in invalidates a cached `PASS` only when watched files change.
- **Regression tests added (`tests/test_post_hardening_regressions.py`):**
  - `test_p0_2_detect_project_checks_omits_watch_paths`
  - `test_p0_2_auto_detected_pytest_invalidates_on_unwatched_data_file` (mirrors reviewer repro: `tests/expected.txt` read by `tests/test_data.py`; initial `aek verify` → `PASS`; mutate `tests/expected.txt` → raw `pytest` fails → `aek verify` without `--no-cache` reruns and returns exit `1` / `FAIL`).
- **Evidence:** Both tests pass on Python 3.11 and Python 3.14 as part of the `89 passed` runs.

### P1-1 — Managed files must round-trip byte-exact, including CRLF
- **Commit:** `3adbea8`
- **Root cause:** `src/aek/adapters/base.py` and `src/aek/adapters/antigravity.py` read managed rules and `.agents/skills.json` files with `Path.read_text()` (universal newlines converting `\r\n` → `\n`) and `atomic_write_text` (`src/aek/core/io.py`) wrote with `newline="\n"`, destroying CRLF line endings on round-trip.
- **Files changed:**
  - `src/aek/core/io.py` — added `read_text_preserve_newlines()` (`newline=""`) and `detect_line_ending()`; changed `atomic_write_text` to `newline=""`.
  - `src/aek/adapters/base.py` — updated `render_agents_block(..., newline=...)`, `merge_managed_block`, `remove_managed_block`, `plan_managed_rules_file`, `prepare_managed_rules_write`, `remove_managed_rules_file`, and `doctor_managed_rules_file` to preserve and render the file's detected line ending.
  - `src/aek/adapters/antigravity.py` — updated `.agents/skills.json` reads/merges/removals to preserve detected line endings.
- **Regression tests added (`tests/test_post_hardening_regressions.py`, unskipped on all OSes):**
  - `test_p1_1_crlf_managed_files_round_trip_byte_exact` (CRLF `AGENTS.md` + CRLF `.agents/skills.json` survive `aek init` + `aek doctor` + `aek sync` + `aek sync --remove` byte-for-byte identical).
  - `test_p1_1_crlf_preserved_with_surrounding_user_text`.
- **Evidence:** Both tests pass on Python 3.11 and Python 3.14 as part of the `89 passed` runs.

### P1-2 — Process: gates must look at CI
- **Commit:** `50db494`
- **Root cause:** Prior review gates closed as `PASS` based on single-host macOS/Python 3.14 runs while GitHub Actions `ci` was red on Python 3.11 and Windows, and `STATE.md` still claimed plain "Project COMPLETE".
- **Files changed:**
  - `docs/ORCHESTRATION.md` — added `## Mandatory CI Gate Criterion` requiring green GitHub Actions `ci` on the full OS × Python matrix for the exact reviewed commit with the run URL recorded in the verdict file.
  - `STATE.md` — replaced plain "COMPLETE" claim with accurate post-hardening fix status pending CI-green re-check.
- **Regression tests added:** N/A (process/docs).

### P2-1 — Timeout must kill the whole process tree (`runner.py`)
- **Commit:** `71ae523`
- **Root cause:** `subprocess.run(..., shell=True, timeout=...)` in `src/aek/quality/runner.py` terminated only the shell process on timeout, leaving spawned child processes running as orphans.
- **Files changed:**
  - `src/aek/quality/runner.py` — switched to `subprocess.Popen` with `start_new_session=True` on POSIX and `creationflags=subprocess.CREATE_NEW_PROCESS_GROUP` on Windows; added `_terminate_process_tree()` using `os.killpg(proc.pid, signal.SIGKILL)` on POSIX and `taskkill /T /F /PID <pid>` on Windows upon `TimeoutExpired`.
- **Regression test added (`tests/test_post_hardening_regressions.py`):**
  - `test_p2_1_timeout_kills_whole_process_tree` (shell runs `echo start && <python> -c "sleep(6); write marker.txt"` with `timeout_seconds=2`; asserts `FAIL` / `Timed out after 2s`, sleeps past 7s, and asserts `marker.txt` never appears).
- **Evidence:** Passes on Python 3.11 and Python 3.14 as part of the `89 passed` runs.

### P2-2 — Windows "command not found" must map to `NOT_RUN` (`runner.py`)
- **Commit:** `498b681`
- **Root cause:** Windows `cmd.exe /c <missing>` exits `1` (not `126`/`127`/`9009`) with stderr containing `"is not recognized as an internal or external command"`, causing missing tools on Windows to be classified as `FAIL` instead of `NOT_RUN`.
- **Files changed:**
  - `src/aek/quality/runner.py` — extracted `_classify_check_result()` and classified `rc == 1` with `is not recognized as an internal or external command` on Windows (`os.name == "nt"`) as `NOT_RUN`, while preserving POSIX `126`/`127` behavior.
- **Regression test added (`tests/test_post_hardening_regressions.py`):**
  - `test_p2_2_windows_command_not_found_maps_to_not_run` (covers Windows `rc=1` missing-command stderr, Windows `rc=9009`, Windows real `rc=1` failure, and POSIX `rc=127`/`126`/`1`).
- **Evidence:** Passes on Python 3.11 and Python 3.14 as part of the `89 passed` runs.

### P2-3 — CI must run the kit's own static gates
- **Commit:** `49da04d`
- **Root cause:** `.github/workflows/ci.yml` ran only `pytest` with no `ruff` or `mypy` configuration or steps, allowing Python 3.11 syntax errors and 22+ type errors to ship.
- **Files changed:**
  - `.github/workflows/ci.yml` — added `Run ruff check` (`python -m ruff check src`) and `Run mypy` (`python -m mypy src/aek --ignore-missing-imports`) steps before `Run test suite`.
  - `pyproject.toml` — added `ruff>=0.8` and `mypy>=1.10` to `dev` dependencies, `[tool.ruff.lint] ignore = ["TRY004"]`, and `[tool.mypy]` (`python_version = "3.11"`, `ignore_missing_imports = true`, `disable_error_code = ["import-untyped"]`).
  - `src/aek/quality/gates.py` — renamed second loop variable `upd` → `dec_upd` in `run_verify` and collapsed nested `if`.
  - `src/aek/eval/runners.py` — typed `usage: dict[str, Any]` cleanly in `parse_antigravity_output`, `ClaudeCodeRunner.run`, and `CommandAgentRunner.run`.
  - `src/aek/eval/report.py` — widened `_pair_delta` parameters to `Sequence[float | None]`, changed `_fmt_num` parameter to `float | None`, and parenthesized multiline strings in list literals (`ISC004`).
  - `src/aek/eval/harness.py` — annotated `runner_meta: dict[str, Any]`, updated `datetime.now(UTC)`, sorted imports.
  - `src/aek/cli.py`, `src/aek/core/state.py`, `src/aek/quality/runner.py`, `src/aek/eval/grading.py`, `src/aek/eval/spec.py`, `src/aek/eval/__init__.py` — resolved remaining `UP017`, `SIM102`, `PIE810`, `I001`, and `RUF022` lint findings.
- **Evidence:**
  - `ruff check src` → `All checks passed!` (exit `0`)
  - `mypy src/aek --ignore-missing-imports` → `Success: no issues found in 31 source files` (exit `0`)

---

## Full Verification Log (Post-Final-Code-Edit)

```text
$ find src -name '*.py' -print0 | xargs -0 /opt/homebrew/bin/python3.11 -m py_compile
(exit 0)

$ /tmp/aek311/bin/aek --version
aek 0.1.0

$ /tmp/aek311/bin/python -m ruff check src
All checks passed!

$ /tmp/aek311/bin/python -m mypy src/aek --ignore-missing-imports
Success: no issues found in 31 source files

$ /tmp/aek311/bin/pytest -q
89 passed in 87.33s (0:01:27)

$ zsh -lc 'cd /Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-ph-fixes && PYTHONPATH=src python3 -m pytest -q'
89 passed, 1 warning in 87.51s (0:01:27)

$ ruff check src
All checks passed!

$ mypy src/aek --ignore-missing-imports
Success: no issues found in 31 source files
```

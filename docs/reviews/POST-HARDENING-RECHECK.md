# Post-Hardening Re-Check — Independent Adversarial Review (Carbon)

- **Overall Verdict:** **PASS** (`7/7` P0–P2 findings **FIXED**; `6/6` new regression tests proven to fail on pre-fix code; `89/89` pytest on Python `3.14.7` and Python `3.11.15`; GitHub Actions `ci` `6/6` green on `ab3a41e`)
- **Commit Reviewed:** `ab3a41e4d2d9bbbe27eb33d747728a1fb29214b8` (`carbon/aek-ph-recheck` / `main` @ `ab3a41e`, merging `antigravity/aek-ph-fixes` commits `0823ee1..170c376` over `b0d38ec` / `178dd11`)
- **CI Run URL (Verified Independently):** <https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/45635410339> (`6/6` matrix jobs `success` on `headSha = ab3a41e4d2d9bbbe27eb33d747728a1fb29214b8`)
- **Date:** 2026-11-26
- **Environment:** macOS (Darwin arm64), login `zsh -l` with `fnm` Node `v24.12.0` / `npm 11.7.0`; Python `3.14.7` (`PYTHONPATH=src`) + fresh Homebrew Python `3.11.15` venv (`/tmp/carbon_py311_venv`); fresh scratch fixtures under `/tmp/carbon_*`.
- **Source Packet & Fix Report:** [`docs/reviews/POST-HARDENING-CLAUDE-REVIEW.md`](POST-HARDENING-CLAUDE-REVIEW.md), [`POST-HARDENING-FIX-REPORT.md`](../../POST-HARDENING-FIX-REPORT.md)

---

## Summary Table

| ID | Finding | Verdict | Independent Verification Summary |
|---|---|---|---|
| **P0-1** | Python 3.11 syntax error (`io.py:167`) + 3.11 `.venv` git discovery leak (`context.py`) | **FIXED** | `python3.11 -m py_compile` over `src/` + `tests/` exit `0`; clean 3.11 venv `aek --version` → `aek 0.1.0`; `ruff check src` (`target-version = "py311"`) → `All checks passed!`; `aek verify` inside repo with 3.11 `.venv` (no `.venv/.gitignore`, symlink to `/opt/homebrew`) → `PASS`. |
| **P0-2** | Auto-detected `watch_paths` lets cached `PASS` survive unwatched data-file edits | **FIXED** | `detect_project_checks` emits zero `watch_paths` across all 7 check types; unstaged, untracked, and committed data-file mutations all invalidate cache and return `FAIL` (`rc=1`, `cached=False`) without `--no-cache`; explicit `watch_paths` opt-in preserved and documented. |
| **P1-1** | Managed files destroy CRLF line endings on round-trip | **FIXED** | CRLF `AGENTS.md`, `.agents/skills.json`, `CLAUDE.md`, `.github/copilot-instructions.md`, and mid-file surrounded blocks stay pure CRLF on `init`/`doctor`/`sync` and pass `cmp -s` byte-for-byte after `sync --remove`; tests unskipped on all OSes. |
| **P1-2** | Review gates closed `PASS` while `main` CI was red; `STATE.md` claimed complete | **FIXED** | `docs/ORCHESTRATION.md` has `## Mandatory CI Gate Criterion`; `STATE.md` accurately tracks post-hardening status pending CI-green re-check rather than claiming plain "Project COMPLETE". |
| **P2-1** | Check timeout kills shell only, leaving orphaned child processes | **FIXED** | Both `echo start && python3 -c "sleep(6); write marker"` and a 3-level grandchild tree timed out at ~2s (`FAIL`, `Timed out after 2s`) and wrote neither `marker` nor `grandchild_marker` after >8s; POSIX `os.killpg` + Windows `taskkill /T /F` verified in `runner.py`. |
| **P2-2** | Windows `cmd.exe` missing-command (`rc=1`) classified as `FAIL` instead of `NOT_RUN` | **FIXED** | `_classify_check_result` maps Windows `rc=1` + `'is not recognized as an internal or external command'` and `rc=9009` to `NOT_RUN`, keeps real Windows `rc=1` as `FAIL`, and keeps POSIX `126`/`127`/`1` semantics intact; Windows `3.11` & `3.13` CI jobs green. |
| **P2-3** | CI lacked `ruff` and `mypy` static gates; 22 mypy & 28 ruff errors on `src/` | **FIXED** | `ci.yml` runs `ruff check src` and `mypy src/aek --ignore-missing-imports` before `pytest`; `pyproject.toml` configures both for Python `3.11`; `0` ruff errors and `0` mypy errors on `ab3a41e` with zero new `# type: ignore` or `# noqa` suppressions added. |

---

## Per-Finding Adversarial Verification

### 1. P0-1 — Python 3.11 import & 3.11 `.venv` compatibility — **FIXED**
- **Commands executed (fresh venv `/tmp/carbon_py311_venv` & scratch repo `/tmp/carbon_p01_venv_repo`):**
  ```bash
  find src tests -name "*.py" -print0 | xargs -0 /opt/homebrew/bin/python3.11 -m py_compile
  /opt/homebrew/bin/python3.11 -m venv /tmp/carbon_py311_venv
  /tmp/carbon_py311_venv/bin/pip install -e ".[dev]"
  /tmp/carbon_py311_venv/bin/aek --version
  /tmp/carbon_py311_venv/bin/ruff check src
  # Scratch git repo containing a real Python 3.11 .venv (no .venv/.gitignore):
  /opt/homebrew/bin/python3.11 -m venv /tmp/carbon_p01_venv_repo/.venv
  /tmp/carbon_p01_venv_repo/.venv/bin/pip install pytest
  /tmp/carbon_py311_venv/bin/aek init -C /tmp/carbon_p01_venv_repo --profile rapid
  /tmp/carbon_py311_venv/bin/aek plan -C /tmp/carbon_p01_venv_repo --task t-venv --intent bugfix --files app.py
  /tmp/carbon_py311_venv/bin/aek verify -C /tmp/carbon_p01_venv_repo --task t-venv --json
  /tmp/carbon_py311_venv/bin/aek status -C /tmp/carbon_p01_venv_repo --task t-venv
  ```
- **Decisive output:**
  ```text
  Python 3.11.15
  py_compile EXIT=0
  aek 0.1.0
  All checks passed!
  .venv/.gitignore exists? NO
  .venv/bin/python3.11 realpath -> /opt/homebrew/Cellar/python@3.11/3.11.15_1/Frameworks/Python.framework/Versions/3.11/bin/python3.11
  verify overall: PASS deterministic: [('pytest', 'PASS', '.venv/bin/python -m pytest -q')]
  evidence: PASS (stale=False)
  ```
- **Bypass check:** Verified `src/aek/core/io.py:183-184` hoists `backslashes = "\\" * trailing` out of the f-string expression, `[tool.ruff] target-version = "py311"` is set in `pyproject.toml:55-56`, and `".venv"` is in `_IGNORED_SEGMENTS` (`src/aek/core/context.py:120-122`). *(Minor non-blocking note: an un-gitignored `venv/` without a leading dot on Python 3.11 is in `gates.py:SKIP_WALK_DIRS` but not `context.py:_IGNORED_SEGMENTS`; `.venv` — the path AEK auto-detects — is fully ignored.)*

### 2. P0-2 — Cached `PASS` must not survive an unwatched data-file change — **FIXED**
- **Commands executed (`/tmp/carbon_p02_detect`, `/tmp/carbon_p02_git_clean`, `/tmp/carbon_p02_optin_clean`):**
  ```bash
  # 1) Auto-detection across pyproject.toml ([tool.ruff]) + tests/ + package.json + go.mod + Cargo.toml
  # 2) Rapid-profile git repo reading tests/expected.txt ("42") -> mutate to "99" -> raw pytest -> aek verify (no --no-cache)
  # 3) Untracked data file tests/override.txt ("77") & committed tests/expected.txt ("99") while calc.py stays dirty
  # 4) Explicit watch_paths: ["**/*.py"] opt-in verification
  ```
- **Decisive output:**
  ```text
  Detected check IDs: ['pytest', 'ruff', 'npm-test', 'npm-lint', 'npm-typecheck', 'go-test', 'cargo-test']
  Any watch_paths present?: False
  watch_paths in generated .aek/project.yaml: False
  1. Initial verify: rc=0 overall=PASS det=[('pytest', 'PASS', False)]
  Raw pytest after expected.txt=99: rc=1 (1 failed in 0.01s)
  2. Unstaged expected.txt=99 verify (NO --no-cache): rc=1 overall=FAIL det=[('pytest', 'FAIL', False)]
  3. Untracked override.txt=77 verify: rc=1 overall=FAIL det=[('pytest', 'FAIL', False)]
  4. Committed expected.txt=99 verify: rc=1 overall=FAIL det=[('pytest', 'FAIL', False)]
  Opt-in unmatched notes.txt edit -> overall=PASS cached=True
  Opt-in matched app.py edit -> rc=1 overall=FAIL cached=False
  ```
- **Docs check:** Verified `docs/architecture.md:169` (§3.2 B) and `docs/INSTALL.md:147` (§7) explicitly document that auto-detected checks omit `watch_paths` to use the `aek:git_head` + `aek:git_diff` fallback and warn that explicit `watch_paths` opt-in invalidates a cached `PASS` only when matched files change.
- **Adversarial bypass attempt (non-Git directory `/tmp/carbon_p02_nongit_clean`):**
  - Initializing AEK in a plain directory with **no `.git`** (`not is_git_repo(root)`): `compute_check_fingerprint` (`src/aek/quality/gates.py:133-138`) falls back to `changed_files` (`[]` outside Git) `| target_files` plus constant `"UNCOMMITTED"` / `NOT_A_GIT_REPO` digests (`_walk_repo_files` at line `126` runs only when `watch_paths` is set). Editing `tests/expected.txt` or `tests/test_calc.py` outside `--files calc.py` in a non-Git directory yielded `raw_pytest_rc=1, aek_verify_rc=0, overall=PASS, cached=True`.
  - Assessment: AEK's invalidation model (`ADR-0002` line 23, `docs/product.md` §3.2) is explicitly Git-backed (`npm-*` checks and `compute_scope_fingerprint` have behaved identically outside Git since Phase 2), so P0-2 is **FIXED** for all Git repositories. Calling `_walk_repo_files(root)` in `compute_check_fingerprint` when `not is_git_repo(root)` (or narrowing `docs/INSTALL.md:10`'s non-Git fallback note) is recorded below as a non-blocking follow-up item.

### 3. P1-1 — CRLF round-trip byte-exact — **FIXED**
- **Commands executed (`/tmp/carbon_p11_crlf` & `/tmp/carbon_p11_surround`):**
  ```bash
  # Seeded CRLF AGENTS.md, CRLF .agents/skills.json, CRLF CLAUDE.md, CRLF .github/copilot-instructions.md
  python3 -m aek init -C /tmp/carbon_p11_crlf --profile rapid --adapter antigravity --adapter claude-code --adapter copilot
  python3 -m aek doctor -C /tmp/carbon_p11_crlf
  python3 -m aek sync -C /tmp/carbon_p11_crlf
  python3 -m aek sync -C /tmp/carbon_p11_crlf --remove
  cmp -s AGENTS.md AGENTS.md.orig && cmp -s .agents/skills.json skills.json.orig \
    && cmp -s CLAUDE.md CLAUDE.md.orig && cmp -s .github/copilot-instructions.md copilot.md.orig
  # Also tested CRLF AGENTS.md with user sections both above and below <!-- aek:begin -->...<!-- aek:end -->
  ```
- **Decisive output:**
  ```text
  [OK] antigravity:AGENTS.md: Managed block valid (1001 bytes <= 1500).
  [OK] antigravity:skills.json: Workspace-local entry '.aek/skills' valid ...
  [OK] claude-code:CLAUDE.md: Managed block valid (1001 bytes <= 1500).
  [OK] copilot:.github/copilot-instructions.md: Managed block valid (1001 bytes <= 1500).
  sync[antigravity]: changed=[] unchanged=['AGENTS.md', '.agents/skills.json', ...]
  All 4 synced files contain strictly CRLF (zero bare LF).
  Surrounding user text CRLF cmp: IDENTICAL
  AGENTS.md cmp: IDENTICAL
  .agents/skills.json cmp: IDENTICAL
  CLAUDE.md cmp: IDENTICAL
  .github/copilot-instructions.md cmp: IDENTICAL
  ```
- **Skip check:** Grepped `tests/` for `skip` / `skipif`; neither `test_p1_1_crlf_managed_files_round_trip_byte_exact` nor `test_p1_1_crlf_preserved_with_surrounding_user_text` has any skip marker, and both executed on macOS, Linux, and Windows in CI.

### 4. P1-2 — Process: gates must look at CI — **FIXED**
- **Verified files:**
  - `docs/ORCHESTRATION.md:51-53`: Contains `## Mandatory CI Gate Criterion`: *"A review gate may only PASS when GitHub Actions `ci` is green on the full OS × Python matrix for the exact reviewed commit; the run URL must be recorded in the verdict file."*
  - `STATE.md:6,27,36`: Removed premature top-level "Project COMPLETE" status; accurately states post-hardening fixes are pending coordinator merge and a CI-green re-check on the full OS × Python matrix.

### 5. P2-1 — Timeout kills the whole process tree — **FIXED**
- **Commands executed (`/tmp/carbon_p21_clean`):**
  Configured two `timeout_seconds: 2` checks:
  1. Exact review probe: `echo start && python3 -c "import time;time.sleep(6);open('marker','w').write('x')"`
  2. Adversarial grandchild probe: `python3` spawning a child `subprocess.Popen([sys.executable, '-c', 'time.sleep(6); open("grandchild_marker","w").write("x")'])` while sleeping `6s`.
- **Decisive output:**
  ```text
  Timeout verify (2 checks x 2s): rc=1 elapsed=4.62s overall=FAIL
    check packet-timeout: status=FAIL reason='Timed out after 2s' output_tail='start'
    check grandchild-timeout: status=FAIL reason='Timed out after 2s' output_tail=None
  marker exists after >8s?: False
  grandchild_marker exists after >8s?: False
  ```
- **Code audit (`src/aek/quality/runner.py:97-208`):** Confirmed `subprocess.Popen` uses `start_new_session=True` on POSIX with `os.killpg(proc.pid, signal.SIGKILL)` in `_terminate_process_tree()`, and `creationflags=subprocess.CREATE_NEW_PROCESS_GROUP` on Windows (`sys.platform == "win32"`) with `taskkill /T /F /PID <pid>` (falling back to `proc.kill()`).

### 6. P2-2 — Windows missing-command maps to `NOT_RUN` — **FIXED**
- **Direct unit verification (`src/aek/quality/runner.py:28-54`):**
  - `_classify_check_result("foo", 1, "", "'foo' is not recognized as an internal or external command,\r\noperable program or batch file.\r\n", is_windows=True)` → `("NOT_RUN", "command not found (exit code 1)")`
  - `_classify_check_result("foo", 9009, "", "", is_windows=True)` → `("NOT_RUN", "command not found (exit code 9009)")`
  - `_classify_check_result("pytest -q", 1, "1 failed\r\n", "", is_windows=True)` → `("FAIL", "Exited with code 1")`
  - `_classify_check_result("foo", 127, "", "", is_windows=False)` → `("NOT_RUN", "command not found (exit code 127)")`
  - `_classify_check_result("foo", 126, "", "", is_windows=False)` → `("NOT_RUN", "command not found (exit code 126)")`
  - `_classify_check_result("foo", 1, "", "'foo' is not recognized...", is_windows=False)` → `("FAIL", "Exited with code 1")`
- Confirmed `tests/test_post_hardening_regressions.py:166-197` tests all six cases, and `test_p2_pytest_detection_uses_portable_commands_and_127_is_not_run` now passes on live `windows-latest` (`3.11` and `3.13`) in CI run `45635410339`.

### 7. P2-3 — CI runs the kit's own static gates — **FIXED**
- **Verified configuration & execution:**
  - `.github/workflows/ci.yml:22-27`: Runs `python -m ruff check src` (step 5) and `python -m mypy src/aek --ignore-missing-imports` (step 6) before `python -m pytest -v` (step 7).
  - `pyproject.toml:31-36,55-64`: Includes `ruff>=0.8` and `mypy>=1.10` in `[project.optional-dependencies].dev`, `[tool.ruff] target-version = "py311"`, and `[tool.mypy] python_version = "3.11"`.
  - Re-executed locally on `ab3a41e` (both Python `3.14.7` and `/tmp/carbon_py311_venv`):
    ```text
    $ ruff check src
    All checks passed!
    $ mypy src/aek --ignore-missing-imports
    Success: no issues found in 31 source files
    ```
  - Verified against pre-fix `178dd11` in `/tmp/carbon_reg_proof` (`Found 22 errors in 4 files` under `mypy`, `Found 28 errors` under `ruff --target-version py311`) and confirmed `git diff 178dd11..ab3a41e -- src/ | grep -E "^\+.*(type: ignore|noqa)"` returned `(none)` — all 22 mypy errors (`gates.py` `dec_upd` rename, `eval/runners.py` `usage` typing, `eval/report.py` `Sequence[float | None]`, `eval/harness.py` `runner_meta` typing) were genuinely fixed rather than suppressed.

---

## Item 8 — Regression Tests Proven to Fail Without the Fix

In an isolated scratch clone `/tmp/carbon_reg_proof` (worktree untouched), each `src/` fix was reverted individually against `tests/test_post_hardening_regressions.py`:

| Reverted `src/` Target | Test Executed | Result on Pre-Fix `src/` | Result on Restored `ab3a41e` |
|---|---|---|---|
| `git checkout 178dd11 -- src/aek/core/config.py` | `-k p0_2` (2 tests) | **2 FAILED** (`AssertionError: assert 'watch_paths' not in ...`) | **2 PASSED** |
| `git checkout 178dd11 -- src/aek/core/io.py src/aek/adapters/base.py src/aek/adapters/antigravity.py` | `-k p1_1` (2 tests, Python 3.14) | **2 FAILED** (`AssertionError: assert b'<!-- aek:begin -->\r\n' in ...` & bare `\n` present) | **2 PASSED** |
| `git checkout 178dd11 -- src/aek/core/io.py` | `python3.11 -c "import aek.core.io"` | **FAILED** (`SyntaxError: f-string expression part cannot include a backslash` at `io.py:167`) | **PASSED** |
| `git checkout 178dd11 -- src/aek/core/context.py` | `test_r2_p1_3_spot_check_4_...` (Python 3.11) | **FAILED** (`Error: Path escapes repository root: '.venv/bin/python'`) | **PASSED** |
| `git checkout 71ae523~1 -- src/aek/quality/runner.py` | `test_p2_1_timeout_kills_whole_process_tree` | **FAILED** (`AssertionError` at line 163: `marker.txt` leaked on disk after 7s) | **PASSED** |
| Pre-fix `_classify_check_result` Windows `rc==1` condition removed in `runner.py` | `test_p2_2_windows_command_not_found_maps_to_not_run` | **FAILED** (`AssertionError: assert ('FAIL', 'Exited with code 1') == ('NOT_RUN', ...)`) | **PASSED** |

---

## Item 9 — Full Test Suite on Both Pythons (Login Shell + `fnm` Node)

Executed in `zsh -l -c 'eval "$(fnm env)"; fnm use default; ...'` (`node=v24.12.0`, `npm=11.7.0`):

- **Python `3.14.7` (`PYTHONPATH=src python3 -m pytest -q`):**
  `89 passed, 1 warning in 96.26s (0:01:36)` *(pre-existing `pytest_asyncio` deprecation warning)*
- **Python `3.11.15` (`/tmp/carbon_py311_venv/bin/pytest -q`):**
  `89 passed in 81.06s (0:01:21)`

---

## Item 10 — Independent GitHub Actions `ci` Verification (`ab3a41e`)

Queried via `gh run view 45635410339 --repo Thanh-D-Nguyen/ai-engineering-kit --json databaseId,name,headBranch,headSha,status,conclusion,url,jobs`:

- **Run URL:** <https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/45635410339>
- **Branch / Commit:** `main` @ `ab3a41e4d2d9bbbe27eb33d747728a1fb29214b8` (verified equal to `git rev-parse ab3a41e`)
- **Overall Conclusion:** `completed` / **`success`** (`6/6` jobs)

| Job ID | Matrix Target | Status / Conclusion | Static & Test Steps |
|---|---|---|---|
| `139279410404` | `pytest (ubuntu-latest, 3.11)` | `completed` / **`success`** | `ruff=success`, `mypy=success`, `pytest=success` |
| `139279410906` | `pytest (ubuntu-latest, 3.13)` | `completed` / **`success`** | `ruff=success`, `mypy=success`, `pytest=success` |
| `139279411067` | `pytest (macos-latest, 3.11)` | `completed` / **`success`** | `ruff=success`, `mypy=success`, `pytest=success` |
| `139279410951` | `pytest (macos-latest, 3.13)` | `completed` / **`success`** | `ruff=success`, `mypy=success`, `pytest=success` |
| `139279411009` | `pytest (windows-latest, 3.11)` | `completed` / **`success`** | `ruff=success`, `mypy=success`, `pytest=success` |
| `139279410852` | `pytest (windows-latest, 3.13)` | `completed` / **`success`** | `ruff=success`, `mypy=success`, `pytest=success` |

---

## Open / Out-of-Scope Notes (Non-Blocking)

- **Deferred P3 items (`P3-1`…`P3-6` in `POST-HARDENING-CLAUDE-REVIEW.md`):** Unchanged as scoped for this round (`doctor` warning on uncommitted AEK setup files, `doctor` warning on unconfigured profile check kinds, semantic self-attestation disclosure in `verify --help`/README, README `--record-semantic` quickstart line, `init --force` "Overwrote" label on fresh repo, root-level historical report cleanup).
- **Pre-existing adapter status:** `codex`, `copilot`, and `generic` remain `UNVERIFIED`.
- **Residual post-round hardening observations from adversarial probing:**
  1. *Non-Git directory check caching (`src/aek/quality/gates.py:133-138`, `docs/INSTALL.md:10`):* When `not is_git_repo(root)` and `watch_paths` is omitted, `compute_check_fingerprint` hashes only `target_files` rather than falling back to `_walk_repo_files(root)`.
  2. *Un-gitignored `venv/` (without dot) on Python 3.11 (`src/aek/core/context.py:120`):* Adding `"venv"` alongside `".venv"` in `_IGNORED_SEGMENTS` would match `gates.py:SKIP_WALK_DIRS`.

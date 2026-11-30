# Post-MVP Hardening Report (`antigravity/aek-hardening`)

- **Branch:** `antigravity/aek-hardening` (based on `main` @ `cdfa984`)
- **Source of Truth:** `docs/reviews/R2-RECHECK.md` ("Noted Open / Out-of-Scope Items (Non-Blocking)" → "Post-MVP hardening notes", plus the P0-1 adversarial bypass note)
- **Commits:**
  - `d66d0ac` — `fix(scope): union base_commit..HEAD into git changed-file discovery`
  - `a29cbc2` — `fix(routing): classify nested requirements files as code`

---

## Item 1 — Mid-task commits must be inside verify's scope

- **Root Cause:** `get_git_changed_files()` in `src/aek/core/context.py` only inspected working-tree changes relative to `HEAD` (`git diff --name-only HEAD`, `git diff --name-only --cached`, and `git ls-files --others --exclude-standard`). When a file was edited and committed mid-task before `aek verify` (or `aek status`), the working tree appeared clean, so `get_git_changed_files()` returned `[]` and missed scope expansion, `sensitive_path` gates, and check/evidence fingerprints.
- **What Changed:**
  - `src/aek/core/context.py`:
    - Updated `get_git_changed_files(repo_root: Path, base_commit: str | None = None) -> list[str]` to union working-tree changes with `git diff --name-only <base_commit>..HEAD --` when `HEAD` exists and `base_commit` is a valid commit SHA distinct from `HEAD` and `"UNCOMMITTED"`, while preserving `.aek/` and internal path filtering (`_is_internal_path`) and unchanged behavior when `base_commit` is absent, equals `HEAD`, is `"UNCOMMITTED"`, or outside a git repo.
    - Added optional `base_commit: str | None = None` to `ContextHints` and passed it through `GitFilesystemContextProvider.discover()`.
  - `src/aek/core/state.py`:
    - Passed `base_commit=state.get("base_commit")` to `get_git_changed_files()` in `compute_phase_fingerprint()` and `detect_and_apply_escalations()`, and passed `base_commit=existing["base_commit"] if existing else None` to `ContextHints` in `create_or_update_task_state()`.
  - `src/aek/quality/gates.py`:
    - Passed `base_commit=state.get("base_commit")` to `get_git_changed_files()` in `evaluate_evidence_staleness()` and `run_verify()`.
  - `docs/architecture.md`:
    - Updated §3.2 ("Mid-Task Escalation" and "Hash-Based Incremental Invalidation") to document the union of working-tree changes with `git diff --name-only <base_commit>..HEAD` (excluding `.aek/` internal paths).
- **Regression Tests Added (`tests/test_hardening_regressions.py`):**
  - `test_item1_mid_task_commit_of_sensitive_path_blocks_verify_and_records_escalation` — reproduces the R2 reviewer bypass (`src/auth/sec.py` edited and committed mid-task, verifying `aek verify` exits `2` with `overall_status == "PARTIAL"`, `route_path == "DEEP"`, `sensitive_path` `NOT_RUN`, `risk == "high"`, `sensitive_path_touched` escalation recorded, `"src/auth/sec.py"` in check `inputs_fingerprint`, `.aek/` excluded, and unchanged behavior for `None` / `HEAD` / `"UNCOMMITTED"` / non-git directories).
  - `test_item1_mid_task_commit_of_ordinary_code_file_is_discovered_by_scope_and_checks` — edits and commits `src/extra/mod.py` mid-task on a `FAST` `README.md` task (`min_path_for_code: STANDARD`), verifying escalation `FAST -> STANDARD`, scoped deterministic check execution (`extra-test` `PASS` with `src/extra/mod.py` in `inputs_fingerprint`), and semantic gate `inputs_fingerprint` inclusion.

---

## Item 2 — Nested requirements files classify as code

- **Root Cause:** `is_non_code_path()` in `src/aek/core/glob.py` matched `requirements*.txt` and `constraints*.txt` by basename only, so nested files such as `requirements/base.txt` fell through to `NON_CODE_EXTENSIONS` (`.txt`) and classified as non-code/docs.
- **What Changed:**
  - `src/aek/core/glob.py`:
    - Added `_CODE_DIR_NAMES = frozenset({"requirements", "constraints"})` and updated `is_non_code_path()` to return `False` (code) whenever any parent directory segment (case-insensitively) is in `_CODE_DIR_NAMES`, in addition to matching `requirements*.txt` / `constraints*.txt` basenames at any depth. Plain `.txt` docs such as `docs/notes.txt` remain non-code (`True`).
- **Regression Tests Added (`tests/test_hardening_regressions.py`):**
  - `test_item2_nested_requirements_files_classify_as_code_and_plain_docs_txt_stays_non_code` — verifies `is_non_code_path(...) is False` and `regulated` routing to `STANDARD` for `requirements/base.txt`, `requirements/dev.txt`, `requirements/prod.txt`, `services/api/requirements/base.txt`, `services/api/requirements-dev.txt`, `pkg/sub/requirements.txt`, and `Requirements/Prod.txt`, plus control cases `docs/notes.txt` and `README.md` remaining non-code (`True`) and routing `FAST`.

---

## Full Test Suite Verification

- **Command (login shell, framework Python 3.14.7, pytest 8.4.2):**
  ```text
  zsh -l -c 'PYTHONPATH=src python3 -m pytest -q'
  ```
- **Result:** `83 passed, 1 warning in 99.23s (0:01:39)` (`80` pre-existing tests + `3` new regression tests in `tests/test_hardening_regressions.py`; 1 pre-existing `pytest_asyncio` Python 3.14 `DeprecationWarning`).

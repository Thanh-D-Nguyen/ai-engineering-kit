# Post-MVP Hardening Re-Check — Independent Adversarial Review (Carbon)

- **Overall Gate Verdict:** **PASS** (`2/2` hardening items **FIXED**; diff audit clean; `3/3` new regression tests fail on pre-fix code and pass on `HEAD`; `83/83` full pytest suite passing)
- **Branch / Commit Reviewed:** `carbon/aek-hardening-recheck` @ `07ac382` (`git diff cdfa984..HEAD`: commits `d66d0ac`, `a29cbc2`, `3ddac5f`, merged @ `07ac382`)
- **Environment:** Login `zsh` (`~/.zshrc` sourced, `npm 11.7.0` via `fnm`), `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3` (Python 3.14.7, pytest 8.4.2), `PYTHONPATH=src`, fresh isolated scratch fixtures in `/tmp/aek-hardening-recheck-carbon*` (`GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`)
- **Source & Fix Report:** [`docs/reviews/R2-RECHECK.md`](R2-RECHECK.md), [`HARDENING-REPORT.md`](../../HARDENING-REPORT.md)

---

## Item 1 — Mid-task commits must be inside `verify`'s scope — **FIXED**

### 1A. Primary Rebuild (`/tmp/aek-hardening-recheck-carbon/p1-sens`, clean working tree)
```bash
aek init --profile standard   # sensitive_paths: ["src/auth/**"], checks: [unit, lint]
aek plan --task h1 --files src/app.py --json
printf "SEC = 2\n" > src/auth/sec.py && git add src/auth/sec.py && git commit -m "mid-task auth commit"
aek verify --task h1 --record-semantic architecture-and-requirements=PASS --notes reviewed --json
```
- **Decisive output:**
  ```text
  PLAN: FAST base_commit= 62796afe47ab56a73a89fa539768bd86e59b3e96
  git_status_porcelain=[]
  VERIFY_RC=2
  EVIDENCE: {'overall_status': 'PARTIAL', 'route_path': 'DEEP', 'working_tree_dirty': False,
             'human_decisions': [('sensitive_path', 'NOT_RUN', True)],
             'sec_in_det_fp': True, 'sec_in_sem_fp': True}
  STATE:    {'route': 'DEEP', 'risk': 'high', 'sensitive_paths_matched': ['src/auth/sec.py'],
             'escalations': [('FAST', 'DEEP', 'sensitive_path_touched')]}
  ```

### 1B. Variant (a) — Ordinary code file committed mid-task on `FAST` `README.md` task (`/tmp/aek-hardening-recheck-carbon/p1-code`)
```bash
# profile=regulated (min_path_for_code=STANDARD), extra-test applies_to: ["src/extra/**"]
aek plan --task h1a --files README.md --json
printf "VAL = 2\n" > src/extra/mod.py && git add src/extra/mod.py && git commit -m "mid-task code commit"
aek verify --task h1a --json
```
- **Decisive output:**
  ```text
  PLAN_H1A: FAST
  VERIFY_H1A_RC=2
  EVIDENCE_H1A: {'overall_status': 'PARTIAL', 'route_path': 'STANDARD', 'working_tree_dirty': False,
                 'extra_test_status': 'PASS', 'mod_in_extra_fp': True,
                 'semantic': [('architecture-and-requirements', 'NOT_RUN')]}
  STATE_H1A:    {'route': 'STANDARD', 'escalations': [('FAST', 'STANDARD', 'scope_expansion')]}
  ```

### 1C. Variant (b) — Edge cases & `.aek/` exclusion
Force-committed `.aek/project.yaml`, `.aek/tasks/h1/state.json`, and `src/__pycache__/mod.cpython-314.pyc` mid-task, then probed `get_git_changed_files()` directly:
```text
changed(base_sha):     ['src/auth/sec.py']                 # .aek/ and __pycache__/.pyc excluded
changed(None):         []
changed(HEAD):         []
changed(short_HEAD):   []
changed(UNCOMMITTED):  []
changed(flag_inject):  []                                  # base_commit="--output=/tmp/pwn" rejected by _COMMIT_SHA_RE
changed(rev_expr):     []                                  # base_commit="HEAD~2" rejected by _COMMIT_SHA_RE
changed(missing_sha):  []                                  # non-existent SHA degrades cleanly without crash
dirty+changed(None):   ['src/app.py']                      # working-tree only when base_commit=None
dirty+changed(base):   ['src/app.py', 'src/auth/sec.py']   # exact union when base_commit provided
unborn_head:           UNCOMMITTED ['new.py']              # unborn HEAD repo preserves porcelain behavior, excludes .aek/
nongit:                []                                  # non-git directory unchanged
```

### 1D. Independent Adversarial Bypass Attempts
| Vector (`/tmp/aek-hardening-recheck-carbon/b*`) | Outcome | Decisive Output |
|---|---|---|
| **1. `git commit --amend --no-edit` mid-task (`b1-amend`)** | **BLOCKED** | Original `base_commit` remains addressable in `.git/objects`; `aek verify` exited `rc=2`, `PARTIAL`, `route=DEEP`, `[('sensitive_path', 'NOT_RUN')]`. |
| **2. `git rm src/auth/sec.py && git commit` mid-task (`b2-rm`)** | **BLOCKED** | Committed deletion still appears in `base_commit..HEAD`, hashes cleanly via `_MISSING_FILE_DIGEST`, and exited `rc=2`, `PARTIAL`, `route=DEEP`, `[('sensitive_path', 'NOT_RUN')]`. |
| **3. Re-running `aek plan --task <id>` after mid-task commit (`b2-mv`)** | **BLOCKED** | `create_or_update_task_state()` preserved `existing["base_commit"]` (`base_preserved=True`) rather than overwriting with the new `HEAD`. |
| **4. Post-approval committed rewrite after PTY `aek approve` (`b3-pty`)** | **BLOCKED** | Interactive PTY `approve --gate breaking_change --status PASS` exited `0`; committing `src/app.py` afterward flipped `aek status` to `evidence_stale=True` (`PARTIAL`) and `aek verify` exited `rc=2` (`PARTIAL`, `breaking_change: NOT_RUN`). |
| **5. Item 1 × Item 2 cross-probe (`b4-cross`)** | **BLOCKED** | Planned `FAST` `README.md` task on `regulated`, then created and committed `requirements/base.txt` mid-task; `aek verify` exited `rc=2`, escalated `FAST -> STANDARD`, `overall=PARTIAL`, `"requirements/base.txt"` in check `inputs_fingerprint`. |
| **6. `git mv src/auth/sec.py src/pub/moved.py` (`b2-mv` vs `b2-staged`)** | **Pre-existing `git diff` note** | Moving a file *out* of `sensitive_paths` with `>=50%` similarity triggers Git's default `diff.renames`, so `git diff --name-only` outputs only destination `src/pub/moved.py` (`rc=0`, `PASS`). Verified identical result on **uncommitted** `git mv` (`STAGED_MV_NO_COMMIT`: `rc=0`, `PASS`), confirming `<base_commit>..HEAD` has exact parity with Phase 2 `HEAD`/`--cached` queries (noted below under non-blocking observations). |

---

## Item 2 — Nested requirements files classify as code — **FIXED**

Rebuilt on `regulated` (`/tmp/aek-hardening-recheck-carbon/item2-regulated`), checking both `is_non_code_path()` and live `aek plan --files <path> --json`:
```text
OK | r1 | input=requirements/base.txt                | is_non_code=False | route=STANDARD
OK | r2 | input=requirements/dev.txt                 | is_non_code=False | route=STANDARD
OK | r3 | input=services/api/requirements/base.txt   | is_non_code=False | route=STANDARD
OK | r4 | input=Requirements/Prod.txt                | is_non_code=False | route=STANDARD
OK | r5 | input=constraints/pinned.txt               | is_non_code=False | route=STANDARD
OK | r6 | input=services/worker/CONSTRAINTS/base.txt | is_non_code=False | route=STANDARD
OK | r7 | input=pkg/sub/requirements.txt             | is_non_code=False | route=STANDARD
OK | r8 | input=services/api/requirements-dev.txt    | is_non_code=False | route=STANDARD
OK | c1 | input=docs/notes.txt                       | is_non_code=True  | route=FAST
OK | c2 | input=README.md                            | is_non_code=True  | route=FAST
OK | c3 | input=docs/business-requirements.txt       | is_non_code=True  | route=FAST
OK | c4 | input=docs/constraints-notes.md            | is_non_code=True  | route=FAST
```

---

## Item 3 — Diff Review (`git diff cdfa984..HEAD`) — **CLEAN**

- **Call-site completeness (`get_git_changed_files` across `src/`):** Audited all 5 call sites in the codebase — `GitFilesystemContextProvider.discover` (`src/aek/core/context.py:289`, receiving `existing["base_commit"] if existing else None` from `create_or_update_task_state` at `src/aek/core/state.py:497`), `compute_phase_fingerprint` (`src/aek/core/state.py:203`), `detect_and_apply_escalations` (`src/aek/core/state.py:274`), `evaluate_evidence_staleness` (`src/aek/quality/gates.py:183`), and `run_verify` (`src/aek/quality/gates.py:359`). Zero missed callers.
- **Safety & scoping (`src/aek/core/context.py`):** `_COMMIT_SHA_RE` (`^[0-9a-f]{7,40}$`) plus trailing `"--"` prevents option or revision-range injection; `base_commit` `None`, `== head`, `"UNCOMMITTED"`, or non-git directories preserve exact prior behavior; `_is_internal_path()` strips `.aek`, `.git`, `__pycache__`, `.*_cache`, and `*.pyc` across all unioned queries.
- **Directory-scoped classification (`src/aek/core/glob.py`):** `_CODE_DIR_NAMES = frozenset({"requirements", "constraints"})` inspects lowercased parent directory segments (`parts[:-1]`) at any depth without reclassifying ordinary `.txt` docs (`docs/notes.txt`, `docs/business-requirements.txt`). *(Minor conservative note: a non-`.txt` doc inside a directory literally named `requirements/` or `constraints/`, e.g. `docs/requirements/spec.md`, also matches `dir_parts` and classifies as code — fail-safe direction only.)*
- **Architecture docs (`docs/architecture.md` §3.2):** Accurately updated in both "Mid-Task Escalation" and "Hash-Based Incremental Invalidation".

---

## Item 4 — Regression Tests Guard Check (`/tmp/aek-hardening-recheck-carbon-regcopy`) — **VERIFIED**

Tested in an isolated clone under `/tmp` (worktree untouched):
1. **Revert `src/aek/core/context.py` & `src/aek/core/glob.py` to `cdfa984`:** `3 failed` (`rc=1` — `TypeError` on `ContextHints(base_commit=...)` for both Item 1 tests; `AssertionError: Expected requirements/base.txt to classify as code` for Item 2).
2. **Revert entire `src/` to `cdfa984` (`git checkout cdfa984 -- src/`, pure behavioral pre-fix check):** **All 3 tests failed on behavioral assertions (`rc=1`):**
   - `test_item1_mid_task_commit_of_sensitive_path_blocks_verify_and_records_escalation`: `AssertionError` at line 90 (`rc == 0 != 2`, `route: FAST | overall_status: PASS`).
   - `test_item1_mid_task_commit_of_ordinary_code_file_is_discovered_by_scope_and_checks`: `AssertionError: assert 0 == 2` at line 163 (`route: FAST | overall_status: PASS`, `extra-test: NOT_APPLICABLE`).
   - `test_item2_nested_requirements_files_classify_as_code_and_plain_docs_txt_stays_non_code`: `AssertionError: Expected requirements/base.txt to classify as code` (`assert True is False`) at line 221.
3. **Restore `HEAD` (`git checkout HEAD -- src/`):** **`3 passed, 1 warning in 4.90s`**.

---

## Item 5 — Full Test Suite (Login Shell + `~/.zshrc` Sourced) — **PASS (`83/83`)**

```text
$ zsh -l -c 'source ~/.zshrc >/dev/null 2>&1 || true; PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -v'
npm=/Users/thanhnguyen/.local/state/fnm_multishells/75138_1795567755391/bin/npm (11.7.0)
platform darwin -- Python 3.14.7, pytest-8.4.2, pluggy-1.6.0
collected 83 items
...
================== 83 passed, 1 warning in 122.79s (0:02:02) ===================
```
*(`80` pre-existing tests + `3` new regression tests in `tests/test_hardening_regressions.py`; 1 pre-existing `pytest_asyncio` Python 3.14 `DeprecationWarning`.)*

---

## Noted Open / Out-of-Scope Items (Non-Blocking)

- **Previously noted open items (`docs/reviews/R2-RECHECK.md`, `STATE.md`):** Deferred directory-adapter consolidation and `workflows.py` metadata trim, Phase 5 comparative eval product judgement, and `codex` / `copilot` / `generic` `UNVERIFIED` adapter status remain open outside this round's scope.
- **Pre-existing `git diff --name-only` rename-source collapse:** Across `HEAD`, `--cached`, and `<base_commit>..HEAD`, `git diff --name-only` runs without `--no-renames`; moving a file *out* of `sensitive_paths` via `git mv` with `>=50%` content similarity emits only the destination path unless `--no-renames` is added in a future pass.

---

## Final Hardening Re-Check Verdict: **PASS**

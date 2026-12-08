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

## Production hardening — December 2026

Audit baseline `186eb6d`. The previous section documents the earlier post-MVP hardening round.

| ID | Finding | Severity | Reproduction | Root cause | Affected files | Fix | Acceptance criteria |
| --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | Permission bypass by default, host execution and evidence path escape | P0 | Baseline parser chose bypass. A synthetic evidence symlink returned bytes outside the trial. | Agent and grader subprocesses shared host authority. Evidence followed links. | Eval runner, harness, grading, CLI and schemas | Require a pinned offline Docker image for isolated REAL runs. Require separate authorization for host execution and bypass. | Refuse unsafe defaults and unavailable isolation. Contain agent and grader processes. Verify timeout cleanup and external reads. |
| W02 | Cache may reuse a PASS across environment changes | P1 | Gate fingerprint omits the process environment. | Cache assumes checkout inputs describe shell execution. | Engineering and Base quality gates | Pending | Compare cached and fresh outcomes and invalidate legacy evidence. |
| W03 | Improve verifier comes from workspace configuration | P1 | Inspect policy loading and apply-time verifier invocation. | Workspace policy selects the authority that approves workspace changes. | Improve policy, approval and apply | Pending | Bind policy and approvals to operator-controlled authority. |
| W04 | Adapter capability evidence varies | P1 | Compare adapters and historical verification records. | Contracts and native execution are verified separately. | Adapters, CLI and tests | Pending | Offline compatibility matrix and eligible CLI smoke runs. |
| W05 | Historical paired results do not establish effectiveness | P1 | Inspect paired summaries and independent grading. | Outcome and infrastructure classifications lack complete coverage. | Eval harness, grader and reports | Pending | Budgeted smoke and reproducible larger pilot. |
| W06 | Subprocess orchestration has duplicate security-sensitive paths | P2 | Compare Git and shell wrappers in eval. | Separate callers implement process handling independently. | Eval harness, grading and runners | Pending | Consolidate only where reproductions justify the change. |
| W07 | Organization rollout controls lack fresh verification | P2 | Inspect install, pinning and CI guidance. | Existing mechanisms require an explicit adoption workflow. | Docs, examples and CLI | Pending | Verify reproducible install, verification, upgrade and rollback. |

### W01 execution boundary

- Baseline probes confirmed `dangerously-skip-permissions` and a successful external evidence read through a synthetic symlink. The matching regression assertions require `plan` and no evidence read.
- Docker was available after starting the installed local engine. The execution-boundary suite passed 4 tests on framework Python 3.14, including the live Docker test for environment stripping, symlink escape, read-only Git metadata, write containment and timeout removal. Docker used the locally available Python 3.12 slim image.
- Both the agent and the deterministic grader use fresh offline containers. The host-side compatibility route requires explicit operator authorization and rejects held-out use. The Docker engine, pinned image and operator command templates are trusted.
- Authenticated model-backed execution inside a sandbox and Windows Docker operation are NOT_RUN. The offline boundary cannot run API-backed agents. A Docker container shares its Linux kernel with other containers on that engine.

### W02 verification cache

- The baseline environment regression returned CLI code `0` for both the initial check and the stale cached PASS. Fresh verification returned `1`. The regression test failed on the baseline at the expected assertion.
- Ordinary shell checks now run fresh. Checks with declared watched paths and toolchain inputs can reuse a matching PASS only under the versioned fingerprint. The packet covers command, resolved working directory, project config, environment, Python and shell identity, declared tools, watched files, and standard dependency manifests and lockfiles. The environment snapshot stores a hash. Declared environment values are scrubbed from output. `--strict` runs every applicable check.
- The new tests and related migration, scope and invalidation suites passed 26 tests on framework Python 3.14. Ruff and mypy passed. The explicit trusted runner fixture and the unavailable-agent CLI check also passed on targeted W01 reruns.
- Cache opt-in is a dependency declaration by the project maintainer. Checks that consume undeclared mutable inputs must run fresh. Older evidence is readable and reports stale until regenerated. FIXED.

### W03 improvement approval

- The baseline accepted a workspace verifier that echoed the JSON request and returned `accepted: true`. The existing verifier protocol test exercised this behavior. The hardened default rejects that same verifier even when the workspace can manufacture matching decision records.
- Operator approval uses detached OpenSSH signatures. The signed request binds the repository, proposal bytes, diff, evaluated policy, evaluation evidence, identity and decision. Apply re-verifies the request. Separate rollback authorization binds the applied commit and post-apply evidence. An exclusive external ledger consumes each apply or rollback authorization before mutation.
- 18 targeted approval, recovery and rollback tests passed on framework Python 3.14, including an actual Ed25519 sign/verify with synthetic keys and a workspace-reset replay attempt. Ruff and mypy passed. Real owner key custody, external account separation and a production signed rollout are NOT_RUN.
- Production requires a trusted evaluator and operator checkout and a private authority directory. Base pack code remains operator-trusted. Local verifiers remain available under explicit local authorization. G04 remains pending independent verification.

### W04 adapter compatibility

All five adapters passed the shared offline install, sync idempotency, doctor,
workflow and strict gate checks. A project can now require adapter capabilities.
An unsupported requirement fails doctor and blocks sync before projection begins.

| Adapter | Implemented | Offline verification | Current live CLI |
| --- | --- | --- | --- |
| Antigravity | Rules, skills, shared workflow and quality commands | PASS | agy 1.5.25 returned three workspace skill names in plan mode. An earlier combined probe returned no expected markers. |
| Claude Code | Rules, skills, shared workflow and quality commands | PASS | LIVE_NOT_VERIFIED. Installed 2.1.337, authentication probe exited 1. |
| Codex | Rules, skills, shared workflow and quality commands | PASS | Codex CLI 0.172.0 returned both managed workflow commands and the bugfix skill name in an authenticated read-only session. |
| GitHub Copilot | Rules, skills, shared workflow and quality commands | PASS | LIVE_NOT_VERIFIED. CLI absent. |
| Generic | Rules and shared workflow and quality commands | PASS | LIVE_NOT_VERIFIED. No standalone agent runtime. Skills unsupported. |

Native hooks are unsupported for every adapter. Live probes checked discovery in synthetic workspaces.
Actual workflow and quality-gate invocation were independently exercised by the 15-test offline suite.
Ruff and mypy passed. G05 remains pending independent verification.

### W05 evaluation integrity and smoke

- The new regression failed on the previous implementation because a runner launch error
  aborted the experiment and discarded its results. The harness now retains infrastructure
  failures, rejects changes to protected grader inputs, isolates Docker graders on a read-only
  checkout, rotates arm order, and records the grading policy, boundary and machine-readable
  summary. The improve comparison includes the grading and execution environment.
- Seven focused eval regression checks passed. The five-task offline Docker smoke passed in
  13.86 seconds of pytest wall time. Both arms completed 5/5 with complete evidence and no
  hidden acceptance failures. Model calls and model spend were zero. The agent and grader
  timeout budget was 15 seconds per invocation. Token and cost telemetry were unavailable.
  Image `sha256:d002a04109d986b505ece27925fdca3414415006f1a4fd64258888997756be2a`.
- The smoke used small deterministic greenfield, brownfield, defect, refactoring and
  security-sensitive fixtures. Productivity, token efficiency, live model performance and
  operator-side black-box grader strength are NOT_RUN. See [pilot protocol](docs/eval-pilot.md).

### W06 maintainability

Harness setup and grading previously duplicated Git environment and subprocess handling.
The shared eval Git boundary now disables global/system configuration, hooks and fsmonitor,
sets UTF-8 decoding and enforces a timeout. This closes the difference between the two
paths while preserving their callers' results. The architecture notes describe the current
trial boundary. Four focused fixture-isolation, grading and diff checks passed. Ruff and
mypy passed. FIXED.

### Boundary follow-up

Final review found that host-side AEK setup could load fixture-provided pack
configuration before container launch. Isolated eval now refuses fixture Git
symlinks, submodules and pre-existing `.aek/` entries before setup. Six focused
tests passed, including confinement and the paired Docker smoke.
The operator verifier now resolves the system OpenSSH executable by absolute path.
The two operator approval checks passed with a signed apply, a separately signed
rollback and a replay refusal.

### W07 team adoption

- The team example derives a SHA-256 pip lock from a platform-specific wheelhouse and
  runs the shared doctor, plan and strict verification commands in CI. The repository
  matrix now includes the offline Docker checks in its Ubuntu Python 3.11 job.
- Verified on framework Python 3.14 with fresh virtual environments. Built two nine-wheel
  release sets from clean archives at `186eb6d` and `31d8e15`. Offline hash-checked
  installation, dependency check, synchronization, doctor and verification passed for
  baseline install, candidate upgrade and baseline rollback. User rules survived all
  three. The candidate passed through the committed-proof CI example. Python 3.11
  compiled the production, test and example sources. CI itself needs a remote run.

### Cache metadata follow-up

Removing a watched file's executable bit reproduced a second cached PASS even
though fresh verification would fail. The fingerprint now covers watched file
modes and in-checkout link targets. Unmatched watch sets cannot opt in to reuse.
Gate receipts scrub values from declared environment variables and common
credential variable names. The focused cache, migration and invalidation suite
passed 27 tests after the correction.

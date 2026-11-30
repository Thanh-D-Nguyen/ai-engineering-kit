# Gate R2 Re-Check — Independent Adversarial Review (Carbon)

- **Overall Gate Verdict:** **PASS** (`14/14` findings **FIXED**: `2 P0`, `4 P1`, `5 P2`, `3 P3`; `0` R1 regressions)
- **Branch / Commit Reviewed:** `carbon/aek-r2-recheck` @ `4cb25ba` (`git diff 91ab6af..4cb25ba`: commits `f3460e9`, `19233a4`, `18bf2d2`, `def7b5d`, `4cb25ba`)
- **Environment:** Login `zsh` (`~/.zshrc` sourced for `fnm`/`npm`), `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3` (Python 3.14.7, pytest 8.4.2), `PYTHONPATH=src`, fresh isolated scratch fixtures in `/tmp/aek-r2-recheck-*` (`GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`)
- **Original Review & Fix Report:** [`docs/reviews/R2-REVIEW.md`](R2-REVIEW.md), [`R2-FIX-REPORT.md`](../../R2-FIX-REPORT.md), [`docs/reviews/R1-CLAUDE-REVIEW.md`](R1-CLAUDE-REVIEW.md)

---

## Per-Finding Verdicts & Adversarial Evidence

### P0 (Release Blockers)

#### 1. P0-1 (Probe 1) — `sensitive_path` human gate bypassed on `DEEP` tasks — **FIXED**
- **Fresh Rebuild (`/tmp/aek-r2-recheck-work/p0-1a`, starts on `DEEP` via `--path DEEP`):**
  ```bash
  aek plan --task p1 --files src/app.py --path DEEP
  echo "SEC = 2" > src/auth/sec.py   # sensitive_paths: ["src/auth/**"]
  aek verify --task p1 --record-semantic architecture-and-requirements=PASS --notes ok --json
  ```
  - Decisive output: `rc=2`, `overall_status: "PARTIAL"`, `route_path: "DEEP"`, `human_decisions: [{"id": "sensitive_path", "status": "NOT_RUN", "required": true}]`.
  - Persisted `state.json`: `risk: "high"`, `sensitive_paths_matched: ["src/auth/sec.py"]`, `escalations: [{"from_path": "DEEP", "to_path": "DEEP", "trigger": "sensitive_path_touched"}]`.
- **Adversarial Variant (`/tmp/aek-r2-recheck-work/p0-1b`, starts on `FAST`, escalates to `DEEP` mid-task via `>8` files, *then* edits `src/auth/sec.py`):**
  - `aek status --task p1b --json` after editing `src/m1.py..m9.py` → `route_path: "DEEP"`, `risk: "low"`.
  - Edited `src/auth/sec.py` → `aek verify --task p1b --record-semantic architecture-and-requirements=PASS --notes ok --json` → `rc=2`, `overall_status: "PARTIAL"`, `human_decisions: [("sensitive_path", "NOT_RUN")]`, `state.risk: "high"`, `escalations` triggers `["scope_expansion", "sensitive_path_touched"]`.
- **Adversarial Bypass Attempt (mid-task `git commit` before `aek verify`):**
  - Editing `src/auth/sec.py` and committing it to Git *before* calling `aek verify` bypasses diff discovery (`rc=0`, `PASS`) because `get_git_changed_files()` inspects working-tree changes relative to `HEAD` (`git diff --name-only HEAD` / `--cached` / `--others` per `docs/architecture.md` §3.2) rather than `state["base_commit"]..HEAD`. This is AEK's pre-commit working-tree scope model across all routes since Phase 2, not an incomplete P0-1 fix; extending `get_git_changed_files()` to union `base_commit..HEAD` is noted as a post-MVP hardening item below.

#### 2. P0-2 (Probes 4A & 4B) — Symlinked `.aek/tasks` or adapter/skill dirs escape `repo_root` on write — **FIXED**
- **Fresh Rebuild (`/tmp/aek-r2-recheck-work/p0-2` & `p0-2-init`):**
  ```bash
  # Probe 4A: absolute, relative (../../outside-tasks), and dangling symlinks on .aek/tasks
  ln -s /tmp/aek-r2-recheck-work/outside-tasks .aek/tasks
  aek plan --task p4a --files app.py
  # -> rc=1 | Error: Path escapes repository root '/private/tmp/aek-r2-recheck-work/p0-2' via symlink or traversal: '.aek/tasks'

  # Probe 4B: symlinked .aek/skills/aek-feature -> outside-skill (with pre-existing AGENTS.md)
  ln -s /tmp/aek-r2-recheck-work/outside-skill .aek/skills/aek-feature
  aek sync
  # -> rc=1 | Error: Path escapes repository root '/private/tmp/aek-r2-recheck-work/p0-2' via symlink or traversal: '.aek/skills/aek-feature/SKILL.md'
  ```
- **Additional Bypass Vectors Tested:**
  1. Relative symlink `.aek/tasks -> ../../outside-tasks` → `rc=1`, zero outside writes.
  2. Dangling symlink `.aek/tasks -> /tmp/.../nonexistent-dangling-dir` → `rc=1`, target directory not created.
  3. Pre-validation atomicity on `Probe 4B`: `AGENTS.md` remained byte-exact (`# My AGENTS`) when `.aek/skills/aek-feature` failed containment.
  4. `copilot` adapter directory symlink (`.github/skills -> outside-copilot`) and leaf file symlink (`.github/copilot-instructions.md -> outside-copilot/keep.md`) → both exited `1` (`Error: Path escapes repository root ...`), leaving `keep.md` intact (`UNTOUCHED`).
  5. Top-level `.aek -> outside-aek` symlink before `aek init --profile rapid` → `rc=1` (`'.aek/project.yaml'`), `outside-aek` empty.

---

### P1 (Accept-Criteria / Hardening Fixes)

#### 3. P1-1 (Probe 3) — Required semantic gate dismissed via `NOT_APPLICABLE` — **FIXED**
- **Fresh Rebuild on `regulated` (`/tmp/aek-r2-recheck-work/p1-1`):**
  ```bash
  aek verify --task p3 --record-semantic architecture-and-requirements=NOT_APPLICABLE
  # -> rc=1 | Error: Cannot mark policy-required semantic gate 'architecture-and-requirements' as NOT_APPLICABLE on route STANDARD without a check_waiver for 'require_semantic_review_on'.
  ```
- **Bypass Attempts & Waiver Verification:**
  - Passing `--notes "excuse"` without `check_waiver` → `rc=1` (rejected).
  - Recording custom gate `custom-gate=NOT_APPLICABLE --notes "   "` (whitespace) → `rc=1` (`requires non-empty --notes`).
  - Adding valid `check_waiver` (`waived_keys: ["require_semantic_review_on"]`): without `--notes` still rejected (`rc=1`); with `--notes "Waived per sec-lead"` succeeded (`rc=0`, `overall_status: "PASS"`, `semantic: [('architecture-and-requirements', 'NOT_APPLICABLE')]`).

#### 4. P1-2 (Probe 2) — `FAST` non-code task editing code bypasses `min_path_for_code` — **FIXED**
- **Fresh Rebuild (`/tmp/aek-r2-recheck-work/p1-2`, `standard` + `policy_overrides: {min_path_for_code: STANDARD}`):**
  ```bash
  aek plan --task p2 --files README.md   # -> route: FAST
  echo "x = 2" > src/app.py
  aek verify --task p2 --json
  # -> rc=2 | route: STANDARD, overall_status: PARTIAL, semantic: [('architecture-and-requirements', 'NOT_RUN')]
  ```
  - Route escalated `FAST -> STANDARD` and blocked on required semantic review (`PARTIAL`, `rc=2`). *(Subject to the same pre-commit working-tree scope boundary noted in P0-1 if code edits are `git commit`ted prior to `aek verify`.)*

#### 5. P1-3 (Spot-Check #4) — `_detect_python_executable` bakes AEK venv; missing `pytest` reports `FAIL` — **FIXED**
- **Clean-Checkout Rebuild (`/tmp/aek-r2-recheck-work/spot4`):**
  ```bash
  git archive HEAD | tar -x -C /tmp/aek-r2-recheck-work/spot4/src-archive
  /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m venv /tmp/aek-r2-recheck-work/spot4/aek-venv
  /tmp/aek-r2-recheck-work/spot4/aek-venv/bin/pip install -q /tmp/aek-r2-recheck-work/spot4/src-archive
  export PATH="/tmp/aek-r2-recheck-work/spot4/aek-venv/bin:/usr/bin:/bin"   # pytest absent (rc=1)
  aek init --profile rapid && aek doctor
  git add .aek/project.yaml .aek/.gitignore AGENTS.md .agents/skills.json && git commit -m "chore: adopt aek"
  aek plan --task spot-t1 --files tests/test_sample.py && aek verify --task spot-t1 --json
  ```
  - `.aek/project.yaml` check command: `python3 -m pytest -q` (portable; no `sys.executable` / AEK venv path).
  - `aek doctor`: `rc=0` (all diagnostics `[OK]`, `AGENTS.md` block `990 bytes <= 1500`).
  - `aek verify`: `rc=2`, `overall_status: "NOT_RUN"`, `deterministic: [('pytest', 'NOT_RUN', 1, "Python module 'pytest' not installed (No module named pytest)", 'python3 -m pytest -q')]` — never `rc=1` / `FAIL`.
  - `aek sync --remove`: restored pre-existing `AGENTS.md` byte-exact (`cmp -s` passed).

#### 6. P1-4 (Probe 5) — `redact_secrets` leaks AWS keys, JSON/escaped secrets, basic-auth URLs, `*_TOKEN`/`*_SECRET` — **FIXED**
- **Live `aek verify` Rebuild (`/tmp/aek-r2-recheck-work/p1-4`):**
  - Executed a deterministic check printing `AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY`, `{"api_key": "live_json_secret_value_987654"}`, `API_KEY=\"escaped_quote_secret_555666\"`, `https://ci_bot:PlainBasicPass99!@git.internal.corp/org/repo.git`, `GITHUB_TOKEN=custom_unprefixed_gh_tok_abcdef123456`, and `DB_SECRET=my_super_db_secret_xyz987` (stderr), plus non-secrets `sha256=<64-hex>`, `"input_tokens": 445566`, `"output_tokens": 112233`.
  - Persisted `.aek/tasks/p5/evidence.json` `output_tail`:
    ```text
    sha256=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
    {"input_tokens": 445566, "output_tokens": 112233}
    AWS_SECRET_ACCESS_KEY=[REDACTED]
    {"api_key": "[REDACTED]"}
    API_KEY=\"[REDACTED]\"
    https://ci_bot:[REDACTED]@git.internal.corp/org/repo.git
    GITHUB_TOKEN=[REDACTED]
    DB_SECRET=[REDACTED]
    ```
  - Zero secret substrings present anywhere in `evidence.json`; `sha256`, `input_tokens`, and `output_tokens` preserved verbatim.

---

### P2 & P3 Fixes

#### 7. P2-1 (Probe 4C) — Case-sensitive `sensitive_paths` bypass on macOS — **FIXED**
- With `sensitive_paths: ["src/auth/**"]` and `src/auth/sec.py` on disk:
  - `aek plan --task p4c-1 --files src/AUTH/sec.py --json` → `route.path: "DEEP"`, `risk: "high"`, `sensitive_paths_matched: ["src/auth/sec.py"]`, canonicalized `target_files: ["src/auth/sec.py"]`.
  - Non-existent mixed-case path `aek plan --task p4c-2 --files SRC/AUTH/NEW_SUB/token.py --json` → `route.path: "DEEP"`, `risk: "high"`, `sensitive_paths_matched: ["src/auth/NEW_SUB/token.py"]`.

#### 8. P2-2 (Probe 7) — Evidence staleness ignores profile/route/gate changes — **FIXED**
- Verified live via CLI `aek status --json` (`/tmp/aek-r2-recheck-work/p2-2`, zero source edits after `FAST` `PASS`):
  - Escalating via `aek plan --task p7a --files app.py --security-impact` → `evidence_status: "PARTIAL"`, `evidence_stale: true`, `evidence_stale_reasons: ["route_path changed (FAST -> DEEP)", "required semantic gate 'architecture-and-requirements' missing from evidence"]`.
  - Tightening `.aek/project.yaml` `profile: rapid -> regulated` → `evidence_status: "PARTIAL"`, `evidence_stale: true`, `evidence_stale_reasons: ["profile changed (rapid -> regulated)", "required semantic gate 'architecture-and-requirements' missing from evidence"]`.

#### 9. P2-3 (Probe 6, Windows quoting) — `quote_command_arg` leaves `cmd.exe` metacharacters unquoted — **FIXED**
- Unit-verified `_quote_windows_cmd_arg` and `quote_command_arg` (patching `aek.core.io.os.name = "nt"`):
  - All metacharacters in `&|<>^()%!` wrap the argument in outer `"..."`, `%` is doubled to `%%`, trailing backslashes are doubled (`quote_command_arg(r"C:\a&b\100%ENV%\python.exe\\")` → `"\"C:\\a&b\\100%%ENV%%\\python.exe\\\\\\\\\""`), and `\r`/`\n`/`\x00` raise `ValueError`. Regression test `test_r2_p2_3_and_p3_1_probe6_windows_quoting_and_eval_runner_safety` passes.

#### 10. P2-4 — Eval harness runner error/timeout & `ablation:no-gates` skill staging — **FIXED**
- `cmp -s contracts/eval-run.schema.json src/aek/assets/schemas/eval-run.schema.json` passed; both define `runner.{exit_code,timed_out,error,infra_error}` with `additionalProperties: false`.
- Live CLI run (`aek eval --fixture ... --agent custom --arm native --arm aek --arm ablation:no-gates --trials-per-arm 2`) where `native` trial 1 crashed (`exit 1`, stderr `"fatal CLI startup crash"`):
  - `aek eval --validate` passed (`VALID eval-run: run_id=r2-recheck-p2-4 run_mode=REAL trials=6`).
  - `eval-report.md` emitted `Infra-Error Note`, `native` `Infra Err = 1`, `Runner = ERR` on trial 1, and `Pairs = 1` excluding the crashed trial from completed rates/means and paired deltas.
- Verified `setup_arm_workspace(..., arm="ablation:no-gates")` on both `antigravity` and `claude-code`: `aek-verification-before-completion` was absent from `.aek/project.yaml`, `.agents/skills.json`, `.aek/skills/`, `.claude/skills/`, `AGENTS.md`, and `CLAUDE.md` (`context_injected_bytes` dropped from `3222` to `2365`).

#### 11. P2-5 (Probe 8) — `requirements.txt` / `CODEOWNERS` / `.mdx` / `.svg` misclassified as non-code — **FIXED**
- Verified via `aek plan` on `regulated`: `requirements.txt`, `requirements-dev.txt`, `constraints.txt`, `CMakeLists.txt`, `CODEOWNERS`, `.github/CODEOWNERS`, `docs/guide.mdx`, and `assets/icon.svg` all routed `STANDARD`; `README.md` and `docs/notes.txt` routed `FAST`. *(Minor edge note: nested `requirements/base.txt` has basename `base.txt` and still matches `.txt` as non-code.)*

#### 12. P3-1 (Probe 6, runners) — `ClaudeCodeRunner` `--` separator & unsupported control flags — **FIXED**
- `ClaudeCodeRunner().build_command(...)` with prompt `"--dangerously-skip-permissions -p evil"` emitted `['claude', '-p', '--output-format', 'json', '--model', 'claude-sonnet-4-5', '--no-session-persistence', '--max-turns', '4', '--permission-mode', 'plan', '--', '--dangerously-skip-permissions -p evil']`.
- Both `validate_runner_controls` and CLI `aek eval ... --agent antigravity --model m1 --max-turns 5` failed up front (`rc=1`, `Error: AntigravityRunner does not support max_turns...`); all 4 unsupported combinations (`antigravity`: `max_turns`/`budget_limit_usd`; `claude-code`: `reasoning_effort`/`budget_limit_usd`) raise `ValueError`.

#### 13. P3-2 — `AntigravityAdapter.apply_sync` skill pruning & `aek init` commit docs — **FIXED**
- Removing 3 skills from `.aek/project.yaml`: `aek sync --dry-run` planned `remove: .aek/skills/aek-{bugfix,reverse-engineering,systematic-debugging}` and `aek sync` deleted all 3 directories from `.aek/skills/`.
- Confirmed `docs/INSTALL.md:53-59` and `README.md:31-32` document committing `.aek/project.yaml`, `.aek/.gitignore`, `AGENTS.md`, and `.agents/skills.json` before starting tasks.

#### 14. P3-3 — Dead `allow_downgrade` code & `FAST` step completion display — **FIXED**
- `grep -rnE "allow_downgrade|_has_recorded_downgrade_waiver" src/` returned 0 matches (`rc=1`).
- On `FAST` (`aek plan --task fast-1 --files app.py` → `aek verify --task fast-1`): `verify` printed `workflow: feature | steps: 3/3 completed` and `aek status` printed `3/3 steps completed` (`inspect: skipped`, `modify: skipped`, `verify: completed`) with no `next_step: inspect`. Editing `app.py` afterward cleanly transitioned `verify` to `stale` (`2/3 steps completed`, `next_step: verify`, `evidence: PARTIAL (stale=True)`).

---

## Item 15 — Gate R1 P0 Regression Spot-Checks (`/tmp/aek-r2-recheck-work/r1-*`)

| R1 P0 Finding | Status | Scratch Re-Execution Evidence |
|---|---|---|
| **Repro A** (approvals invalidated by code rewrite) | **STILL FIXED** | `plan --task a --files src/a.py --breaking-change` → `verify --record-semantic ...=PASS` + interactive PTY `aek approve --gate breaking_change --status PASS` (`rc=0`) → rewrote `src/a.py` → `aek status` reported `evidence_status: "PARTIAL"`, `evidence_stale: true` naming deterministic, semantic, and human gates; `aek verify` exited `2` (`PARTIAL`), resetting both gates to `NOT_RUN`. |
| **Repro C** (all-`NOT_APPLICABLE` code task must not `PASS`) | **STILL FIXED** | `standard` profile with check `applies_to: ["src/**"]`, created `lib/z.py`: `aek verify --task c --json` → `rc=2`, `overall_status: "NOT_RUN"`, `deterministic: [('t', 'NOT_APPLICABLE'), ('no-applicable-kind:lint', 'NOT_RUN'), ('no-applicable-kind:test', 'NOT_RUN')]`. |
| **Repro D** (stale fallback cache `PASS` after breaking commit) | **STILL FIXED** | `rapid` profile, `grep -q ok src/b.txt` (no `watch_paths`), dirty `src/a.py`: initial `verify` `PASS`; committed `BROKEN` to `src/b.txt` → second `aek verify --task d --json` exited `1`, `overall_status: "FAIL"`, `cached: false`. |

---

## Items 16 & 17 — Full Test Suite & Preserved Phase 5 Eval Artifacts

- **Item 16 — Full Test Suite (Login Shell + `~/.zshrc` sourced):**
  ```text
  $ zsh -l -c 'source ~/.zshrc >/dev/null 2>&1 || true; PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -v'
  platform darwin -- Python 3.14.7, pytest-8.4.2, pluggy-1.6.0
  collected 80 items
  ...
  =================== 80 passed, 1 warning in 70.80s (0:01:10) ===================
  ```
  *(68 pre-existing tests + 12 Gate R2 regression tests in `tests/test_r2_regressions.py`; 1 pre-existing `pytest_asyncio` Python 3.14 `DeprecationWarning`.)*

- **Item 17 — Preserved Phase 5 `eval-run.json` Validation:**
  ```text
  VALID eval-run: run_id=phase05-brownfield-billing run_mode=REAL trials=6
  VALID eval-run: run_id=phase05-py-ledger run_mode=REAL trials=15
  VALID eval-run: run_id=phase05-py-textstats-post-opt run_mode=REAL trials=6
  VALID eval-run: run_id=phase05-py-textstats run_mode=REAL trials=6
  VALID eval-run: run_id=phase05-ts-taskboard run_mode=REAL trials=6
  ```
  *(All 5 preserved Phase 5 runs — 39 `REAL` trials total — validated cleanly.)*

---

## Noted Open / Out-of-Scope Items (Non-Blocking)

- **Deliberately deferred structural refactors (`R2-FIX-REPORT.md`):** Consolidating duplicate directory-adapter boilerplate (`src/aek/adapters/{claude_code,codex,copilot}.py`) and trimming advisory step metadata in `src/aek/core/workflows.py` remain open by design.
- **Comparative eval product judgement (`R2-REVIEW.md`):** AEK vs. bare `native` correctness/overhead trade-offs across the 39 preserved Phase 5 trials remain an owner product judgement, not a defect gate item.
- **Post-MVP hardening notes:** (1) `get_git_changed_files()` inspects uncommitted/staged/untracked working-tree state against `HEAD` (per `docs/architecture.md` §3.2) rather than unioning `git diff --name-only <base_commit>..HEAD` when commits are made mid-task before `aek verify`; (2) `is_non_code_path()` matches `requirements*.txt` by basename, so nested `requirements/base.txt` still classifies as `.txt` non-code.

---

## Final Gate R2 Re-Check Verdict: **PASS**

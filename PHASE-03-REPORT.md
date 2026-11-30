# Phase 3 Report — AI Engineering Kit (AEK)

- **Branch:** `antigravity/aek-phase03` (based on `main` @ `c9b1097`)
- **Date:** 2026-11-25
- **Scope:** Executable workflows (`feature`, `bugfix`, `reverse-engineering`), remaining agent adapters (`claude-code`, `codex`, `copilot`, `generic`), AEK-native Superpowers-adapted discipline skills with MIT attribution, and Gate R1 P2/P3 + test-hygiene cleanups.

---

## 1. Deliverables Implemented

### 1.1 Three Executable Workflows (`feature`, `bugfix`, `reverse-engineering`)
- Added `src/aek/core/workflows.py` defining `StepSpec`, `WorkflowSpec`, `WORKFLOWS`, `get_workflow()`, `get_workflow_steps()`, `select_workflow_skills()`, `build_phase_record()`, and `summarize_workflow_progress()`.
- Every path (`FAST`, `STANDARD`, `DEEP`) for all three workflows maps 1:1 to `PATH_PHASES[path]` with workflow-specific step `objective`, `required_evidence`, `skills`, `quality_gates`, and `read_only` markers.
- Wired into:
  - `src/aek/core/router.py`: enforces enabled workflows from `.aek/project.yaml` and uses `select_workflow_skills()` so only the active workflow's primary + applicable discipline skills are selected (progressive disclosure).
  - `src/aek/core/state.py`: populates `state.phases[]` via `build_phase_record()` on `plan` and `detect_and_apply_escalations()`, and extends `complete_phase(..., evidence=...)` to persist step evidence strings.
  - `src/aek/quality/gates.py`: uses workflow-specific `semantic_criterion` for semantic gates and marks `verify`/`validate` completed with `verification_passed:<evidence_path>` on `overall_status == "PASS"`.
  - `src/aek/cli.py`: added `--evidence` to `plan` and `status`, surfaced `workflow_progress` in `status --json` and CLI output, and updated `task-state.schema.json` (both `contracts/` and `src/aek/assets/schemas/`) with optional step metadata fields.
- End-to-end tests in `tests/test_workflows_e2e.py` (`test_feature_workflow_e2e`, `test_bugfix_workflow_e2e`, `test_reverse_engineering_workflow_e2e`).

### 1.2 Adapters (`claude-code`, `codex`, `copilot`, `antigravity`, `generic`)
- Added shared conflict-safe rules and directory-skill projection helpers in `src/aek/adapters/base.py` (`MANAGED_SKILL_MARKER`, `bundled_skill_text`, `plan_managed_rules_file`, `prepare_managed_rules_write`, `commit_managed_rules_write`, `remove_managed_rules_file`, `doctor_managed_rules_file`, `validate_staged_skills_writable`, `plan_staged_skills`, `apply_staged_skills`, `remove_staged_skills`, `doctor_staged_skills`).
- Implemented:
  - `src/aek/adapters/claude_code.py` (`ClaudeCodeAdapter`): `CLAUDE.md` delimited block (`<= 1500` bytes) + `.claude/skills/<name>/SKILL.md` (`hooks="unsupported"`).
  - `src/aek/adapters/codex.py` (`CodexAdapter`): `AGENTS.md` delimited block (`<= 1500` bytes) + `.agents/skills/<name>/SKILL.md` (`hooks="unsupported"`).
  - `src/aek/adapters/copilot.py` (`CopilotAdapter`): `.github/copilot-instructions.md` delimited block (`<= 1500` bytes) + `.github/skills/<name>/SKILL.md` (`hooks="unsupported"`).
- Refactored `src/aek/adapters/generic.py` and `src/aek/adapters/antigravity.py` to share `doctor_managed_rules_file()` (catching duplicate/malformed markers in `doctor`) and added explicit `UNVERIFIED` warning diagnostic to `GenericAdapter.doctor_check()`.
- Updated `src/aek/adapters/__init__.py` (`SUPPORTED_ADAPTERS`), `src/aek/cli.py` (`--adapter` choices), and `project.schema.json` (both `contracts/` and `src/aek/assets/schemas/`).

### 1.3 Adapted Discipline Skills (MIT Attribution)
- Adapted into AEK-native structure and contracts (not copied as a plugin bundle):
  - `src/aek/assets/skills/aek-systematic-debugging/SKILL.md`: four-stage root-cause protocol, 2-hypothesis escalation rule, wired into `bugfix` and `DEEP` `reverse-engineering`.
  - `src/aek/assets/skills/aek-verification-before-completion/SKILL.md`: fresh post-edit `aek verify`, fail-closed `NOT_RUN`/`PARTIAL`/`FAIL` rules, wired into verification steps across `feature`, `bugfix`, and `reverse-engineering`.
- Added MIT license + upstream attribution (`obra/superpowers` `v7.0.2`, https://github.com/obra/superpowers) inside both `SKILL.md` files and in `docs/THIRD-PARTY-NOTICES.md`.
- Progressive disclosure preserved: always-on rule blocks remain `<= 1500` bytes without skill body injection, and `select_workflow_skills()` excludes `aek-systematic-debugging` on `feature` tasks.

### 1.4 R1 P2/P3 & Test-Hygiene Cleanups
- **P2 re-plan downgrade (`src/aek/core/state.py`):** On existing tasks, `create_or_update_task_state()` ORs risk/scope flags, takes max uncertainty/complexity/risk, merges `target_files` and `sensitive_paths_matched`, keeps `max(existing.path, decision.path)`, and rejects explicit `--path` downgrades unless `allow_downgrade=True` with a recorded interactive `check_waiver`.
- **P2 pytest detection & exit 126/127 (`src/aek/core/config.py`, `src/aek/quality/runner.py`, `src/aek/quality/gates.py`):** `detect_project_checks()` prefers repo `.venv` Python if present, else `sys.executable`, quoted via `quote_command_arg()` (`shlex.quote` / `subprocess.list2cmdline`), emitting `<py> -m pytest -q`. Exit `126`/`127` (plus `9009` on Windows) maps to `NOT_RUN` (`command not found`), still failing closed (exit `2`).
- **P2 schemas (`contracts/` & `src/aek/assets/schemas/`):** Replaced `"minLength": 1` with `"minItems": 1` on `task-state.schema.json` (`phases`) and `eval-run.schema.json` (`trials`); added negative tests in `tests/test_schemas.py`.
- **P2 watch-paths walk (`src/aek/core/context.py`, `src/aek/quality/gates.py`):** Added `list_repo_files()` using `git ls-files -co --exclude-standard -z` inside Git repos, falling back to `_walk_repo_files()` only outside Git.
- **P2 test isolation/portability & CI (`src/aek/core/io.py`, `tests/conftest.py`, `.github/workflows/ci.yml`):** Deduplicated atomic file helpers into `src/aek/core/io.py`, added `autouse` `HOME`/`USERPROFILE`/`GIT_CONFIG_GLOBAL`/`GIT_CONFIG_NOSYSTEM` isolation in `tests/conftest.py`, quoted `sys.executable` in check commands across tests, and added 3-OS CI matrix (`ubuntu-latest`, `macos-latest`, `windows-latest` × Python `3.11`, `3.13`).
- **P3 `aek eval` (`src/aek/cli.py`):** Exits `2` (`NOT_RUN`) when invoked without `--validate`.
- **P3 check `cwd` (`src/aek/quality/runner.py`, `src/aek/core/config.py`):** `validate_check_cwd()` rejects workdirs escaping `repo_root` at both config load (`doctor`/`plan`) and execution (`runner`).
- **P3 `ensure_aek_gitignore` (`src/aek/core/config.py`):** Appends only missing `tasks/`/`skills/` lines without rewriting user comments, ordering, or custom entries.
- **R1-RECHECK item 7 (`tests/conftest.py` and existing test git helpers):** Isolated test `git` calls via `GIT_CONFIG_GLOBAL=/dev/null`, `git -c core.hooksPath=`, and `--no-verify` on test commits.

---

## 2. Live Adapter Verification & `UNVERIFIED` List

All live checks ran in isolated temporary Git repositories (`/tmp/aek-phase03-live-*`, removed immediately afterward):

| Adapter | Status | Evidence / Exact Reason |
|---|---|---|
| `antigravity` | **VERIFIED** | `agy --mode plan --print-timeout 90s` exited `0` and output `aek-bugfix, aek-feature, aek-reverse-engineering, aek-systematic-debugging, aek-verification-before-completion` from gitignored `.aek/skills/` via `.agents/skills.json`. |
| `claude-code` | **VERIFIED** | Single run `claude -p --model haiku --max-turns 1 --no-session-persistence` exited `0` and output `rapid` (from `CLAUDE.md`) and `aek-bugfix, aek-feature, aek-reverse-engineering, aek-systematic-debugging, aek-verification-before-completion` (from `.claude/skills/`). |
| `codex` | **UNVERIFIED** | Single run `codex exec --skip-git-repo-check --sandbox read-only` exited `1` with `ERROR: {"detail":"The 'gpt-6.2-sol' model is not supported when using Codex with a ChatGPT account.","error":{"type":"invalid_request_error","code":"model_not_found",...}}`. Recorded in `src/aek/adapters/codex.py` (`CODEX_LIVE_VERIFIED = False`). |
| `copilot` | **UNVERIFIED** | `copilot` CLI not installed on this host (`copilot not found`) and `gh extension list` returned `no installed extensions found`. Recorded in `src/aek/adapters/copilot.py` (`COPILOT_LIVE_VERIFIED = False`). |
| `generic` | **UNVERIFIED** | Rules-only `AGENTS.md` fallback (`skills="unsupported"`, `hooks="unsupported"`); not live-tested against a standalone generic agent. |

---

## 3. Test Verification Results

All commands ran after the final code/test edit:

1. **Full suite in login shell:**
   ```text
   $ zsh -l -c 'PYTHONPATH=src python3 -m pytest -q'
   45 passed, 1 warning in 27.11s
   ```
   *(Single warning is an upstream `pytest_asyncio` Python 3.14 `asyncio.get_event_loop_policy` `DeprecationWarning`.)*

2. **Full suite in restricted non-login PATH:**
   ```text
   $ PATH="/usr/bin:/bin:/usr/sbin:/sbin" PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -q
   45 passed, 1 warning in 26.48s
   ```
   (Matches login shell 45/45; R1-RECHECK item 7 non-login divergence is resolved.)

3. **Explicit R1 P0/P1 regression re-run:**
   ```text
   $ zsh -l -c 'PYTHONPATH=src python3 -m pytest -v -k "p0_1 or p0_2 or p0_3 or p1_1 or p1_2 or p1_3"'
   8 passed, 37 deselected, 1 warning in 6.46s
   ```

---

## 4. Known Limitations

- `codex`, `copilot`, and `generic` adapters remain `UNVERIFIED` in live agent sessions (see §2) and emit `warn` diagnostics in `aek doctor`.
- GitHub Actions 3-OS CI matrix (`.github/workflows/ci.yml`) is added as a workflow definition and has not yet been executed on GitHub-hosted Linux/Windows/macOS runners (local tests ran on macOS Darwin Python 3.14.7 only).
- Phase 4 paired A/B evaluation (`aek eval`) and Phase 5 cross-stack validation fixtures (`>=3` materially different repos) are out of scope for Phase 3 (`aek eval` without `--validate` exits `2` `NOT_RUN`).
- Interactive `aek approve` TTY limitation documented in `docs/architecture.md` §3.4 remains unchanged: an agent with PTY access can forge a TTY prompt without an external human-signed commit/signature.

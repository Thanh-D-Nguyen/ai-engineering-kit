# AEK Base Refactor — M0 (AEK side) + M1 Report

**Branch:** `antigravity/aek-m1-core-extract` (branched from `main` @ `ed96de1` / tag `aek-v0.1-baseline`)
**Status:** M0 (AEK side) + M1 implementation and local verification complete; pending merge + full OS × Python matrix CI gate per `docs/ORCHESTRATION.md`.

## Commits on `antigravity/aek-m1-core-extract`

1. `c28ce52` — `docs(m0): record v0.1 baseline and capture v1 compatibility fixtures`
2. `ccce9b8` — `refactor(m1): extract AEK Base primitives and wrap bundled engineering pack`
3. `97956b4` — `test(m1): add v1 compatibility and base/pack boundary tests`
4. Final commit — `docs(m1): add M1-REPORT.md and update STATE.md for AEK Base refactor`

## Module Map (Old → New)

| Old v0.1 Module / Symbols | New Location | Notes |
| --- | --- | --- |
| `src/aek/core/workflows.py` (`WORKFLOWS`, `get_workflow`, `get_workflow_steps`, `get_workflow_step`, `select_workflow_skills`) | `src/aek/packs/engineering/workflows.py` (plus `WORKFLOW_NAMES`, `DEFAULT_WORKFLOWS`, `DEFAULT_SKILLS`) | Built-in `feature`, `bugfix`, `reverse-engineering` workflow specs moved out of Base. |
| `src/aek/core/config.py` (`DEFAULT_WORKFLOWS`, `DEFAULT_SKILLS`) | `src/aek/packs/engineering/workflows.py` | Removed hardcoded engineering workflow/skill defaults from `core/config.py`; resolved lazily via `aek.packs.get_default_pack()` when omitted. |
| `src/aek/core/profiles.py` (all) | Deleted; split into `src/aek/core/policy.py` (generic) and `src/aek/packs/engineering/profiles.py` (`BUILTIN_PROFILES`, `POLICY_PATH_ORDER`, `ENGINEERING_POLICY_SCHEMA`, `load_builtin_profile`, `resolve_effective_policy`) | Generic raise-only + waiver policy engine kept in Base; engineering profile names & schema moved to pack. |
| `src/aek/core/router.py` (all: `PATH_ORDER`, `PATH_PHASES`, `RoutingInputs`, `RoutingDecision`, `classify_and_route`) | `src/aek/packs/engineering/router.py` | Deleted `src/aek/core/router.py`; FAST/STANDARD/DEEP routing and changed-file-count risk scoring live in pack. |
| `src/aek/core/context.py` (`MANIFEST_CANDIDATES`, `_COMMIT_SHA_RE`, `_run_git`, `is_git_repo`, `get_git_head`, `get_git_diff_digest`, `list_repo_files`, `get_git_changed_files`, `is_working_tree_dirty`, `_sibling_test_candidates`, `GitFilesystemContextProvider`) | `src/aek/packs/engineering/git_scope.py` | Git-specific scope computation and context provider moved to engineering pack. |
| `src/aek/core/state.py` (`_LEVEL_ORDER`, `PLANNING_PHASES`, `IMPLEMENTATION_PHASES`, `VERIFICATION_PHASES`, `_config_digest`, `compute_phase_fingerprint`, `evaluate_phase_staleness`, `detect_and_apply_escalations`, `complete_phase`, `create_or_update_task_state`) | `src/aek/packs/engineering/state.py` | Phase classification, Git-based escalation, and engineering task creation moved to pack; delegates persistence/hashing/invalidation to Base. |
| `src/aek/quality/gates.py` (`HUMAN_TRIGGER_QUESTIONS`, `compute_check_fingerprint`, `compute_scope_fingerprint`, `evaluate_evidence_staleness`, `_has_semantic_waiver`, `_active_human_triggers`, `run_verify`) | `src/aek/packs/engineering/gates.py` | Git/profile gate triggers and engineering `run_verify` orchestration moved to pack; delegates evidence I/O, check caching, and aggregation to Base. |
| `src/aek/quality/gates.py` (`SKIP_WALK_DIRS`, `_walk_repo_files`) | `src/aek/core/context.py` (`SKIP_WALK_DIRS`, `walk_repo_files`) | Pure filesystem walker moved into Base context module so non-Git packs can reuse it. |
| — (new) | `src/aek/packs/__init__.py`, `src/aek/packs/engineering/__init__.py` | Internal bundled-pack seam (`EngineeringPack`, `ENGINEERING_PACK`, `get_engineering_pack`, `get_default_pack`). |

## What Stayed in Base & Justification

| Base Module | Kept Symbols / Responsibilities | Justification |
| --- | --- | --- |
| `src/aek/core/io.py` | `redact_secrets`, `ensure_repo_contained_path`, `read_text_preserve_newlines`, `detect_line_ending`, `atomic_write_text`, `atomic_write_json`, `quote_command_arg` | Pure cross-platform atomic I/O, path containment, and redaction primitives used by every pack and adapter. |
| `src/aek/core/glob.py` | `to_posix_rel`, `resolve_repo_rel`, `posix_glob_match`, `match_any_glob`, `is_non_code_path` | Pack-agnostic POSIX path normalization and glob matching. |
| `src/aek/core/schemas.py` | `SchemaValidationError`, `load_schema`, `validate_against_schema` | Generic JSON Schema Draft 2020-12 loader and validator. |
| `src/aek/core/policy.py` | `PolicyDowngradeError`, `PolicySchema`, `PolicyResolver`, `compute_policy_overrides_digest`, `valid_waived_keys`, `apply_policy_overrides` | Generic raise-only policy merge and `check_waiver` enforcement parameterized by `PolicySchema`; contains zero engineering profile or path-tier names. |
| `src/aek/core/workflows.py` | `StepSpec`, `WorkflowSpec`, `lookup_workflow`, `lookup_workflow_steps`, `lookup_workflow_step`, `select_skills_for_workflow`, `build_phase_record`, `summarize_workflow_progress` | Generic step descriptor, lookup helpers, and progress summary mechanism usable by any pack (`AEK-BASE-REFACTOR-PLAN.md` §1 allows keeping generic step description and policy application in Base). |
| `src/aek/core/context.py` | `ContextPointer`, `ContextHints`, `ContextProvider`, `is_internal_path`, `SKIP_WALK_DIRS`, `walk_repo_files` | Pack-agnostic file-pointer protocol and filesystem enumeration without Git assumptions. |
| `src/aek/core/state.py` | `TaskStateError`, `utc_now_iso`, `sha256_bytes`, `sha256_text`, `sha256_file`, `sha256_repo_file`, `diff_fingerprints`, `validate_task_id`, `tasks_root`, `task_dir`, `task_state_path`, `resolve_task_id`, `load_task_state`, `save_task_state`, `mark_phase_completed`, `invalidate_stale_phases` | Pack-agnostic state persistence, SHA-256 hashing, and callback-driven phase invalidation (`invalidate_stale_phases` takes `fingerprint_fn`). |
| `src/aek/core/config.py` | `DEFAULT_ADAPTERS`, `ConfigError`, `ProjectConfig`, `project_config_path`, `load_project_config`, `detect_project_checks`, `build_default_project_config`, `write_project_config`, `ensure_aek_gitignore` | Canonical `.aek/project.yaml` config loader/writer. Hardcoded `DEFAULT_WORKFLOWS`/`DEFAULT_SKILLS` removed; accepts injected `policy_resolver` / `workflows` / `skills` and falls back lazily to `aek.packs.get_default_pack()` for v1 compatibility. |
| `src/aek/quality/runner.py` | `DeterministicRunResult`, `validate_check_cwd`, `run_deterministic_check` | Pack-agnostic cross-platform subprocess runner with timeout tree termination and secret redaction. |
| `src/aek/quality/gates.py` | `SemanticUpdate`, `HumanDecisionUpdate`, `evidence_file_path`, `load_evidence`, `save_evidence`, `execute_deterministic_check_entry`, `aggregate_overall_status`, `exit_code_for_status` | Pack-agnostic evidence persistence, cached deterministic check runner, fail-closed tri-category status aggregation, and CLI exit code mapping. |
| `src/aek/adapters/*` | `AntigravityAdapter`, `ClaudeCodeAdapter`, `CodexAdapter`, `CopilotAdapter`, `GenericAdapter`, `base.py` helpers | Preserved unchanged in M1 so v1 adapter behavior and byte-exact user file preservation remain frozen. |

## Plan vs. Code Notes / Discrepancies

- **Baseline commit/tag alignment:** Tag `aek-v0.1-baseline` points to `ed96de1` (AEK Base refactor + design pack plan commit), whereas `docs/AEK-BASE-REFACTOR-PLAN.md` references `0a53802` and CI run `45921797655` ran on `9bb85e9`. Verified that `src/`, `contracts/`, and `tests/` are byte-identical across `9bb85e9`, `0a53802`, and `ed96de1` (only documentation files changed). Recorded in [`docs/BASELINE-V01.md`](docs/BASELINE-V01.md).
- **`detect_project_checks` and `render_agents_block`:** Kept in `src/aek/core/config.py` and `src/aek/adapters/base.py` unchanged for M1 because v1 `init` check auto-detection and `AGENTS.md` managed block text are frozen v1 behavior; pack-driven adapter/check resolution is deferred to M2.

## Compatibility Tests Added (`tests/test_v1_compat.py`)

1. `test_v1_fixture_opens_and_behaves_identically_for_status_and_verify` — Copies captured v1 `project.yaml`, `state.json`, `evidence.json`, and workspace files from `tests/fixtures/v1/`, verifies `status --json` (`exit 0`, exact keys, `PASS`, `stale=False`) and `verify --json` (`exit 0`, cached `PASS`), then modifies `app.py` and confirms live invalidation flips `evidence_stale=True`, `"verify" in stale_phases`, and `evidence_status="PARTIAL"`.
2. `test_fast_plan_json_shape_exit_code_and_lightweight_execution` — Verifies `plan --intent bugfix --files app.py --json` (`exit 0`, exact v1 key set, `FAST` phases `["inspect", "modify", "verify"]`) and `verify --json` (`exit 0`, `PASS`, `semantic=[]`, `human_decisions=[]`, no extra work on FAST route).
3. `test_standard_verify_json_shape_and_exit_codes` — Verifies `STANDARD` route `verify --json` returns exit code `2` (`PARTIAL`, `architecture-and-requirements=NOT_RUN`) with exact evidence keys, exit code `0` (`PASS`) after `--record-semantic`, and exit code `1` (`FAIL`) when a required check fails.
4. `test_adapter_sync_preserves_user_files_byte_exact_lf_and_crlf` — Verifies `init` + `sync` + `sync --remove` across `antigravity` and `claude-code` preserve pre-existing LF `AGENTS.md`, CRLF `CLAUDE.md` (with zero bare `\n` introduced), `.agents/skills.json`, and user-owned CRLF `.claude/skills/my-custom-skill/SKILL.md` byte-for-byte.
5. `test_base_pack_separation_and_pack_agnostic_primitives` — AST-checks Base primitive modules (`core/{io,glob,schemas,policy,workflows,context,state}.py`, `quality/{runner,gates}.py`) for zero `aek.packs` imports and zero hardcoded engineering workflow/tier literals, and exercises `apply_policy_overrides` and `invalidate_stale_phases` with synthetic non-engineering data.

## Verification Outputs

Note: Global Python 3.14 on this machine has an editable install pointing to an older worktree, so all local checks were executed with `PYTHONPATH=src` pointing directly at `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-m1/src`. Local `python3.11` (`Python 3.11.15`) lacks `PyYAML`/`jsonschema`/`pytest` in its environment, so Python 3.11 syntax compatibility was verified locally via `python3.11 -m compileall -q src tests` (full Python 3.11 test execution runs on CI matrix after merge).

### 1. `PYTHONPATH=src pytest -v` (Python 3.14.7)

Exit code: `0`

```text
tests/test_v1_compat.py::test_v1_fixture_opens_and_behaves_identically_for_status_and_verify PASSED [ 91%]
tests/test_v1_compat.py::test_fast_plan_json_shape_exit_code_and_lightweight_execution PASSED [ 92%]
tests/test_v1_compat.py::test_standard_verify_json_shape_and_exit_codes PASSED [ 93%]
tests/test_v1_compat.py::test_adapter_sync_preserves_user_files_byte_exact_lf_and_crlf PASSED [ 94%]
tests/test_v1_compat.py::test_base_pack_separation_and_pack_agnostic_primitives PASSED [ 95%]
tests/test_workflows_e2e.py::test_feature_workflow_e2e PASSED            [ 96%]
tests/test_workflows_e2e.py::test_bugfix_workflow_e2e PASSED             [ 97%]
tests/test_workflows_e2e.py::test_reverse_engineering_workflow_e2e PASSED [ 98%]
tests/test_workflows_e2e.py::test_progressive_disclosure_and_superpowers_mit_attribution PASSED [100%]

================== 94 passed, 1 warning in 108.86s (0:01:48) ===================
```

(89 pre-existing tests + 5 new v1 compatibility tests = `94 passed`; 1 pre-existing `pytest_asyncio` `DeprecationWarning` on Python 3.14.)

### 2. `ruff check src tests/test_v1_compat.py`

Exit code: `0`

```text
All checks passed!
```

### 3. `mypy src/aek --ignore-missing-imports`

Exit code: `0`

```text
Success: no issues found in 38 source files
```

### 4. `python3.11 -m compileall -q src tests`

Exit code: `0` (clean, no output).

## Deliberately Deferred to M2

- Pack manifest YAML format, schema validation, compatibility checks, and pack registry.
- User-facing pack selection/configuration in `.aek/project.yaml`.
- Generic `aek run --workflow <pack>:<workflow> --run <id>` engine and `.aek/runs/<id>/` versioned run state.
- Role/skill resolver feeding pack-selected skills and instructions into adapters (`AGENTS.md` / `CLAUDE.md` / `.aek/skills`).
- External pack fixtures and design pack implementation.

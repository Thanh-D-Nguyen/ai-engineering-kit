# AEK M1 Fix Round Report

**Branch:** `antigravity/aek-m1-fix` (based on `main` @ `cf41610`)  
**Spec:** [`docs/reviews/M1-REVIEW.md`](docs/reviews/M1-REVIEW.md) (4 P1 + 1 P2; P3 findings left untouched per scope)  
**Environment:** Login `zsh`, framework Python `3.14.7`, `PYTHONPATH=src`

## Commits

1. `fbb1f1f` — `fix(core): decouple core config from aek.packs and engineering project schema (P1-1)`
2. `a1ccb17` — `fix(core,quality): parameterize base state/evidence I/O by path and schema (P1-2)`
3. `60d665a` — `fix(adapters): move engineering managed-block template to packs/engineering (P1-3)`
4. `1fcb8c1` — `fix(core): rebase WorkflowSpec on ordered steps and decouple progress summary (P1-4)`
5. `a8bdac7` — `test(compat): tighten base boundary scan and standalone persistence checks (P2)`
6. Final commit — `docs(m1-fix): add M1-FIX-REPORT.md`

---

## Finding Fixes & Evidence

### P1-1 — `core/config.py` decoupled from `aek.packs` and v1 project enum validation

**What changed:**
- [`src/aek/core/schemas.py`](src/aek/core/schemas.py): Added `validate_against_schema_dict(data, schema, schema_name="custom")` and delegated `validate_against_schema` to it.
- [`src/aek/core/config.py`](src/aek/core/config.py): Removed all `aek.packs` imports. Added `ConfigValidator`, `BASE_PROJECT_SCHEMA` (validates structural `.aek/project.yaml` without 3-workflow / 3-profile / engineering `policy_overrides` enums), and `validate_base_project_config`. Updated `load_project_config` (defaults omitted `default_workflows`/`default_skills` to `()`, accepts optional `validator`, `policy_resolver`, `rules_lines`), `build_default_project_config` (defaults `profile="default"`, omitted `workflows`/`skills` to `[]`, accepts `validator`), and `write_project_config` (accepts `validator`). Added optional `rules_lines: tuple[str, ...] | None = None` to `ProjectConfig`.
- [`src/aek/packs/engineering/config.py`](src/aek/packs/engineering/config.py): Added engineering config wrappers (`validate_engineering_project_config`, `load_project_config`, `build_default_project_config`, `write_project_config`) binding `WORKFLOW_NAMES`, `DEFAULT_SKILLS`, `resolve_effective_policy`, `profile="standard"`, and `validate_against_schema(data, "project")`.
- [`src/aek/cli.py`](src/aek/cli.py), [`src/aek/eval/harness.py`](src/aek/eval/harness.py), and import-only updates in 13 test files (`tests/test_adapters.py`, `tests/test_eval_harness.py`, `tests/test_gates.py`, `tests/test_hardening_regressions.py`, `tests/test_invalidation.py`, `tests/test_p2_p3_regressions.py`, `tests/test_phase05_fixtures.py`, `tests/test_post_hardening_regressions.py`, `tests/test_profiles.py`, `tests/test_r2_regressions.py`, `tests/test_routing.py`, `tests/test_security_and_packaging.py`, `tests/test_v1_compat.py`) to import engineering config helpers from `aek.packs.engineering.config`.

**Repro evidence (`P1-1_REPRO: PASS` + `test_base_pack_separation_and_pack_agnostic_primitives`):**
- With `sys.modules["aek.packs"] = None`, `load_project_config(root, policy_resolver=...)` succeeds on `.aek/project.yaml` with `profile: studio`, `workflows: [basic-design]`, `skills: [design-pack]`, and defaults omitted `workflows`/`skills` to `[]`.
- `build_default_project_config(root, workflows=["basic-design"], skills=["design-pack"])` validates cleanly with `profile == "default"` and no `SchemaValidationError`.

---

### P1-2 — Path- and schema-parameterized state & evidence I/O in Base

**What changed:**
- [`src/aek/core/state.py`](src/aek/core/state.py): Added `JsonValidator`, `validate_record_id`, `state_root`, `record_dir`, `json_record_path`, `resolve_record_id`, `load_json_state`, and `save_json_state` parameterized by `base_dir`, `path`, and optional `schema_name` / `validator`. Moved `.aek/tasks/<id>/` + `"task-state"` bindings out of Base. Updated `mark_phase_completed` error message when `route` is absent.
- [`src/aek/quality/gates.py`](src/aek/quality/gates.py): Removed `aek.core.state.task_dir` dependency and `.aek/tasks/<id>/evidence.json` + `"evidence"` bindings; added `EvidenceValidator`, `load_evidence_file`, and `save_evidence_file` parameterized by `path` and optional `schema_name` / `validator`.
- [`src/aek/packs/engineering/state.py`](src/aek/packs/engineering/state.py) & [`src/aek/packs/engineering/gates.py`](src/aek/packs/engineering/gates.py): Added v1 wrappers (`tasks_root`, `task_dir`, `task_state_path`, `resolve_task_id`, `load_task_state`, `save_task_state`, `evidence_file_path`, `load_evidence`, `save_evidence`) preserving `.aek/tasks/<id>/` containment and `"task-state"`/`"evidence"` schema validation.
- [`src/aek/cli.py`](src/aek/cli.py), [`src/aek/eval/harness.py`](src/aek/eval/harness.py), and import-only updates in `tests/test_gates.py`, `tests/test_hardening_regressions.py`, `tests/test_invalidation.py`, `tests/test_p2_p3_regressions.py`, `tests/test_post_hardening_regressions.py`, `tests/test_r2_regressions.py`, `tests/test_security_and_packaging.py`, `tests/test_v1_compat.py`.

**Repro evidence (`P1-2_REPRO: PASS` + `test_base_pack_separation_and_pack_agnostic_primitives`):**
- With `sys.modules["aek.packs"] = None`, custom state containing `StepSpec(id="render_deliverable")` and custom fields (`workflow="basic-design"`, `profile="studio"`) round-trips on disk under `.aek/runs/run-001/state.json` via `json_record_path` / `save_json_state` / `load_json_state`.
- Non-Git evidence (no `git_head`, custom `profile="studio"`, no `route_path`) round-trips on disk under `.aek/runs/run-001/evidence.json` via `save_evidence_file` / `load_evidence_file` with `aggregate_overall_status(...) == "PASS"`.
- Symlink escape under `.aek/runs` pointing outside repo root raises `ValueError("... escapes repository root ...")`.

---

### P1-3 — Engineering managed-block template moved out of `adapters/base.py`

**What changed:**
- [`src/aek/packs/engineering/rules.py`](src/aek/packs/engineering/rules.py): Added `engineering_rules_lines` holding the frozen v1 body template and `render_agents_block` delegating to Base.
- [`src/aek/packs/engineering/config.py`](src/aek/packs/engineering/config.py): `load_project_config` attaches `rules_lines=engineering_rules_lines(...)` to returned `ProjectConfig`.
- [`src/aek/adapters/base.py`](src/aek/adapters/base.py) & [`src/aek/adapters/{antigravity,claude_code,codex,copilot,generic}.py`](src/aek/adapters/): Added `RulesBlockRenderer` protocol and pack-agnostic `_default_rules_lines(config)` fallback (zero engineering workflow/tier/profile tokens). Threaded optional keyword-only `rules_lines` / `rules_renderer` through `render_agents_block`, `plan_managed_rules_file`, `prepare_managed_rules_write`, `doctor_managed_rules_file`, `Adapter` protocol, and all 5 adapter classes.

**Repro evidence (`P1-3_REPRO: PASS` + `test_v1_engineering_managed_blocks_byte_identical_across_all_adapters`):**
- With `sys.modules["aek.packs"] = None`, `render_agents_block(cfg)` renders without any of `feature`, `bugfix`, `reverse-engineering`, `FAST`, `STANDARD`, `DEEP`, and `GenericAdapter` `apply_sync` / `doctor_check` work with custom `rules_lines`.
- All 5 adapters (`antigravity`, `claude-code`, `codex`, `copilot`, `generic`) emit byte-identical v1 managed blocks for both LF and CRLF inputs.

---

### P1-4 — `core/workflows.py` rebased on ordered `steps: tuple[StepSpec, ...]`

**What changed:**
- [`src/aek/core/workflows.py`](src/aek/core/workflows.py): Rebased `WorkflowSpec` on `(name: str, steps: tuple[StepSpec, ...], primary_skill: str | None = None)`. Updated `lookup_workflow` (generic `_W`), `lookup_workflow_steps`, `lookup_workflow_step`, `select_skills_for_steps`, and `select_skills_for_workflow` to operate on ordered `steps` without route tier keys. Decoupled `summarize_workflow_progress(state, *, workflow=None, steps_key="phases")` from v1 `intent` and `route.path` keys.
- [`src/aek/packs/engineering/workflows.py`](src/aek/packs/engineering/workflows.py) & [`src/aek/packs/engineering/__init__.py`](src/aek/packs/engineering/__init__.py): Added `EngineeringWorkflowSpec` (with `semantic_criterion`, `paths`, and `.for_path(path) -> WorkflowSpec`) and engineering `summarize_workflow_progress` restoring v1 `intent` + `route.path` keys. Updated `EngineeringPack.workflows` annotation.
- [`src/aek/cli.py`](src/aek/cli.py): Imported `summarize_workflow_progress` from `aek.packs.engineering.workflows`.

**Repro evidence (`P1-4_REPRO: PASS` + `test_base_pack_separation_and_pack_agnostic_primitives`):**
- `WorkflowSpec(name="basic-design", steps=(step,))` works without `paths` or `semantic_criterion`; `lookup_workflow_steps`, `select_skills_for_workflow`, and `summarize_workflow_progress` succeed on states without `intent` or `route`.

---

### P2 — Boundary AST scan & standalone Base persistence test extended

**What changed:**
- [`tests/test_v1_compat.py`](tests/test_v1_compat.py):
  - Extended `test_base_pack_separation_and_pack_agnostic_primitives` to scan all 19 Base modules (`src/aek/core/*.py`, `src/aek/quality/*.py`, `src/aek/adapters/*.py`, including `core/config.py` and all 6 `adapters/*.py`) for `aek.packs` imports and word-boundary regex matches on all string constants (`feature`, `bugfix`, `reverse-engineering`, `FAST`, `STANDARD`, `DEEP`, `rapid`, `standard`, `regulated`, `base_commit`, `git_head`).
  - Added an end-to-end subprocess check with `sys.modules["aek.packs"] = None` exercising on-disk Base config (`build_default_project_config`, `write_project_config`, `load_project_config`, omitted defaults), single-track `WorkflowSpec` + `summarize_workflow_progress`, custom `.aek/runs/run-001/state.json` persistence + staleness + symlink escape rejection, non-Git `.aek/runs/run-001/evidence.json` persistence + `aggregate_overall_status`, and `GenericAdapter` sync/doctor without `aek.packs`.
  - Added `test_v1_engineering_managed_blocks_byte_identical_across_all_adapters` verifying LF and CRLF byte-exactness across all 5 adapters.

---

## Verification Results

1. **Full pytest suite (`zsh -l -c 'eval "$(fnm env)" 2>/dev/null || true; PYTHONPATH=src python3 -m pytest -q'`):**
   - Exit `0`: **`95 passed, 1 warning in 79.13s`** (`94` pre-existing tests preserved with import-only edits where symbols moved + `1` new 5-adapter byte-identity test in `tests/test_v1_compat.py`; 1 pre-existing `pytest_asyncio` `DeprecationWarning` on Python 3.14).
2. **Ruff (`ruff check src tests/test_v1_compat.py`):**
   - Exit `0`: **`All checks passed!`**
   - Note: `ruff check src tests` reports `Found 21 errors` (`EXIT:1`), all pre-existing `I001`/`FLY002`/`F401`/`PLW1510` lints in untouched test files and `tests/fixtures/` (down from 24 at baseline; 0 errors in `src/` or `tests/test_v1_compat.py`).
3. **Mypy (`mypy src/aek --ignore-missing-imports`):**
   - Exit `0`: **`Success: no issues found in 40 source files`**
4. **AST boundary scan across all 19 Base files (`src/aek/{core,quality,adapters}/*.py`):**
   - `Scanned 19 base files, issues=0`
5. **v1 behavioral & security parity probes:**
   - FAST routing subprocess counts: `{'plan': 12, 'verify': 53, 'cached_verify': 52}` (unchanged from baseline).
   - `.aek/tasks` symlink escape: blocked with `INIT_SYMLINK_ESCAPE_RC: 1` (`Error: Path escapes repository root ... via symlink or traversal: '.aek/tasks'`).
   - `output_tail` secret redaction: `OUTPUT_TAIL: Authorization: Bearer [REDACTED]` (`OUTPUT_TAIL_REDACTION: PASS`).

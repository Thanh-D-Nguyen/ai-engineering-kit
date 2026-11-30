# Phase 2 Report — AI Engineering Kit (AEK) Vertical Slice

- **Branch:** `antigravity/aek-phase02`
- **Date:** 2026-11-24
- **Scope:** Working end-to-end Phase 2 vertical slice (`aek` Python package, Engineering Harness, Quality Harness, Antigravity + Generic adapters, 3 bundled Agent Skills, pytest suite, and real `agy` adapter check).

---

## 1. What Was Built

Implemented the Phase 2 architecture from [`docs/architecture.md`](docs/architecture.md) and [`contracts/`](contracts/) without adding speculative abstractions:

- **Installable Python Package (`pyproject.toml`, `src/aek/`):**
  - `pyproject.toml`: `setuptools.build_meta`, Python `>=3.11`, runtime dependencies `PyYAML>=6.0` and `jsonschema>=4.18`, console script `aek = "aek.cli:main"`, editable install verified (`aek --help` and `python3 -m aek --help`).
  - `src/aek/assets/schemas/`: verbatim copies of all 4 Draft 2020-12 schemas from `contracts/*.schema.json`.
  - `src/aek/assets/profiles/`: `rapid.yaml`, `standard.yaml`, `regulated.yaml`.
  - `src/aek/assets/skills/`: 3 portable Agent Skills (`aek-feature`, `aek-bugfix`, `aek-reverse-engineering`) conforming to `agentskills.io` frontmatter (`name`, `description`, `license`, `metadata`).
- **Engineering Harness (`src/aek/core/`):**
  - `config.py`, `profiles.py`, `schemas.py`: `.aek/project.yaml` creation/loading, 3-layer precedence, Draft 2020-12 schema validation (`SchemaValidationError`), light check auto-detection (Python/Node/Go/Rust), and `.aek/.gitignore` (`tasks/`) management when `commit_evidence` is `false`.
  - `context.py`: 1-method `ContextProvider` `Protocol` and `GitFilesystemContextProvider` returning bounded file pointers only (`target_files`, git modified/untracked files excluding `.git/`, `.aek/`, and Python tool caches, sibling tests, top-level manifests).
  - `router.py`: independent complexity (`low`|`medium`|`high`) × governance risk (`low`|`medium`|`high`) classification -> `FAST` (`inspect -> modify -> verify`), `STANDARD` (`understand -> analyze -> plan -> implement -> verify`), `DEEP` (`discover -> research -> analyze -> design -> assess -> implement -> validate`), profile `min_path_for_code` floor, escalation-only `--path` override, and selective single-skill selection (`aek-<intent>`).
  - `state.py` & `glob.py`: cross-platform POSIX glob matcher, `.aek/tasks/<id>/state.json` persistence, live SHA-256 `inputs_fingerprint` staleness evaluation, and mid-task git-diff scope/sensitive-path escalation preserving completed phases.
- **Quality Harness (`src/aek/quality/`):**
  - `runner.py`: cross-platform `subprocess.run` execution capturing `exit_code`, `duration_ms`, UTC `executed_at`, and bounded `output_tail` (<=4,096 bytes).
  - `gates.py`: `inputs_fingerprint` check caching (`cached: true` only when live SHA-256 matches), live staleness recomputation (`evaluate_evidence_staleness`), ordered deterministic/semantic/human gate aggregation (`aggregate_overall_status`), and fail-closed exit codes (`0` only on `PASS`, `1` on `FAIL`, `2` on `PARTIAL` or `NOT_RUN`).
- **Adapters (`src/aek/adapters/`):**
  - `base.py`: `Adapter` `Protocol`, `CapabilityMatrix`, and conflict-safe `AGENTS.md` marker merging (`<!-- aek:begin -->` … `<!-- aek:end -->`, enforced <=1,500 bytes; aborts on malformed markers).
  - `antigravity.py`: stages bundled skills to `~/.aek/skills/`, merges `{"path": "~/.aek/skills", "include_only": [...]}` into `.agents/skills.json`, preserves user entries/`inherits`, and supports clean `aek sync --remove`.
  - `generic.py`: `AGENTS.md`-only fallback adapter (`UNVERIFIED`, skills/hooks `unsupported`).
- **CLI & Thin Eval (`src/aek/cli.py`, `src/aek/eval/validate.py`):**
  - Commands: `init`, `sync` (`--dry-run`, `--remove`), `doctor` (`--json`), `plan`, `verify`, `status`, `eval` (`--validate <file>`).

### Architecture / Contract Notes (Smaller Interpretation Applied)
1. **`aek init` invokes adapter `sync` by default** (opt-out via `--no-sync`) so running `aek init` once performs idempotent project initialization + Antigravity projection in one step, while `aek sync` remains the explicit re-sync / `--dry-run` / `--remove` command.
2. **Phase 1 array length keywords:** [`contracts/task-state.schema.json`](contracts/task-state.schema.json#L141) (`phases`) and [`contracts/eval-run.schema.json`](contracts/eval-run.schema.json#L57) (`trials`) use `"minLength": 1` instead of `"minItems": 1` (a JSON Schema Draft 2020-12 no-op on arrays). Left `contracts/` untouched per Phase 2 scope; noted for Gate R1/Phase 3 cleanup.

---

## 2. Real Test Output Summary

Command executed after the final code edit (`src/aek/adapters/antigravity.py`):

```text
$ pytest -v
============================= test session starts ==============================
platform darwin -- Python 3.14.7, pytest-8.4.2, pluggy-1.6.0 -- /Library/Frameworks/Python.framework/Versions/3.14/bin/python3
cachedir: .pytest_cache
rootdir: /Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase02
configfile: pyproject.toml
testpaths: tests
plugins: asyncio-0.26.0, anyio-4.15.1
asyncio: mode=Mode.STRICT, asyncio_default_fixture_loop_scope=None, asyncio_default_test_loop_scope=function
collecting ... 
collected 18 items                                                             

tests/test_adapters.py::test_agents_block_budget_preserves_user_content_and_is_idempotent PASSED [  5%]
tests/test_adapters.py::test_malformed_markers_and_bad_json_fail_without_mutation PASSED [ 11%]
tests/test_e2e_vertical_slice.py::test_end_to_end_vertical_slice PASSED  [ 16%]
tests/test_gates.py::test_fail_closed_aggregation_matrix PASSED          [ 22%]
tests/test_gates.py::test_regulated_missing_required_kind_blocks_pass_until_not_applicable PASSED [ 27%]
tests/test_gates.py::test_zero_checks_on_code_cannot_pass PASSED         [ 33%]
tests/test_gates.py::test_human_decision_requires_rationale_and_approver PASSED [ 38%]
tests/test_invalidation.py::test_editing_planned_target_invalidates_verify_not_understand_or_plan PASSED [ 44%]
tests/test_routing.py::test_fast_path_for_small_low_risk_task PASSED     [ 50%]
tests/test_routing.py::test_independent_governance_elevates_small_sensitive_edit_to_deep PASSED [ 55%]
tests/test_routing.py::test_breaking_change_routes_standard_and_large_count_routes_deep PASSED [ 61%]
tests/test_routing.py::test_regulated_profile_floor_and_non_code_exception PASSED [ 66%]
tests/test_routing.py::test_cli_path_override_allows_escalation_and_blocks_downgrade PASSED [ 72%]
tests/test_routing.py::test_mid_task_git_escalation_preserves_completed_phases PASSED [ 77%]
tests/test_schemas.py::test_bundled_schemas_match_contracts PASSED       [ 83%]
tests/test_schemas.py::test_project_schema_rejects_unimplemented_adapter PASSED [ 88%]
tests/test_schemas.py::test_evidence_schema_rejects_partial_deterministic_state PASSED [ 94%]
tests/test_schemas.py::test_thin_eval_validate_command PASSED            [100%]

======================== 18 passed, 1 warning in 7.99s =========================
```

---

## 3. Antigravity Adapter Verification Evidence

Tested in an isolated temporary Git repository (`/tmp/aek-agy-verify`, deleted after verification) using `aek init --profile rapid`, `aek doctor`, and live non-interactive Antigravity CLI sessions (`agy --mode plan --print-timeout ... -p ...`).

### What Was Verified (`PASS`)
1. **Generated file formats match [`docs/research.md`](docs/research.md) & builtin `agy-customizations` docs:**
   - `AGENTS.md`: `<!-- aek:begin -->` … `<!-- aek:end -->` managed block measured **680 bytes** (`<= 1,500` byte cap).
   - `.agents/skills.json`: `{"entries": [{"path": "~/.aek/skills", "include_only": ["aek-feature", "aek-bugfix", "aek-reverse-engineering"]}]}`.
   - `~/.aek/skills/{aek-feature,aek-bugfix,aek-reverse-engineering}/SKILL.md` staged cleanly; `aek doctor` exited `0`.
2. **Live `agy` `AGENTS.md` injection (`PASS`):**
   - Running `agy --mode plan --print-timeout 90s -p "..."` inside `/tmp/aek-agy-verify` quoted the exact `rapid` profile, `aek-agy-verify` project name, and verification rule from the injected `AGENTS.md` block.
3. **Live `agy` `SKILL.md` & `include_only` parsing (`PASS` when workspace-relative):**
   - With `{"entries": [{"path": "tools/skills", "include_only": ["aek-feature"]}]}` inside `/tmp/aek-agy-verify`, `agy` listed `aek-feature` in `Available skills` and excluded `aek-bugfix`.

### What Failed or Was Not Verified (`FAIL` / `NOT_RUN`)
1. **Live `agy` external-path resolution in workspace `.agents/skills.json` (`FAIL` — runtime workspace containment):**
   - In live `agy --mode plan` runs inside `/tmp/aek-agy-verify`, workspace `.agents/skills.json` did **not** surface any `aek-*` skill for:
     - `{"entries": [{"path": "~/.aek/skills", "include_only": [...]}]}` -> `NONE`
     - `{"entries": [{"path": "/Users/thanhnguyen/.aek/skills", "include_only": [...]}]}` -> `NONE`
     - `{"entries": [{"path": "~/.aek/skills"}]}` -> `NONE`
     - `{"entries": [{"path": "/Users/thanhnguyen/.aek/skills"}]}` -> `NONE`
     - Symlink `.agents/skills/aek-bugfix -> ~/.aek/skills/aek-bugfix` -> `NONE`
   - Per `AGENTS.md` rule 3 ("never claim an unverified integration"), `AntigravityAdapter.capabilities()` reports `rules="supported"`, `skills="partial"`, `hooks="unsupported"`, and `verification_status="UNVERIFIED"`.
   - **Gate R1 / ADR-0005 follow-up:** Live `agy` appears to restrict workspace `.agents/skills.json` entries and symlinks to paths contained inside the workspace root. Candidate fixes for Phase 3/R1: (a) project selected skills into a gitignored `.aek/skills/` directory inside the repo pointed to by workspace-relative `.agents/skills.json`, or (b) opt-in staging into Antigravity's global `~/.gemini/config/skills.json` / `~/.agents/skills/`.
2. **Untested environments (`NOT_RUN`):**
   - `GenericAdapter` live usage with another agent CLI (`NOT_RUN`, marked `UNVERIFIED`).
   - Windows/Linux native execution (`NOT_RUN`; tested on macOS Darwin with Python 3.14.7 only).
   - Phase 4 comparative A/B effectiveness (`NOT_RUN`).

---

## 4. Known Limitations

1. **Antigravity workspace-relative path constraint:** See Section 3 above — `aek sync` writes `~/.aek/skills` in `.agents/skills.json` exactly per ADR-0005 / `docs/research.md`, which live `agy` CLI did not resolve outside the workspace root.
2. **Auto-detected `pytest -q` and `sys.path`:** `detect_project_checks()` emits `"pytest -q"` for Python repos; repos whose layout is not an installed editable package or lacks `[tool.pytest.ini_options] pythonpath = ["."]` / `tests/__init__.py` will need `command: "python3 -m pytest -q"` in `.aek/project.yaml`.
3. **Interactive/non-code edge cases:** Only Python pytest fixture execution was exercised end-to-end; Node/Go/Rust check auto-detection was written conservatively by inspection and not executed against live Node/Go/Rust fixtures in Phase 2 (Phase 5 covers multi-stack fixtures).

---

## 5. Deliberately Not Built (Scope Discipline)

- **No Phase 3 adapters (`claude-code`, `codex`, `copilot`):** Excluded from `adapters/` and `project.schema.json` v1.0 enum.
- **No Phase 4 full A/B eval harness:** `aek eval` only supports `--validate <file>` against `contracts/eval-run.schema.json`; isolated git worktree trial execution and comparative reporting remain Phase 4.
- **No `.agents/hooks.json`:** Deferred per ADR-0005 until Phase 4 evals test whether a stop-hook improves outcomes.
- **No extra workflows, skills, dashboard, daemon, or workflow DSL:** Strictly the 3 MVP skills (`aek-feature`, `aek-bugfix`, `aek-reverse-engineering`) and fixed Python routing sequences (`FAST`, `STANDARD`, `DEEP`).

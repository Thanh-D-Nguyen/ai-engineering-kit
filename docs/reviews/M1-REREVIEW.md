# AEK M1 Re-Review Verdict

**Overall Verdict:** `PASS (pending CI green on 87b4ff7c236f45876d5059b2436409d75f8fcab2)`

- **Reviewed commit:** `87b4ff7` (`87b4ff7c236f45876d5059b2436409d75f8fcab2`, branch `carbon/aek-m1-rereview` matching `antigravity/aek-m1-fix`, diff base `main` @ `cf41610`)
- **Spec under re-review:** `docs/reviews/M1-REVIEW.md` (`4 P1`, `1 P2`; `2 P3` out of scope)
- **CI gate handoff:** GitHub Actions CI run URL: `<PENDING — coordinator must push/trigger CI on 87b4ff7c236f45876d5059b2436409d75f8fcab2, verify all 6 OS × Python matrix jobs green, attach the CI run URL here, and confirm final PASS>`
- **Environment:** Login `zsh -l -c 'eval "$(fnm env)" 2>/dev/null || true; ...'`, framework Python `3.14.7`, `PYTHONPATH=src`
- **Protocol note:** All source/AST inspections, standalone `sys.modules["aek.packs"] = None` repros, `cf41610` cross-tree diffs, scratch-copy mutation checks, and parity/security probes were executed independently in `/tmp` before reading `M1-FIX-REPORT.md`.

---

## Per-Finding Verdicts

### P1-1 — `core/config.py` upward `aek.packs` dependency & v1 `project.schema.json` lock — **PASS**

- **Code verification:**
  - `src/aek/core/config.py` contains zero `aek.packs` imports (`ast.Import` / `ast.ImportFrom` and raw text verified).
  - `BASE_PROJECT_SCHEMA` and `validate_base_project_config` validate structural `.aek/project.yaml` rules without locking `profile`, `workflows`, `policy_overrides`, `check_waiver.waived_keys`, `checks[].kind`, or `not_applicable_kinds` to engineering enums.
  - `load_project_config` resolves omitted `default_workflows` and `default_skills` to `()` (`src/aek/core/config.py:234-235`), yielding `workflows == []` and `skills == []` when omitted from `.aek/project.yaml` without importing `aek.packs`. `build_default_project_config` defaults `profile="default"` and `workflows=[]` / `skills=[]`.
  - Engineering defaults (`profile="standard"`, `WORKFLOW_NAMES`, `DEFAULT_SKILLS`, `resolve_effective_policy`, `engineering_rules_lines`) and v1 `project.schema.json` validation live in `src/aek/packs/engineering/config.py`.
- **Independent repro evidence:**
  - Command: `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; PYTHONPATH=src python3 /tmp/aek_m1_rereview_p1_checks.py'`
  - Observed output: `[PASS] P1-1 verified`
    - Fresh subprocess with `sys.modules["aek.packs"] = None` and `sys.modules["aek.packs.engineering"] = None`:
      - `build_default_project_config(root / "d1", workflows=["basic-design"], skills=["design-pack"])` succeeded with `profile == "default"`, `workflows == ["basic-design"]`, `skills == ["design-pack"]`.
      - `build_default_project_config(..., profile="studio", workflows=["basic-design"], skills=["design-pack"])` with custom `policy_overrides` (`{"min_tier": "HIGH", "strict_tokens": True}`), custom `check_waiver` (`waived_keys: ["strict_tokens"]`), custom check `kind: "visual-qa"`, and `not_applicable_kinds: ["a11y-contrast"]` round-tripped through `write_project_config` + `load_project_config(studio_root, policy_resolver=...)` with zero errors.
      - Minimal `.aek/project.yaml` omitting `workflows` and `skills` loaded with `cfg.workflows == []` and `cfg.skills == []` when `default_workflows`/`default_skills` were omitted, and `["basic-design"]` / `["design-pack"]` when tuple defaults were supplied.
    - Separate check on `aek.packs.engineering.config.build_default_project_config` confirmed v1 `SchemaValidationError` is still raised on `profile="studio", workflows=["basic-design"]`.

---

### P1-2 — Base state & evidence I/O path and schema parameterization — **PASS**

- **Code verification:**
  - `src/aek/core/state.py` exposes path- and schema-parameterized primitives (`state_root`, `record_dir`, `json_record_path`, `resolve_record_id`, `load_json_state`, `save_json_state`) accepting `base_dir`, `path`, `schema_name=None`, and `validator=None`. `load_task_state`, `save_task_state`, `tasks_root`, `task_dir`, `task_state_path`, and `resolve_task_id` are removed from `core/state.py` and exist solely in `src/aek/packs/engineering/state.py`.
  - `src/aek/quality/gates.py` exposes `load_evidence_file` and `save_evidence_file` parameterized by `path`, `schema_name=None`, and `validator=None`. `evidence_file_path`, `load_evidence`, and `save_evidence` are removed from `quality/gates.py` and exist solely in `src/aek/packs/engineering/gates.py`.
- **Independent repro evidence:**
  - Command: `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; PYTHONPATH=src python3 /tmp/aek_m1_rereview_p1_checks.py'`
  - Observed output: `[PASS] P1-2 verified`
    - Confirmed via `hasattr` checks that none of the v1 `.aek/tasks` or `"task-state"`/`"evidence"` wrappers remain on `aek.core.state` or `aek.quality.gates`.
    - With `sys.modules["aek.packs"] = None`:
      - Custom state (`run_id="run-001"`, `workflow="basic-design"`, `profile="studio"`, `route={"tier": "SINGLE_TRACK"}`, steps `render_deliverable` and `critique_layout`, no `task_id`/`base_commit`/`intent`) round-tripped on disk at `.aek/runs/run-001/state.json` via `json_record_path`, `save_json_state`, `resolve_record_id(root, base_dir=".aek/runs")`, and `load_json_state` with an injected Draft 2020-12 `CUSTOM_STATE_SCHEMA` validator.
      - Non-Git evidence (no `git_head`, no `working_tree_dirty`, no `route_path`, `profile="studio"`, check `kind="visual-qa"`) round-tripped on disk at `.aek/runs/run-001/evidence.json` via `save_evidence_file` and `load_evidence_file` with `aggregate_overall_status(...) == "PASS"`.
      - Containment preserved on Base helpers: `.aek/runs` symlinked outside repo raised `ValueError("... escapes repository root ...")`, and `.aek/runs/escaped-run` symlinked to another in-repo directory raised `ValueError("Record directory escapes .aek/runs: 'escaped-run'")`.
      - Engineering wrappers (`aek.packs.engineering.state.save_task_state` and `aek.packs.engineering.gates.save_evidence`) continued to bind `.aek/tasks/<id>/` and reject custom payloads via `SchemaValidationError`.

---

### P1-3 — Engineering managed-block template moved to `packs/engineering` & 5-adapter byte-identity vs `cf41610` — **PASS**

- **Code verification:**
  - `src/aek/adapters/base.py` contains zero engineering workflow/tier/profile strings; `_default_rules_lines(config)` renders generic configured workflows/skills and verification text, while `render_agents_block`, `plan_managed_rules_file`, `prepare_managed_rules_write`, `doctor_managed_rules_file`, and all 5 concrete adapters (`antigravity`, `claude-code`, `codex`, `copilot`, `generic`) accept optional `rules_lines` / `rules_renderer` (falling back to `config.rules_lines`).
  - Frozen v1 managed-block text lives in `src/aek/packs/engineering/rules.py` (`engineering_rules_lines`, `render_agents_block`) and is attached by `src/aek/packs/engineering/config.py:load_project_config`.
- **Independent repro & cross-tree byte-diff evidence (not relying on frozen test string):**
  - Commands:
    - `git archive --format=tar -o /tmp/aek_m1_rereview_cf41610.tar cf41610` (unpacked to `/tmp/aek_m1_rereview_cf41610`)
    - `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; PYTHONPATH=src python3 /tmp/aek_m1_rereview_p1_checks.py'`
  - Observed output:
    - `[PASS] P1-3 verified: 324 generated files across 5 adapters x 3 profiles x 3 EOL modes are 100% byte-identical to cf41610`
    - With `sys.modules["aek.packs"] = None`, all 5 adapters (`antigravity`, `claude-code`, `codex`, `copilot`, `generic`) ran `apply_sync` and `doctor_check` on a `profile="studio"`, `workflows=["basic-design"]` project with zero engineering tokens (`feature`, `bugfix`, `reverse-engineering`, `FAST`, `STANDARD`, `DEEP`) in `AGENTS.md`, `CLAUDE.md`, or `.github/copilot-instructions.md`.
    - Generated full `aek init` trees independently under `PYTHONPATH=/tmp/aek_m1_rereview_cf41610/src` (`main` @ `cf41610`) and `PYTHONPATH=src` (`87b4ff7`) across all `5` adapters × `3` profiles (`rapid`, `standard`, `regulated`) × `3` file states (clean repo, existing `LF` user header, existing `CRLF` user header) and SHA-256 diffed all `324` generated files (`AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `.agents/skills.json`, `.aek/project.yaml`, `.aek/.gitignore`, and staged `SKILL.md` files): `0` mismatches.

---

### P1-4 — `WorkflowSpec` rebased on ordered `steps: tuple[StepSpec, ...]` & progress summary decoupled — **PASS**

- **Code verification:**
  - `src/aek/core/workflows.py` defines `WorkflowSpec(name: str, steps: tuple[StepSpec, ...], primary_skill: str | None = None)`. `paths` and `semantic_criterion` are removed from Base `WorkflowSpec` and moved to `EngineeringWorkflowSpec` in `src/aek/packs/engineering/workflows.py` (with `.for_path(path) -> WorkflowSpec`).
  - `lookup_workflow_steps`, `lookup_workflow_step`, `select_skills_for_steps`, `select_skills_for_workflow`, and `summarize_workflow_progress(state, *, workflow=None, steps_key="phases")` take no `path` route parameter and do not read `state["intent"]` or `state["route"]["path"]`.
- **Independent repro evidence:**
  - Command: `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; PYTHONPATH=src python3 /tmp/aek_m1_rereview_p1_checks.py'`
  - Observed output: `[PASS] P1-4 verified`
    - Verified `dataclasses.fields(WorkflowSpec)` is `["name", "steps", "primary_skill"]` and `inspect.signature` of all Base workflow helpers excludes `path`.
    - With `sys.modules["aek.packs"] = None`, single-track `WorkflowSpec(name="basic-design", steps=(...))` validated `lookup_workflow_steps`, `lookup_workflow_step`, `select_skills_for_workflow`, and `summarize_workflow_progress` on states lacking both `"intent"` and `"route"` (tested with default `"phases"` and custom `steps_key="steps"`), with `"path" not in summary`.

---

### P2 — Strengthened Base/pack boundary test & adversarial mutation verification — **PASS**

- **Code verification (`tests/test_v1_compat.py:327-620`):**
  - Scans all `19` `.py` files across `src/aek/core/*.py`, `src/aek/quality/*.py`, and `src/aek/adapters/*.py` (explicitly asserting inclusion of `src/aek/core/config.py` and all `adapters/*.py` modules).
  - Enforces AST `Import`/`ImportFrom` checks against `aek.packs*` and word-boundary regexes over all string constants (`feature`, `bugfix`, `reverse-engineering`, `FAST`, `STANDARD`, `DEEP`, `rapid`, `standard`, `regulated`, `base_commit`, `git_head` — including f-string literal segments via `ast.walk`).
  - Runs a child Python interpreter with `sys.modules["aek.packs"] = None` exercising Base config, omitted defaults, single-track `WorkflowSpec`, `.aek/runs/run-001/state.json` persistence/invalidation/symlink-escape rejection, non-Git `.aek/runs/run-001/evidence.json` persistence, and adapter sync/doctor on disk.
- **Adversarial mutation evidence (scratch copy in `/tmp`):**
  - Command: `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; PYTHONPATH=src python3 /tmp/aek_m1_rereview_p2_mutations.py'`
  - Observed output:
    - `[OK] Real Base AST & raw text audit clean across all 19 files` (additionally verified zero relative imports or `from aek import packs` across all 19 Base files)
    - `[OK] Unmutated scratch copy passed: 1 passed, 5 deselected, 1 warning in 0.56s`
    - `[CAUGHT] Mutant 1: hidden dead-branch 'from aek.packs import get_default_pack' in core/config.py -> rc=1 ('imports from aek.packs')`
    - `[CAUGHT] Mutant 2: hidden 'import aek.packs.engineering' in adapters/codex.py -> rc=1 ('imports aek.packs.engineering')`
    - `[CAUGHT] Mutant 3: compound engineering CLI string in adapters/base.py -> rc=1 ('hardcodes pack/git token')`
    - `[CAUGHT] Mutant 4: default parameter value profile='standard' in core/config.py -> rc=1 ("hardcodes pack/git token 'standard'")`
    - `[CAUGHT] Mutant 5: f-string & comment-adjacent git/profile token in adapters/copilot.py -> rc=1 ('hardcodes pack/git token')`
    - `[CAUGHT] Mutant 6: hardcoded v1 'task-state' schema in core/state.py save_json_state (no forbidden AST token) -> rc=1 ('Standalone Base subprocess failed')`
    - `[CAUGHT] Mutant 7: executed 'from aek import packs' in core/config.py load_project_config -> rc=1 ('Standalone Base subprocess failed')`
    - `[PASS] All 7 adversarial mutations caught and baseline restored cleanly`
  - *Non-blocking note for M2:* `base_files` currently uses `.glob("*.py")` (covering all 19 flat modules in `core/`, `quality/`, `adapters/`) and `node.module.startswith("aek.packs")` on `ast.ImportFrom`; switching to `.rglob("*.py")` and also checking `node.module == "aek" and alias.name == "packs"` / `node.level > 0` will harden the static scan if M2 adds nested subpackages or dead-branch parent imports.

---

## v1 Preservation Verdict — **PASS**

- **Full test suite:**
  - Command: `zsh -l -c 'eval "$(fnm env)" 2>/dev/null || true; PYTHONPATH=src python3 -m pytest -q'`
  - Observed output: `95 passed, 1 warning in 80.00s (0:01:19)` (`94` preserved tests + `1` new `test_v1_engineering_managed_blocks_byte_identical_across_all_adapters`, `0` failed; single pre-existing `pytest_asyncio` `DeprecationWarning` on Python 3.14).
- **Test diff audit vs `cf41610` (`git diff cf41610 -- tests/` + recursive AST comparison):**
  - Command: `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; PYTHONPATH=src python3 /tmp/aek_m1_rereview_test_diff_audit.py'`
  - Observed output:
    - `13` modified test files; test function count `107 -> 108` (`0` deleted, `0` weakened).
    - All `12` modified pre-existing test files outside `tests/test_v1_compat.py` (`test_adapters.py`, `test_eval_harness.py` incl. inline import at line 215, `test_gates.py`, `test_hardening_regressions.py`, `test_invalidation.py`, `test_p2_p3_regressions.py`, `test_phase05_fixtures.py`, `test_post_hardening_regressions.py`, `test_profiles.py`, `test_r2_regressions.py`, `test_routing.py`, `test_security_and_packaging.py`) are **100% AST-identical** to `cf41610` once `ast.Import`/`ast.ImportFrom` nodes are stripped recursively.
    - In `tests/test_v1_compat.py`, the 4 v1 preservation tests are **100% AST-identical** to `cf41610`, `test_base_pack_separation_and_pack_agnostic_primitives` is strictly strengthened, and `test_v1_engineering_managed_blocks_byte_identical_across_all_adapters` is newly added.
- **Lint (`ruff`) & explicit judgment on pre-existing `tests/` lint debt:**
  - Command: `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; python3 -m ruff check src'` → exit `0` (`All checks passed!`). `python3 -m ruff check tests/test_v1_compat.py` → exit `0` (`All checks passed!`).
  - `python3 -m ruff check src tests` reports `21` errors, all in `tests/` (`0` in `src/`), compared to `24` errors in `tests/` on baseline `cf41610`. Rule-multiset diff confirms the fix lane introduced **`0` new errors** and eliminated **`3` `I001` import-sort errors** (`tests/test_gates.py`, `tests/test_invalidation.py`, `tests/test_routing.py`), while leaving `tests/test_p2_p3_regressions.py`'s pre-existing `F401` (unused `evidence_file_path`) intact to preserve strictly mechanical import-only edits.
  - **Judgment:** Pre-existing `tests/` lint debt **does NOT block PASS**. CI (`.github/workflows/ci.yml:23`) gates on `python -m ruff check src` (clean), `M1-REVIEW.md` gated on `ruff check src tests/test_v1_compat.py` (clean), and cleaning untouched test fixtures/files in this branch would have violated the import-only test diff constraint.
- **Typecheck (`mypy`):**
  - Command: `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; python3 -m mypy src/aek --ignore-missing-imports'`
  - Observed output: `Success: no issues found in 40 source files` (exit `0`).
- **Live parity & security probes (`cf41610` vs `87b4ff7`):**
  - Command: `zsh -l -c 'eval "$(fnm env 2>/dev/null)" || true; PYTHONPATH=src python3 /tmp/aek_m1_rereview_parity_probes.py'`
  - Observed output (`cf41610` and `87b4ff7` matched identically on every field):
    - Subprocess counts: `init=0`, `FAST plan=12`, uncached `verify=52`, cached `verify=50` (`verify1_cached=False`, `verify2_cached=True`).
    - `sensitive_paths` escalation: modifying `src/auth/token.py` escalated `FAST -> DEEP` (`esc_route="DEEP"`, `esc_hum_ids=["sensitive_path"]`, `esc_status="PARTIAL"`, `rc=2`).
    - `.aek/tasks` symlink escape containment: `.aek/tasks -> outside` blocked `aek plan` with `rc=1` (`Path escapes repository root ... via symlink or traversal`).
    - `output_tail` secret redaction: OpenAI (`sk-...`), GitHub (`ghp_...`), and AWS (`AKIA...`) tokens redacted identically (`OPENAI_API_KEY=[REDACTED]] token=[REDACTED]] aws=[REDACTED]`).
- **Out-of-scope P3 status note:**
  - P3-1 (`src/aek/core/context.py:50-58`) and P3-2 (`POLICY_PATH_ORDER`, `DEFAULT_WORKFLOWS`, `get_engineering_pack`, `EngineeringPack` fields) were left untouched per scope, aside from P1-4's required type/signature updates in `src/aek/packs/engineering/__init__.py` (`workflows: Mapping[str, EngineeringWorkflowSpec]`) and `src/aek/packs/engineering/workflows.py` (`get_workflow_step`), plus `get_default_pack` (`src/aek/packs/__init__.py`) no longer being imported by `core/config.py` after P1-1.

# AEK M4c-ENG Report — `engineering:test-from-design` Workflow (T1–T6)

- **Worktree:** `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-m4c-eng`
- **Branch:** `agy/aek-m4c-eng` (checked-out base `dcace0f`, which is `main` 1 `docs(state)` commit ahead of `ebdb18f`)
- **Code commits:** `88564e6` (workflow + skill), `4c94660` (E2E tests)
- **Diff summary (code + skill + tests vs `dcace0f`):** `3 files changed, 831 insertions(+)` (`src/aek/packs/engineering/test_from_design.py` 603 lines, `src/aek/packs/engineering/skills/aek-test-from-design/SKILL.md` 44 lines, `tests/test_m4c_test_from_design.py` 184 lines) — within the `~800 lines / 15 files` budget (`4` files total including this report; `0` existing files modified).

## Design Decisions & Rationale

1. **Placement in `src/aek/packs/engineering/test_from_design.py` (`pack_id="engineering"`):**
   - `src/aek/core/packs.py` (frozen Base) binds `_EngineeringRunHandlers` whenever `manifest.id == "aek-engineering"`, causing `pack.handlers.get(...)` in `aek.core.runs._preflight` to raise `ValueError("aek-engineering workflows run via 'aek plan' and 'aek verify'.")`. In addition, `tests/test_packs_loader.py:119` freezes `aek-engineering`'s workflow list to `["feature", "bugfix", "reverse-engineering"]`.
   - `test_from_design.py` therefore mirrors `engineering/workflows.py` and `manifest_exports.py` (`TEST_FROM_DESIGN`, `WORKFLOWS`, `get_workflow`, `RULES_LINES`, `HANDLERS`) and provides `build_test_from_design_pack(...) -> ResolvedPack` with `PackManifest(id="engineering", root=ENGINEERING_DIR, skills={"aek-test-from-design": SKILL_PATH}, ...)`. This matches the plan's `engineering:test-from-design` identifier (§6.3), passes `runs._preflight` skill/path containment inside `src/aek/packs/engineering/`, and leaves `src/aek/core/` and existing v1 tests untouched.
2. **Invoking `trace_check` in T5 without `aek.core` importing pack code:**
   - `aek.core.runs` remains pack-agnostic: it dispatches `pack.handlers["t5-trace-check"](StepContext)` and checks `StepResult(gates={"deterministic": ..., "trace": ...})` against `quality_gates=("deterministic", "trace")`.
   - Inside `test_from_design.py` (pack layer), `_resolve_trace_script` resolves an explicit `trace_check_script` path (pointed at `~/Documents/Projects/kiokoto-design/design-pack/tools/trace_check.py` in local pilot E2E), `AEK_TRACE_CHECK_SCRIPT`, or an enabled `design` pack's `tools/trace_check.py` declared in `.aek/project.yaml`, and falls back to `test_from_design.py`'s own compatible CLI entry point when running standalone (e.g. GitHub Actions CI without a `kiokoto-design` checkout). T5 executes the resolved script via `aek.quality.runner.run_deterministic_check`, then augments findings with Python AST `expected = ...` literal parity (`TRACE-4`, D4) and `# aek-status: stale` markers (`TRACE-3`, D3).
3. **T1 `NOT_READY` validation (D5):**
   - Validates `test-handoff.json` against the Draft 2020-12 `test-handoff` schema, resolves the referenced `test-design` file in the project root, verifies `artifact_set_sha256` against the live file SHA-256, checks `approval_ref` validity (rejecting revoked/expired prefixes, non-`approve` decisions, unauthenticated `verified_by` sources, mismatched `expected_approval_ref`, or invalidated local upstream `.aek/runs/<id>/state.json` approvals), and cross-checks candidate cases against `test-design`. Any `ERROR` records `status: "NOT_READY"` / `gates["handoff"] = "NOT_READY"` and halts at T1 before T2 runs.
4. **T2 non-overwrite & content-based invalidation across T3–T6:**
   - T2 declares `t2-skeletons.json` as its step output and writes `tests/test_from_design_generated.py` only when absent or byte-identical to T2's prior `generated_skeleton_sha256`; user/agent edits are preserved and drifted cases are listed in `stale_cases`. Because `tests/test_from_design_generated.py` is declared in `inputs` of T3–T6, editing generated tests invalidates and re-runs T3–T6 on `execute_run` resume without T2 overwriting the edits.
5. **T3/T4/T6 execution, JUnit aggregation, and evidence placement:**
   - T3 runs `pytest --junitxml=t3-junit.xml` through `execute_deterministic_check_entry` (`quality/gates` -> `quality/runner`).
   - T4 maps `CASE:<case-id>` tags to enclosing/following `def test_*` AST spans and JUnit `<testcase>` outcomes, writing `{results: [{tag, result, run_id}]}` (`STALE` when `# aek-status: stale` is present).
   - Because `aek.core.runs._artifact` forbids `StepResult` paths under `.aek/runs/`, T6 writes `evidence/results.json` and `evidence/trace-matrix-input.json` (tracked in `StepResult.outputs_fingerprint` and `.aek/runs/<run_id>/t6-write-evidence.evidence.json`) and also mirrors both files into `.aek/runs/<run_id>/evidence/` via `save_evidence_file`.
6. **Pilot handoff CI portability:**
   - `tests/test_m4c_test_from_design.py` copies the read-only `kanji-card-grid.test-handoff.json` + `kanji-card-grid.test-design.json` from `~/Documents/Projects/kiokoto-design/design-pack/examples/` (and runs `design-pack/tools/trace_check.py`) whenever present locally, and also exercises a deterministic fallback builder so standalone AEK CI runners execute all 8 tests without skips.

## Actual Pilot E2E Run Output (`pilot-kanji-m4c`)

Driven on a temp project dir from read-only `~/Documents/Projects/kiokoto-design/design-pack/examples/kanji-card-grid.test-handoff.json` + `design-pack/tools/trace_check.py`:

```json
{
  "run_id": "pilot-kanji-m4c",
  "pack_id": "engineering",
  "workflow": "test-from-design",
  "status": "completed",
  "steps": [
    {"id": "t1-validate-handoff", "status": "completed", "exit_code": 0, "outputs": ["t1-handoff-validation.json"]},
    {"id": "t2-generate-skeletons", "status": "completed", "exit_code": 0, "outputs": ["t2-skeletons.json"]},
    {"id": "t3-run-tests", "status": "completed", "exit_code": 0, "outputs": ["t3-test-run.json", "t3-junit.xml"]},
    {"id": "t4-aggregate-results", "status": "completed", "exit_code": 0, "outputs": ["t4-test-results.json"]},
    {"id": "t5-trace-check", "status": "completed", "exit_code": 0, "outputs": ["t5-trace-report.json"]},
    {"id": "t6-write-evidence", "status": "completed", "exit_code": 0, "outputs": ["evidence/results.json", "evidence/trace-matrix-input.json"]}
  ]
}
```

T5 `t5-trace-report.json`:
```json
{
  "handoff_id": "kanji-card-grid-m4c-pilot",
  "hash_checked": true,
  "findings": [],
  "error_count": 0,
  "warning_count": 0,
  "verdict": "PASS"
}
```

T4 `t4-test-results.json`:
```json
{
  "results": [
    {"tag": "CASE:TC-DT-SCR-KANJI-01-R1", "result": "PASS", "run_id": "pilot-kanji-m4c"},
    {"tag": "CASE:TC-DT-SCR-KANJI-01-R2", "result": "PASS", "run_id": "pilot-kanji-m4c"},
    {"tag": "CASE:TC-DT-SCR-KANJI-01-R3", "result": "PASS", "run_id": "pilot-kanji-m4c"},
    {"tag": "CASE:TC-DT-SCR-KANJI-01-R4", "result": "PASS", "run_id": "pilot-kanji-m4c"},
    {"tag": "CASE:TC-DT-SCR-KANJI-01-R5", "result": "PASS", "run_id": "pilot-kanji-m4c"},
    {"tag": "CASE:TC-DT-SCR-KANJI-01-R6", "result": "PASS", "run_id": "pilot-kanji-m4c"}
  ]
}
```

## Verification Gates Executed

- **Targeted M4c E2E tests:** `PYTHONPATH=src python3 -m pytest tests/test_m4c_test_from_design.py -v` -> `8 passed in 4.54s` (pilot T1–T6 + resume + CI fallback, D5 hash/revoked/superseded approval -> T1 `NOT_READY`, D1 missing tag -> T5 `TRACE-1` `FAIL`, D4 comment & Python literal `expected` tamper -> T5 `TRACE-4` `FAIL`, D2 orphan tag + D3 stale marker -> T4 `STALE` & T5 `TRACE-2`/`TRACE-3` `FAIL`).
- **Full AEK test suite (login shell, Python 3.14.7):** `PYTHONPATH=src python3 -m pytest -q` -> `190 passed, 1 warning in 101.79s` (`0` failures).
- **Ruff:** `ruff check src tests/test_m4c_test_from_design.py` -> `All checks passed!`
- **Mypy:** `mypy src/aek --ignore-missing-imports` -> `Success: no issues found in 44 source files`; `mypy --python-version 3.14 src/aek/packs/engineering/test_from_design.py tests/test_m4c_test_from_design.py --ignore-missing-imports` -> `Success: no issues found in 2 source files`.
- **Python 3.11 syntax check:** `/opt/homebrew/bin/python3.11 -m compileall -q src/aek/packs/engineering/test_from_design.py tests/test_m4c_test_from_design.py` -> exit `0`.
- **Read-only boundary check:** `git -C ~/Documents/Projects/kiokoto-design status --short` -> `0` tracked modifications (`PILOT_HANDOFF_SRC` SHA-256 verified unchanged in test). `git diff --name-only dcace0f..4c94660` -> only the 3 scoped files created; `src/aek/core/` and existing tests untouched.

## NOT_VERIFIED (`NOT_RUN`)

- **Live agent execution of `aek-test-from-design` skill:** `NOT_RUN` — E2E tests verify skill presence/wiring and exercise skeleton generation, post-generation test edits, and gate failures deterministically, but no live LLM session was launched to author Kiokoto application SUT calls.
- **GitHub Actions 6-job OS × Python matrix CI on `agy/aek-m4c-eng`:** `NOT_RUN` — branch is local only until coordinator review/push (Windows `cmd.exe` shell redirection in T5 and Python 3.13 pytest execution were not run on remote runners).
- **Excel/HTML rendering of `trace-matrix-input.json`:** `NOT_RUN` — T6 emits the structured `trace-matrix-input.json` evidence; downstream matrix rendering belongs to the design/reporting surface outside M4c-ENG scope.

M4C-ENG-DONE 4c94660

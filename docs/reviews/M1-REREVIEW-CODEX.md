# M1 fix independent re-review — Codex

**PASS** — all four P1 findings and the scoped P2 finding are closed. No new
merge-blocking defect reproduced. Existing P3 limitations remain open.

- Reviewed tip: `87b4ff7c236f45876d5059b2436409d75f8fcab2`.
- Comparison base: `cf41610` (actual archived tree, not unresolved old SHAs).
- Date/environment: 2026-11-30; macOS, login zsh, framework Python 3.14.7.
- Exact-tip CI: **PASS**, [run 46352912158](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/46352912158).
  Read-only `gh run list --commit 87b4ff7c236f45876d5059b2436409d75f8fcab2 --workflow ci`
  and `gh run view 46352912158 --json headSha,conclusion,jobs,url` confirmed
  the exact SHA and six successful jobs: ubuntu/macos/windows × Python 3.11/3.13.
- Protocol limitation: the initial batched read included `M1-FIX-REPORT.md`
  before independent probes, contrary to the lean review reading-order rule.
  No other review was sought or read. Every result below was re-executed;
  the fix report's claimed results are not used as verification evidence.

## Original findings and executed repros

Local probe driver: `/tmp/aek_codex_rereview.py`; output:
`/tmp/aek-codex-rereview-probes.log`. Executed with:

```sh
zsh -l -c 'eval "$(fnm env)" && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 /tmp/aek_codex_rereview.py'
```

The driver blocks `aek.packs` before importing Base modules, then runs config,
workflow, state, and evidence operations. It separately spawns processes
against the current `src/` and an actual `git archive cf41610` extraction
with distinct `PYTHONPATH` values. Probe scripts and archives are temporary;
no source or test files were changed. Initial driver attempts encountered a
macOS `/var` versus `/private/var` reporting-path mismatch and an overly
strict lint-message comparison after an import moved; the driver was
corrected and completed with exit 0. The output below is from that completed
run, not those interrupted attempts.

### P1-1 — Base configuration: FIXED / PASS

With `sys.modules["aek.packs"] = None`, called exactly
`build_default_project_config(root, workflows=["basic-design"], skills=["design-pack"])`.
Wrote and loaded a `studio` profile with a custom policy key using
`load_project_config(root, policy_resolver=resolver)`. Actual output:

```text
P1-1_BUILD: {"profile": "default", "workflows": ["basic-design"], "skills": ["design-pack"]}
P1-1_LOAD_BLOCKED: studio ['basic-design'] ['design-pack'] {'profile': 'studio', 'require_visual_review': True}
```

No `ModuleNotFoundError` or engineering enum rejection. Base validates the
structural schema; `packs/engineering/config.py` binds the v1 schema,
engineering defaults, and policy resolver. The standalone subprocess in the
strengthened boundary test also exercised omitted workflow/skill keys and
asserted Base defaults of `[]` / `[]`; that test passed independently.

### P1-2 — Custom state and non-Git evidence: FIXED / PASS

Constructed `StepSpec(id="render_deliverable", objective="Render", skills=("design-pack",))`,
completed its phase, and persisted a custom `studio` / `basic-design` run
through `json_record_path`, `save_json_state`, and `load_json_state` under
`.aek/runs/run-001/`. Asserted exact dictionary equality after reload.
Non-Git evidence round-tripped through `save_evidence_file` and
`load_evidence_file` at the same custom location. Actual output:

```text
P1-2_STATE: .aek/runs/run-001/state.json {"phases": [{"completed_at": "2026-11-30T04:45:47.140044Z", "evidence": ["out/design.html"], "id": "render_deliverable", "inputs_fingerprint": {}, "invalidation_reason": null, "objective": "Render", "quality_gates": [], "read_only": false, "required_evidence": [], "skills": ["design-pack"], "status": "completed"}], "profile": "studio", "run_id": "run-001", "updated_at": "2026-11-30T04:45:47.140687Z", "workflow": "basic-design"}
P1-2_EVIDENCE: .aek/runs/run-001/evidence.json {"artifacts": ["out/design.html"], "overall_status": "PASS", "profile": "studio", "run_id": "run-001"}
```

Neither `git_head` nor `route_path` was required. Base primitives accept
optional schemas/validators; the engineering wrappers retain v1 schemas and
`.aek/tasks/<id>/`. The boundary subprocess also verified fingerprint
invalidation, gate aggregation, and custom-path symlink rejection on disk.

### P1-3 — Adapter template and actual baseline bytes: FIXED / PASS

Generated installed managed blocks through `get_adapter(...).apply_sync(...)`
for `antigravity`, `claude-code`, `codex`, `copilot`, and `generic` in both
trees. Compared the delimited blocks as bytes (represented losslessly in
JSON), including LF and CRLF, full and `['bugfix']` workflow lists, and
explicit versus omitted workflow/skill keys. Actual output:

```text
P1-3_ADAPTER_PARITY: PASS 40 cases (5 adapters x LF/CRLF x full/subset x explicit/omitted defaults), byte-identical
```

The managed rules destinations were `AGENTS.md` for antigravity/codex/generic,
`CLAUDE.md` for claude-code, and `.github/copilot-instructions.md` for copilot.
The engineering body now lives in `packs/engineering/rules.py:11-25`.
`adapters/base.py` provides delimiters, size enforcement, and generic rules
or injected text/rendering. The blocked-pack subprocess additionally synced
and diagnosed a generic adapter using custom rules successfully.

### P1-4 — Single-track workflow and progress: FIXED / PASS

Constructed `WorkflowSpec(name="basic-design", steps=(step,))` without any
route tier, primary skill, or semantic criterion. Asserted ordered lookup
and summarized the persisted state, which contains neither `intent` nor
`route`. Actual output:

```text
P1-4_PROGRESS: {"all_steps_completed": true, "completed_steps": 1, "next_step": null, "next_step_objective": null, "next_step_required_evidence": [], "steps": [{"evidence": ["out/design.html"], "id": "render_deliverable", "read_only": false, "required_evidence": [], "status": "completed"}], "total_steps": 1, "workflow": "basic-design"}
```

The strengthened boundary subprocess separately exercises two ordered steps,
selective skill lookup, and the next unfinished step. Engineering path maps
and v1 progress keys are now bound in `packs/engineering/workflows.py`.

### P2 — Boundary test: FIXED for requested scope / PASS; limitation reproduced

Read and executed `test_base_pack_separation_and_pack_agnostic_primitives`.
It now scans all 19 top-level Base modules across `core`, `quality`, and
`adapters`, explicitly includes config and every adapter module, checks
compound string constants with token-boundary regexes, and runs config,
state, evidence, workflow, and adapter operations on disk in a subprocess
with `aek.packs` blocked. Independently executed the exact scanner AST:

```text
P2_SCAN: 19 files, zero string/import violations; missed actual identifiers: [('base_commit', 57)]
```

**Defeat found:** `core/context.py:57` still declares
`base_commit: str | None = None`. The scanner examines string constants and
imports, not `AnnAssign` identifiers, so it passes despite this existing Git
field. This is the already-recorded P3, explicitly left outside the fix
scope; it does not reopen the four repaired P1 seams. Nonrecursive globs
also would not cover future nested Base packages. Thus the test establishes
the requested concrete regressions, not a proof of universal pack/Git
independence. Follow-up: when addressing P3, move the field into the Git
provider and add an identifier regression assertion; extend discovery if
nested Base modules are introduced.

## v1 preservation and quality evidence

**PASS** — exact prescribed full-suite command, exit 0:

```sh
zsh -l -c 'eval "$(fnm env)" && PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -q'
```

```text
95 passed, 1 warning in 77.49s (0:01:17)
```

The warning is `pytest_asyncio` calling deprecated `asyncio.get_event_loop_policy`.
No failed or skipped tests were reported.

**PASS** — compared ASTs of every changed test file against the archived base,
removing import nodes. For `test_v1_compat.py`, excluded only the explicitly
strengthened boundary function and the newly added adapter parity function:

```text
PREEXISTING_TEST_AST: PASS 13 changed test files; only imports outside boundary test + new parity test
```

No pre-existing behavioral test bodies were weakened or deleted.

**PASS** — login-shell checks, both exit 0:

```text
ruff check src
All checks passed!
mypy src/aek --ignore-missing-imports
Success: no issues found in 40 source files
```

**PASS** — targeted repeat of the three relevant regression tests:

```sh
PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -q \
  tests/test_r2_regressions.py::test_r2_p0_2_probes_4a_4b_symlink_write_containment \
  tests/test_security_and_packaging.py::test_s4_secret_redaction_in_quality_and_eval_outputs \
  tests/test_v1_compat.py::test_base_pack_separation_and_pack_agnostic_primitives
```

```text
3 passed, 1 warning in 1.91s
```

Also ran a standalone live CLI probe (`/tmp/aek_codex_security.py`, login
zsh, `PYTHONPATH=src:tests`); captured output in `/tmp/aek-codex-security.log`:

```text
TASKS_SYMLINK_ESCAPE: rc=1, outside files=0
OUTPUT_TAIL: Authorization: Bearer [REDACTED]
OUTPUT_TAIL_REDACTION: PASS (persisted evidence.json)
```

This initialized a repository, symlinked `.aek/tasks` outside it, attempted
planning, and asserted rejection without outside writes. After removing the
symlink it planned and verified a task whose check emitted a synthetic
bearer token; persisted `evidence.json` contained only the redacted value.
The first security-driver invocation used an incorrect helper-module import;
it was corrected to `conftest` before the successful run above.

## Ruff adjudication

`ruff check src tests` is **FAIL**, exit 1; it is **not a merge blocker for
this scoped fix**. Ran the same check with JSON output in both actual trees:

```text
RUFF_ALL: baseline= 24 current= 21 new= 0 all_current_in_tests= True
RUFF_CURRENT_CODES: {'I001': 11, 'FLY002': 4, 'F401': 5, 'PLW1510': 1}
```

Compared per-file, diagnostic-code, and offending-symbol/message counts.
For F401, normalized the import's module prefix because the same unused
`evidence_file_path` import moved from `aek.quality.gates` to
`aek.packs.engineering.gates`. All 21 diagnostics have baseline equivalents;
they are not all in untouched files (some imports moved). The fix adds no
new lint defect and reduces the baseline count by three. Source lint is
clean, and the existing CI contract runs `ruff check src`. Clean up the test
lint debt separately; do not mislabel the all-tests lint command as PASS.

## New-defect hunt and remaining scope

No new P0/P1/P2 defect reproduced in the moved config, adapter, workflow,
state, or gate code. Concrete edge results from both archived and current
trees:

```text
SUBSET_RULES: ['bugfix'] template advertises all intents = True (identical on baseline)
OMITTED_ENGINEERING_DEFAULTS: ['feature', 'bugfix', 'reverse-engineering'] ['aek-feature', 'aek-bugfix', 'aek-reverse-engineering', 'aek-systematic-debugging', 'aek-verification-before-completion']
```

- **Existing behavior, nonblocking:** engineering subset configurations
  advertise all three intents in their frozen managed block. Exact v1
  preservation retains that text; Base's fallback instead lists configured
  workflows. If subset-aware engineering prose is desired, change that pack
  template separately with an intentional compatibility decision.
- **Existing P3 remains:** `ContextHints.base_commit` and tuple/list typing
  mismatch, plus the original unused helper/descriptor and duplicate tier
  constant cleanup. These were explicitly outside the remediation scope.
- **NOT_RUN:** live agent-integration trials and comparative efficacy trials
  were not repeated; this review establishes the repaired extraction seams
  and v1 preservation, not an improvement over native agent behavior or new
  adapter verification status.

The four blocking extraction defects are closed with fresh repro evidence,
v1 tests and adapter bytes are preserved, and exact-tip CI satisfies the
repository gate. This fix round can merge. Remove/simplify follow-up remains
the original P3 dead-helper/duplicate-constant cleanup; no additional
abstraction is needed for closure.

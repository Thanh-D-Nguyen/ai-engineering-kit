# M2 consumer spike

Base API demonstration: **PASS** on the specified M1 fix tip
`87b4ff7c236f45876d5059b2436409d75f8fcab2`. An external fixture imports only
`aek.core`, `aek.quality`, and `aek.adapters`. No Base changes were needed for
the requested capabilities. External pack selection and automatic rules
rehydration remain **GAP** for M2.

Branch: `codex/aek-m2-spike`. This is a consumer spike, not completion of M2,
a packaged plugin installation, or independent approval of the M1 fixes.
Only new `spike/` files and this report are changed. `STATE.md` is unchanged
under the task's explicit new-files-only constraint; milestone status remains
unchanged. No merge or push is part of this work.

## Consumer capability matrix

| Need | Result | Executed evidence / Base symbols |
| --- | --- | --- |
| One ordered non-engineering workflow, custom step IDs, no tiers or intents | WORKS | `PASS ordered_workflow`; `WorkflowSpec`, `StepSpec`, `lookup_workflow_steps` |
| Create/write/load config with `workflows=["basic-design"]`, no engineering defaults | WORKS | `PASS config_roundtrip`; `build_default_project_config`, `write_project_config`, `load_project_config`; custom `studio` profile, no skills/checks/policy defaults; omitted workflows/skills default empty |
| Persist run state under `.aek/runs/<run-id>/` and reload custom steps | WORKS | `PASS state_evidence_non_git`; `json_record_path`, `save_json_state`, `load_json_state`, `build_phase_record`, `mark_phase_completed`, `summarize_workflow_progress`; four completed steps, disk reload before every step |
| Persist evidence with a non-Git artifact | WORKS | Same PASS line; `execute_deterministic_check_entry`, `save_evidence_file`, `load_evidence_file`, `aggregate_overall_status`, `sha256_file`; file reference `deliverables/design.txt` plus SHA-256; no `.git`, `git_head`, `route_path`, or `.aek/tasks` |
| Validate custom records without weakening Base | WORKS | `PASS validation_containment`; fixture-owned JSON Schema via `validator=` on read/write, using `validate_against_schema_dict`; invalid step rejected; run-directory symlink escape rejected |
| Adapter managed block takes rules from fixture pack | WORKS | `PASS adapter_pack_rules`; `load_project_config(rules_lines=...)`, `render_agents_block`, `GenericAdapter.apply_sync/doctor_check`; exact expected block, user text preserved, repeated sync unchanged |
| Subprocess cannot import engineering | WORKS | `PASS engineering_import_blocked`; parent launches child with same interpreter, child installs import finder before all AEK/fixture imports; entire `aek.packs` namespace blocked; deliberate imports rejected and no pack modules in `sys.modules` |
| Persist the identity of the external pack for a future loader | GAP | `FAIL persisted_pack_selection`; `BASE_PROJECT_SCHEMA` rejects proposed `packs` field |
| Plain config reload restores the pack rules | GAP | `FAIL rules_rehydration`; `load_project_config` returns `rules_lines=None` unless injected again |

The workflow produces a small text design document from a synthetic vocabulary
screen brief. Its review gate executes a real subprocess checking required
document sections. Aesthetic review is explicitly optional and **NOT_RUN**;
the evidence's overall PASS covers the required structural gate only. No human
approval or product design quality is claimed. Generic adapter live agent use
remains **UNVERIFIED**; this spike checks file projection only.

## Reproduce and captured output

From the worktree root, use the requested login shell and framework Python:

```sh
zsh -l -c 'eval "$(fnm env)" && export PYTHONPATH=src && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 spike/run_demo.py'
zsh -l -c 'eval "$(fnm env)" && export PYTHONPATH=src && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 spike/repro_gaps.py'
```

Both commands exited `0`. Demo exit `0` means all required capability probes
passed; a caught failure prints `FAIL <capability>` and yields a nonzero exit.
The gap script exits `0` only when both expected gaps reproduce; its `FAIL`
lines describe unavailable capabilities, not successful integration.

Verbatim demo stdout (also in `spike/demo-output.txt`):

```text
ENV {"PYTHONPATH": "src", "executable": "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3", "python": "3.14.7"}
PASS config_roundtrip: workflows=[basic-design], profile=studio, skills=[], no engineering defaults
PASS ordered_workflow: survey_inputs -> draft_design -> review_gate -> render_deliverable; no tiers/intents
PASS state_evidence_non_git: .aek/runs/design-001/{state,evidence}.json; 4 completed; file+SHA256; structure=PASS; aesthetics=NOT_RUN
PASS validation_containment: invalid custom step rejected; run-directory symlink escape rejected
PASS adapter_pack_rules: exact fixture block; user text preserved; sync idempotent; live agent UNVERIFIED
PASS engineering_import_blocked: all aek.packs imports blocked before Base/fixture imports; guard self-check passed
```

Verbatim gap stdout (also in `spike/gap-output.txt`):

```text
FAIL rules_rehydration: load_project_config(root) has rules_lines=None; fixture rules lost without reinjection
FAIL persisted_pack_selection: Schema validation failed for project: <root>: Additional properties are not allowed ('packs' was unexpected)
PASS gap_reproductions: both expected M2 wiring gaps reproduced; no Base changes
```

Temporary projects and their generated files are removed on exit. The scripts
assert their persisted contents before cleanup; the captured logs remain in
the repository. No live agent, LLM, network service, Git repository, or client
material is needed for these probes.

## Gaps and minimal reproductions

### G1 — no persisted external pack selector

Exact symbols: `aek.core.config.BASE_PROJECT_SCHEMA`,
`validate_base_project_config`, `write_project_config`.

Within a temporary project `root`:

```python
raw = build_default_project_config(root, workflows=["basic-design"])
raw["packs"] = ["fixture-design"]  # proposed M2 syntax, not an existing API
write_project_config(root, raw)
# SchemaValidationError: Additional properties are not allowed ('packs' was unexpected)
```

Current config can carry an arbitrary workflow name, but not identify its
external provider through this proposed field. The demo imports its provider
explicitly. This is missing M2 selection/registry wiring, not evidence that
Base was meant to support a `packs` key already. M2 must define the selector
and validate that configured workflow names resolve to the selected provider.

### G2 — rules context requires reinjection on reload

Exact symbols: `aek.core.config.load_project_config`, `ProjectConfig.rules_lines`,
`aek.adapters.base.render_agents_block`.

After writing a normal Base config:

```python
cfg = load_project_config(root, rules_lines=RULES_LINES)
assert cfg.rules_lines == RULES_LINES
cfg = load_project_config(root)
assert cfg.rules_lines is None
assert "## Fixture design pack" not in render_agents_block(cfg)
```

The pack rules are runtime context; they are not serialized by
`write_project_config`. Base's generic fallback works as designed, but cannot
rediscover the fixture. The demo explicitly reinjects rules for sync/doctor.
The M2 loader must do that on every load, including resume and drift checks.
No engineering template was used to fill this gap.

### Explicit execution boundary

`WorkflowSpec`/`lookup_workflow_steps` describe the sequence;
`summarize_workflow_progress` reports the next step and
`mark_phase_completed` records completion. These APIs do not dispatch step
implementations or enforce prerequisites automatically. The demo's short
explicit dispatcher executes and checks order, rejects a failing required
review, and reloads state before each step. That wiring belongs in the M2 run
engine. This spike proves Base primitives, not an already working external
pack loader/engine, crash recovery, dependency propagation, or packaging.

## Minimal M2 manifest contract sketch

Proposed, **NOT_RUN** as a loader implementation. Only the following pieces
were needed by this consumer:

| Field | Meaning grounded in this spike |
| --- | --- |
| `id` | Stable provider identity, e.g. `fixture-design`, to address G1 and associate saved runs with their provider |
| `workflows` | Local Python reference to a mapping of names to Base `WorkflowSpec` objects (`fixture_pack:WORKFLOWS`) |
| `rules` | Local Python reference to the rules lines (`fixture_pack:RULES_LINES`), resolved again for each config load to address G2 |
| `state_validator` | Local Python callable (`fixture_pack:validate_state`) passed to Base state read/write |
| `evidence_validator` | Local Python callable (`fixture_pack:validate_evidence`) passed to Base evidence read/write |
| `step_handlers` | Mapping of custom step IDs to local callables performing the four actions currently in the demo dispatcher |

The handler contract needs the project root and current run state, and returns
the input fingerprints and evidence references already accepted by
`mark_phase_completed`; the review handler also returns the actual gate result.
The engine must stop on an incomplete or failed required gate before dispatching
the next step. No routes, engineering intents, mandatory skill, Git commit,
package installer, dependency graph, renderer catalog, or service is needed
for this fixture. This is a local trusted-Python contract, not an import sandbox.

Lifecycle: resolve an explicitly selected local manifest → validate unique
workflow/step IDs and handler coverage → load Base config with resolved pack
rules and check configured workflows → choose an explicit workflow → allocate
a contained `.aek/runs/<id>/` path with provider/workflow identity → build or
reload validated state → dispatch ordered steps with required gate enforcement
→ persist validated state/evidence and file references → reload the same
provider and rules for subsequent status/sync/resume operations. Reuse Base's
contained I/O and adapter merge logic. Keep selection/resolution in M2; do not
introduce an implicit engineering fallback.

## Verification

- **PASS:** isolated demo, six capability checks; framework Python `3.14.7`,
  `PYTHONPATH=src`, login `zsh -l -c`, `eval "$(fnm env)"`.
- **PASS:** both expected gap reproductions (capabilities themselves remain GAP).
- **PASS:** `ruff check spike` → `All checks passed!` (exit `0`). Initial
  import-formatting and harness exception-reporting lint findings were corrected.
- **PASS:** full existing suite, command
  `zsh -l -c 'eval "$(fnm env)" && export PYTHONPATH=src && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -q'`
  → exit `0`; final output:

  ```text
  95 passed, 1 warning in 76.95s (0:01:16)
  ```

  Warning: `tests/test_adapters.py::test_agents_block_budget_preserves_user_content_and_is_idempotent`,
  `pytest_asyncio/plugin.py:1216`: `asyncio.get_event_loop_policy` deprecated
  for removal in Python 3.16. No existing test files were edited.
- CI OS/Python matrix and live adapter use: **NOT_RUN** in this spike.

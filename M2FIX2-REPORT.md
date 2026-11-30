# M2 run-engine fixes

Base `9f228fc`, review `64afbba`. Findings covered are P1-2, P2-2 through P2-5, and P3-1, P3-2, P3-4.

## Before-and-after repros

Re-executed the review scenarios through `python -m aek` in temporary projects on macOS with framework Python 3.14.7 and `PYTHONPATH=src`.

| Finding and repro | Before at `9f228fc` | After |
| --- | --- | --- |
| P1-2 and P2-5. Complete `build → agent-write → decision-approve`, delete only `build.evidence.json`, then run twice. | **FAIL**. Both resumes exited 2 with “Regenerate stale output files with fresh content and run again.” The completed decision fell back to `pending`. | **PASS**. Both resumes exited 0. The agent and decision records were identical to those from the original completion, including the saved approval. |
| P1-2. Change build inputs and rewrite the agent output with the same correct bytes. | **FAIL**. Both resumes exited 2. | **PASS**. The changed build output reopened the dependent handoff. `--agent-done agent-write` accepted the same bytes and reached the decision (3). The changed artifact set needed a new approval, after which the run exited 0. |
| P2-2. Stop on `reviewed v1`, replace it with `unreviewed v2`, then approve. | **FAIL**. `decide` exited 0 and the run completed. | **PASS**. `decide` exited 1 with “Decision artifacts changed since the run stopped.” The next run exited 3 and refreshed the fingerprint. Approval then exited 0 and the run completed. The CLI regression also verifies that rejection against changed artifacts is refused and that refusal preserves the saved snapshot. |
| P2-3. Delete `steps[0].inputs_fingerprint` from a blocked snapshot. | **FAIL**. `run-status` exited 0 and printed the malformed state. `run` exited 1 with a `KeyError` traceback. | **PASS**. Both commands exited 1 with `Schema validation failed for run-state: steps.0: 'inputs_fingerprint' is a required property`. Tests also cover validation order on load and save. |
| P2-3. Execute a tool command whose step ID is `decision-log`. Inspect the JSON and exit code at a real decision stop. | **FAIL**. The tool exited 1 because its ID was interpreted as a decision. `run-status` exited 0 on a decision stop. Step fields appeared conditionally. | **PASS**. The tool exited 0 with `kind: tool`. At a decision stop, `run-status` exited 3 and printed all required fields, with unset scalar or object fields set to null. |
| P2-4. Run the shipped external design fixture. | **FAIL**. The first invocation exited 0 and showed four tool steps. | **PASS**. The first invocation exited 2 at `agent-review`. After writing `design-notes.txt`, the run exited 3 at `decision-approve`. Approval exited 0, completion exited 0, and another resume exited 0 with unchanged step records. |

## Run-state v1 contract

- `RunStepSpec.kind` declares `tool`, `agent`, or `decision`. Plain `StepSpec` and the default `RunStepSpec` represent tools, so existing handler steps keep their IDs. Workflow identity hashes include explicit declarations on `RunStepSpec`.
- Each top-level, step, and nested decision field is required. The schema rejects unknown fields, invalid kinds or statuses, and malformed identifiers, timestamps, or SHA-256 values. When unset, `started_at`, `completed_at`, `invalidation_reason`, `exit_code`, `evidence_digest`, `evidence_path`, and `decision` use null. Output lists and fingerprint maps start empty. `stop_step` and `stop_reason` are null on successful completion, and an omitted decision `note` is null.
- State `evidence_refs` became `outputs` for pack artifacts and `evidence_path` for the engine evidence file. State still stores artifact hashes in `outputs_fingerprint` and the evidence file hash in `evidence_digest`. The separate evidence file and handler interfaces retain `evidence_refs`.
- Decision `timestamp` became `decided_at` to match the other timestamps. The decision's `artifact_digest` is computed from the fingerprint map captured at the blocking run and checked against current files under the writer lock.
- Removed `stale_outputs` and the transient `stale` step status. Resume checks each step after its predecessors have run, so regenerating identical output can preserve downstream work. Genuinely invalidated agent steps wait for `--agent-done STEP`. Initial handoffs still resume when their declared files are present. Invalidation reasons belong to the affected step and clear on completion.
- Base validates the schema on every load and before pack validation on state writes. `contracts/run-state.schema.json` publishes the schema. A matching definition in `runs.py` supports installed builds within the allowed file scope, and a parity test checks both copies. The fixture's state and evidence schemas still validate its runs. Pre-freeze M2 snapshots require a new run ID.
- `run-status` returns the saved outcome's code where applicable (0 completed, 1 failed, 2 awaiting agent, 3 blocked on decision, 4 rejected). A saved `running` snapshot returns 0 for a successful read. `decide` returns 0 when approval is recorded, 4 for rejection, and 1 when the decision is refused.

P3 fixes remove the obsolete pack import guard, make `python -m aek.cli` invoke the CLI, and resolve manifest-declared skill paths before conventional fallback paths. Tests exercise the module entry point and a manifest skill stored outside the conventional skill directory.

## Verification

Targeted `pytest -q tests/test_runs_engine.py tests/test_cli_run.py` **PASS**, 28 passed with one pytest-asyncio deprecation warning. The after-fix CLI repro script exited 0 on the final code.

The final checks ran once in login shells with framework Python 3.14.7 and `PYTHONPATH=src`.

| Command | State | Recorded output |
| --- | --- | --- |
| `pytest -q` | FAIL | 2 failed, 154 passed, 1 warning in 90.63s |
| `ruff check src` | PASS | All checks passed! |
| `mypy src` | PASS | Success with no issues found in 43 source files |
| `git diff --check` | PASS | Exit 0 |
| Hosted CI | NOT_RUN | No hosted run checked for this lane |

The full-suite failures are hard-coded expectations in files outside the allowed edit list.

- `tests/test_packs_loader.py::test_manifest_and_bundled_registry_resolution` expects exactly four workflow steps. P2-4 adds `agent-review` and `decision-approve` to that workflow. The four tool handlers still match the existing handler expectations.
- `tests/test_schemas.py::test_bundled_schemas_match_contracts` expects exactly four published schema filenames. P2-3 adds a fifth. The test would also need to account for the runtime copy in `runs.py`, or an authorized packaging change could move the runtime copy into the assets directory.

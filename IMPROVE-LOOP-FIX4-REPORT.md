# Improve-loop Fix 4

The implementation at `619fdc9` addresses the eight findings in the R3 verdict against
`23030bf`. Independent Claude review and coordinator verification are pending. The fix is on
`claude/improve-loop`. Main is at `e435dc5`. The implementation is confined to eval, improve, and their CLI integration.

| Finding | Root cause | Fix | Regression evidence |
| --- | --- | --- | --- |
| R3-B1 | The fingerprint and grader read hidden files independently. The source digest was collected after execution. The fixture digest omitted the resolved commit. | Capture hidden-file bytes and modes before trials and inject those snapshots. Use a fresh Git repository containing the exact resolved fixture commit. Capture the AEK package before execution and use that snapshot for setup and the CLI shim. Bind the full commit in the experiment and held-out lock. Apply rechecks the signed parent and candidate tree. | `test_r3_b1_grader_reads_the_captured_inputs` observes the captured bytes in the actual grading workspace while the original file changes. The filtered-run test verifies that an unselected missing hidden file no longer blocks a generic eval. |
| R3-B2 | Checks covered the supplied store and run paths while leaving entries, sidecars, and fixture inputs unchecked or reopened through aliases. Git enumeration failure removed the linked-worktree boundary. | Fail closed on Git enumeration errors, validate private paths before reads, reject linked artifacts, and consume the checked paths. Require the operator-only eval mode for held-out evidence. Validate the run and sidecar layout and reject private runs at proposer intake. | `test_r3_b2_operator_store_rejects_linked_entries` checks a harmless linked entry. The held-out CLI test exercises refusal inside a checkout and successful external output. Existing linked-worktree and fixture-input cases exercise the gate and lock. |
| R3-M1 | Early errors and the per-file hash list disclosed which held-out condition had failed and how many tasks were locked. A binding error stopped the independent noise check. | Publish one held-out refusal reason, omit held-out evidence details from incomplete manifests and memory, and record only aggregate commitments in the lock. Check noise provenance whenever the evolve baseline is loaded. | `test_r3_m1_early_heldout_failures_project_the_same_reason` checks the result, recorded memory and aggregate-only lock. |
| R3-M2 | Intake scored a restricted inventory and emitted failures from the full run. Graduation wrote the ledger after its last-capability check without serializing the decision. | Publish only admissible evolve trials. Lock the graduation ledger across read, last-capability recheck and write. Key graduations on the full resolved fixture commit and task definition. | `test_r3_m2_intake_emits_only_validated_trials` verifies the bundle omits the unchecked sibling trials. The ledger case verifies a later write cannot graduate the final capability. |
| R3-M3 | Pending memory replay validated the chain but skipped its committed anchor. Readers could see the head and log from different append states. | Take the read under the append lock and validate the committed prefix against the head before inspecting the pending tail. | `test_r3_m3_pending_memory_checks_committed_anchor` verifies refusal of an inconsistent committed anchor. Existing tests exercise interruption and concurrent appends. |
| R3-M4 | Post-hook checks compared blob IDs only and assumed recovery trailers survived. Rollback could land before its original disposition was recorded. | Verify Git entry mode, type and object ID, and check parsed recovery trailers before accepting a commit. Persist the original decision and evidence before rollback. Retry or reconcile from that record without rescoring. | `test_r3_m4_revert_retry_uses_recorded_regression` retries a recorded rollback after a local edit is cleared. The commit-message hook case verifies undo when required trailers are removed. The existing memory-failure case verifies reconciliation after a landed revert. |
| R3-M5 | Evidence freshness only excluded the exact pre-apply run IDs and hashes. Outcome accepted inventory and setup drift in some suites. | Check run start and completion against the recorded apply event, retain the pre-apply identity exclusion, and verify signed visible inventories and per-suite setup commitments. | `test_r3_m5_distinct_pre_apply_runs_are_not_fresh` compares distinct early runs with genuinely post-apply runs. The companion case checks regression setup and graduation drift. |
| R3-N1 | Hidden destinations reserved only lowercase Git metadata paths. | Reject case-equivalent and Windows alias spellings and check the resolved grading destination before atomically placing a hidden file. | `test_r3_n1_hidden_dest_reserves_git_case_insensitively` exercises the destination validator. Existing tests verify `.checks` paths remain usable. |

The implementation and runbook diff spans 17 files and 1,246 changed lines. The scope is the
review findings. The R3 maintenance note about the total size of the feature remains relevant.

## Verification

| Command or check | State | Actual output |
| --- | --- | --- |
| `PYTHONPATH=src python3 -m pytest -q --tb=short` (Python 3.14.7, login shell) | PASS | `352 passed, 1 warning in 307.45s (0:05:07)` |
| `PYTHONPATH=src /tmp/aek311-venv/bin/python -m pytest -q tests/test_eval_harness.py tests/test_improve_loop.py -k 'test_r3 or filtered_eval or heldout_eval_cli or heldout_lock_binds or failed_rollback or loader_errors or fixture_errors'` (Python 3.11.15, login shell) | PASS | `17 passed, 141 deselected in 25.22s` |
| Eight primary checks on the clean `23030bf` export | FAIL (expected) | `8 failed, 146 deselected, 1 warning in 10.88s` |
| `ruff check src tests` | PASS | `All checks passed!` |
| `mypy src/aek` | PASS | `Success: no issues found in 60 source files` |
| `git diff --check 23030bf..619fdc9` | PASS | Exit 0, empty output. |

The Python 3.14 warning came from pytest-asyncio's use of the deprecated event loop policy API.

The eight primary `test_r3_*` checks in the table were run against a clean export of `23030bf`
using the new test bodies. The baseline test helper omitted the new `operator_only` field so it
would exercise behavior through the old schema. All eight failed at the corresponding assertion
or refusal point. The fixed tree passed the same eight checks.

The earlier lock format and experiment fingerprints require re-locking the held-out fixture and
regenerating evaluation and noise evidence before collecting a new approval. Operator-only
storage requires an access boundary outside the application. The checks validate layouts and
provenance under the trusted-operator model.

## NOT_VERIFIED

- Independent Claude verdict and the exact-commit GitHub Actions matrix.
- Native Windows locking, filesystem aliases and CRLF behavior. Python 3.11 was checked on macOS.
- Live proposer quality, long-horizon drift, real held-out curation, live paired agent runs feeding
  the loop, a model-backed critic, and the design pack's SSH-tag approval verifier.
- Process-kill and power-loss durability. Fault-injection tests cover recoverable exceptions.
- Ambient executable dependencies and independently authenticated benchmark timestamps. These are
  trusted operator inputs under the runbook.

AEK-IMPROVE-FIX4-DONE 619fdc9

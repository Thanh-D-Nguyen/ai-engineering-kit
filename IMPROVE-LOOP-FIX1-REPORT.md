# IMPROVE-LOOP FIX1 report

Fix round for the Codex (gpt-6.2-sol, Ent1) verdict **KHÔNG ĐẠT** on `58b9ad4`
(`aek-improve-review/REVIEW-IMPROVE-LOOP.md`). Branch `claude/improve-loop`, code through `cc82644`,
not merged, not pushed. The re-review is for Codex; this report does not claim PASS.

The 8 loop steps and the original invariants are kept. No gate was loosened and no existing assertion
was weakened. Existing tests changed only where a contract changed intentionally. Those changes are
listed under "Changed existing tests".

## Finding → fix → test evidence

All tests below are in `tests/test_improve_loop.py` unless noted. All pass. "Red" means the old code
was shown to accept the bad input, by probing a detached worktree of `9504b8d` or, for M4
concurrency, by disabling the new lock and getting 3/3 failures.

| Finding | Fix | Regression tests |
| --- | --- | --- |
| **B1** bind evaluation to the change and complete suites | `eval/source.py` + harness: every run records `aek_source.package_digest`, the AEK package the harness process actually ran. It is defined over git blob ids, so it can be computed from disk and from a git tree. `improve/evidence.py`: expected inventories come from the fixture plus the graduation ledger (evolve, regression) and the whole held-out store. Runs must come from the fixture snapshot, have exactly trials 1..k per task, and contain no unknown tasks. `evaluate` (needs `--fixture`) checks that baseline runs executed HEAD's package and candidate runs executed HEAD + diff (computed in a private index). It requires a passed screening record and writes a **manifest** into `evaluation.json` (screening hash, baseline commit and candidate tree with their digests, fixture, held-out lock, noise file, inventory, SHA-256 of every exact run). The owner signs this through the digest. `apply` re-checks HEAD and HEAD + diff against the signed digests. `outcome` requires baseline runs on the applied commit's parent and candidate runs on the applied commit, with the same fixture. | `test_candidate_runs_must_execute_the_candidate_tree`, `test_incomplete_or_foreign_inventory_is_not_evidence[drop_task,dup_trial,other_fixture,unknown_task]`, `test_apply_rechecks_the_evaluated_tree`, `test_git_tree_digest_matches_on_disk_package_digest`, `tests/test_eval_harness.py::test_eval_run_records_the_aek_source_it_executed` |
| **B2** keep held-out material out of persisted/returned data | A scan hit, a critic veto, or a missing store **quarantines** the payload. It goes only to `--quarantine-dir`, which must be outside the repo. Nothing is written under `.aek/proposals/`. Memory gets a content-free stub (`quarantined-<sha16>`), and the result carries one generic reason with no signal count. Path and citation diagnostics use positions (`diff file #n`, `evidence #n`). Intake withholds excerpts that contain held-out signals. Held-out store and suite-run loader errors do not name files or quote diagnostics. Fixture loader details go to an exception note (operator stderr), not to memory. Geometric means are no longer published; only the suite booleans are. The proposer view is a field-whitelisted projection. | `test_leaking_payload_is_quarantined_not_persisted_or_returned`, `test_intake_withholds_excerpts_with_heldout_content` (red: old `_excerpt` had no held-out check), `test_loader_errors_do_not_echo_operator_files_or_content`, `test_evaluation_publishes_no_aggregate_rate` (red: old result had `aggregate_geometric_mean`), `test_fixture_errors_are_generic_in_memory_and_detailed_for_the_operator` |
| **B3** enforce the editable content boundary | A fixed `CONTENT_GLOBS` (`*.md`/`*.txt` skills, templates and prompts under `src/aek`) is **intersected** with the operator `allow_globs`. The parser refuses mode changes, copies, non-`100644` new/deleted modes, and non-regular `index` modes. `gitops.candidate_tree` applies the diff to a private index. Git's real paths must equal the parsed paths, and Git's old and new modes must be `100644`/absent. Every touched path is `lstat`-walked on disk to refuse symlinked or non-directory parents and non-regular files. Screen and apply share the same check. | `test_operator_allowlist_intersects_fixed_content_policy` (red: old policy allowed `README.md` with `allow_globs: ["**"]` and `templates/hook.sh` by default), `test_mode_type_and_copy_headers_are_refused` (red: old parser accepted `old mode/new mode`), `test_git_reported_mode_is_checked_even_without_mode_headers`, `test_symlinked_parent_is_refused_by_the_git_change_set_check` |
| **M1** incomplete evidence counted as passing | `task_outcomes`: success needs acceptance `PASS` and regression `PASS`/`NOT_APPLICABLE`. Before comparison, runs must be REAL and record `aek_source`. Every trial must have run its checks: no `NOT_RUN`, a `runner` record present, `infra_error` false, no timeout. Intake uses the same predicate. | `test_incomplete_or_non_real_trials_never_count[regression_not_run,infra_error,dry_run,no_source]`, `test_regression_not_run_is_never_a_passing_trial` (red: old predicate returned `{'r1': [True]}`) |
| **M2** approval verifier protocol | `verify_approval`: the response must bind the exact digest, either at top level or in an echoed `request`. Any echoed approver, decision, run or step must equal the request. Apply requires the hash-chained recorded approval to be an affirmative `approve`, and `decision.json` must equal it exactly. Re-verification uses the recorded approver with `decision="approve"`, not the file's fields. | `test_verifier_response_must_bind_digest_identity_and_decision[4 cases]` (red: old code accepted a response without the digest), `test_apply_checks_decision_file_against_recorded_affirmative_approval`, `test_real_ssh_signature_verifier_end_to_end` (real `ssh-keygen -Y sign/verify`: a foreign key is refused at decide, the owner key is accepted, revocation is refused at apply, and restoring the key lets apply succeed) |
| **M3** noise and annealing | Noise: ≥2 distinct files and run ids, complete REAL evolve runs of HEAD's package, identical held-constant controls. The stored floor records arm, source digest, fixture hash and controls. It is re-validated at screen (arm, policy minimum, HEAD source) and at evaluate/outcome (baseline source, fixture, controls). Annealing is keyed by the git-verified edited paths, not the proposer's `target`. It resets only on `confirmed` + `retain` for a `modify`. `memory --path` gives that budget. `remove` must be actual pruning: deletions only, with no additions, renames or new files. | `test_noise_repeats_are_validated`, `test_stored_noise_floor_provenance_is_rechecked`, `test_annealing_key_is_the_edited_component_not_the_target_label`, `test_outcome_below_noise_floor_does_not_reset_annealing`, `test_removal_exception_only_for_actual_pruning` (red: old check only compared added > removed) |
| **M4** memory integrity | An exclusive lock (`fcntl.flock` / `msvcrt.locking`) wraps read, chain and append. `memory.head.json` is written after each append and reads verify the chain reaches it. Malformed and duplicate-id submissions are recorded as content-free stubs. Apply refusals after a recorded approval are appended as `apply_refused` (new status, retryable by apply and decide). Validation failures of stored artifacts are recorded with generic reasons. | `test_concurrent_appenders_never_share_a_predecessor` (4 processes × 8 appends; red with the lock removed: 3/3 runs failed), `test_tail_truncation_is_detected`, `test_malformed_submission_is_recorded_without_its_content`, `test_apply_time_refusal_is_recorded_and_retryable` |
| **M5** apply and rollback partial failures | `gitops.commit_patch` is the one path for apply and rollback. Every git exit status is checked. Local changes to touched paths are refused. The worktree result must equal the evaluated tree for those paths before commit, and only those paths are committed. Any failure after mutation (such as a rejecting hook) restores the touched paths in index and worktree. Hook output reaches the operator as an exception note. Rollback applies the reverse patch the same way instead of `git revert`. A failed revert is restored, recorded as `regressed` with `revert_error` and the manual command, then raised. | `test_rejecting_commit_hook_leaves_no_partial_state_and_apply_is_retryable`, `test_rollback_preserves_unrelated_staged_and_unstaged_work` (red: `git revert` with unrelated staged work fails with "your local changes would be overwritten by revert"; reproduced locally), `test_failed_rollback_is_recorded_and_leaves_git_clean` |
| **M6** graduation and candidate-source runbook | The graduation ledger feeds `expected_inventory`: graduated tasks are required in regression and leave evolve. The runbook in `docs/self-improvement-loop.md` runs each eval with `PYTHONPATH=<worktree>/src python3 -m aek eval`, with baseline = HEAD worktree and candidate = HEAD + the screened diff. `aek_source` lets improve refuse a mismatch. | `test_graduated_tasks_are_required_in_the_regression_suite`, `tests/test_eval_harness.py::test_runbook_candidate_source_is_the_tree_on_pythonpath` (a subprocess `aek eval --dry-run` from a copied and edited source tree records that tree's digest, not the running one) |
| **N1** diff budget and scope | `gates.blind_compare`/`PairwiseJudge` removed (deferred until a judge is integrated) along with their test and doc row. `aek.improve` no longer re-exports a lazy convenience surface. Graduation is kept because M6 wires it into the gates. | `test_package_surface_is_narrow_and_judge_is_deferred` |
| **N2** pre-existing dot-glob defect (separate commit `1fb7c99`) | `core/glob.py`: `lstrip("./")` (which strips every leading `.`/`/` character) is replaced by `_normalize_pattern`, which drops only leading `./` segments and `/`. Improve now uses the shared matcher instead of its own copy. The router, gates, state and grading suites stay green. | `tests/test_security_and_packaging.py::test_glob_keeps_leading_dot_names[9 cases]` (red: old matcher returned False for `.aek/**` vs `.aek/x` and True vs `aek/x`), `test_sensitive_dot_path_routes_as_sensitive` |
| **N3** whitespace | Blank line at EOF in `loop.py` (and the same in `gates.py` after trimming) removed. | `git diff --check 9504b8d..HEAD` clean (see gate output) |

### Design decisions (new, with reasons)

- **Source identity over git blob ids.** The harness hashes the package it imported, and improve
  hashes git trees, both with one scheme. This makes "this run executed this tree" checkable
  without trusting labels. It is an optional eval-run field, so old runs still validate; improve
  requires it.
- **Content policy limited to `src/aek`.** The measured package is `src/aek`, so an editable file
  outside it could never be evaluated by the binding. This is also why the old `**/templates/**`
  and `**/prompts/**` defaults were dropped.
- **Full-fixture runs may serve both visible suites.** For each suite, tasks of the sibling visible
  suite are ignored and anything else is refused. This keeps the runbook to one eval per side for
  evolve + regression.
- **Unrelated HEAD movement is allowed** if the AEK package digest is unchanged, because apply
  compares package digests, not commit ids. A change to `src/aek` after evaluation forces
  re-evaluation.
- **Reverse patch instead of `git revert`.** `git revert` refuses when unrelated work is staged
  and would otherwise leave sequencer state behind.
- **Quarantined ids are not reserved.** Reserving them would mean persisting the submitted id,
  which may itself be held-out content. Stubs are keyed by the payload hash.

### Changed existing tests (intended contract changes, assertions not weakened)

- Imports moved from `aek.improve` to the owning modules (N1). `test_blind_compare_hides_arm_identity`
  was removed with the deferred judge (N1).
- `test_model_critic_can_veto_and_missing_store_fails_closed`: the critic veto now asserts
  `quarantined` + the generic held-out reason. The old assertion was for the string "critic", which
  B2 deliberately no longer emits.
- `test_end_to_end_good_proposal_flows_to_apply_and_memory`: `proposer_view(..., paths=[SKILL])`,
  because the budget is keyed by edited paths (M3). The assertion is unchanged.
- The `Env` helper now writes a fixture manifest, `aek_source` digests and `runner` records, and
  passes `--fixture`/`fixture_path` (B1/M1). `test_cli_screen_and_memory` adds `--fixture` to `noise`.
  The flat and other-model candidate runs now carry the candidate digest, so they still fail for the
  reason they test.

## Commits (`9504b8d..cc82644`)

```
cc82644 docs(state): IMPROVE-LOOP FIX1 status; rename an overclaiming test
9bdab26 fix(improve): self-review - record validation refusals generically (B2, M4)
c1b92a9 docs(improve): candidate-source runbook and fix-round design notes (M6 + all findings)
9e33dd6 fix(improve): apply and rollback leave no partial state (M5)
75d071b fix(improve): annealing on edited components, real pruning, memory integrity (M3, M4)
d2f99d1 fix(improve): validate the approval verifier protocol and the decision at apply (M2)
9cba8c1 fix(improve): bind evaluation to the change and to complete suites (B1, M1, M3 noise, M6)
5cf3fc5 fix(improve): keep rejected held-out material out of persisted/returned data (B2)
c1ed7b0 fix(improve): enforce the editable content boundary (B3)
1108ef9 refactor(improve): defer unintegrated judge, narrow exports, fix EOF (N1, N3)
1fb7c99 fix(glob): keep leading dot-names in glob patterns (pre-existing defect, N2)
```

Diff stat `9504b8d..cc82644`: **25 files changed, 1781 insertions(+), 451 deletions(-)**. Tests account for 647 of the insertions:
`tests/test_improve_loop.py` +582/−55, `tests/test_eval_harness.py`
+43, `tests/test_security_and_packaging.py` +22/−1. New modules: `improve/evidence.py` (163),
`improve/gitops.py` (202), `eval/source.py` (49). Each finding commit can be reviewed on its own.

## Full gate (login shell, actual output)

```
$ zsh -l -c 'PYTHONPATH=src python3 -m pytest -q'          # Python 3.14.7
284 passed, 1 warning in 139.18s (0:02:19)                  # warning = pre-existing pytest-asyncio deprecation
$ ruff check src tests
All checks passed!
$ mypy src/aek
Success: no issues found in 60 source files
$ git diff --check 9504b8d..HEAD
diff --check clean
$ PYTHONPATH=src /tmp/aek311-venv/bin/python -m pytest -q -p no:cacheprovider   # Python 3.11.15
284 passed in 129.62s (0:02:09)
```

Baseline before this round: 227 passed. Now 284: 58 test cases added (including parametrized ones)
and 1 removed (N1 judge).

## NOT_VERIFIED

- Live proposer quality (no LLM proposer was run).
- Live paired runs from a real agent feeding `evaluate` and `outcome`. Tests use synthetic eval runs
  bound to real git trees and digests. The `PYTHONPATH` source procedure is verified with a real
  `aek eval --dry-run` subprocess, not a REAL agent run.
- Real held-out curation.
- A model-backed leakage critic (only the command interface and fail-closed paths are tested).
- The design pack's `git-ssh-tag` approval verifier. Real SSH signatures through the improve protocol
  **are** exercised end to end (`ssh-keygen -Y sign/verify`, foreign key, revocation) with a test
  verifier script. SSH enforcement by the design-pack verifier itself is not claimed.
- Long-horizon drift and the GitHub CI matrix (Windows locking path `msvcrt`, CRLF checkouts) were
  not run. On Windows/CRLF, `aek_source` digests will differ from git blobs and the loop fails closed.

## Residual limits (documented, not hidden)

- `memory.jsonl` and `memory.head.json` share `.aek/improve/` (protected from proposals). An actor who
  can rewrite both consistently is not detected. Anchor externally by committing `.aek/improve/` if
  needed (stated in the threat model).
- The duplicate-id check in `screen` reads memory before the locked append. Two concurrent screens of
  the same id could both register it. The lock guarantees chain integrity, not id uniqueness.
- Pre-existing, outside N2 scope: `src/aek/eval/spec.py:_validate_rel_dest` uses the same
  `lstrip("./")` pattern, so hidden acceptance destinations like `.github/x` become `github/x`. Not
  changed here (eval edits were limited to what the findings require); recommended as a follow-up.

AEK-IMPROVE-FIX1-DONE cc82644

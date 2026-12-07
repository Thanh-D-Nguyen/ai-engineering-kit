# IMPROVE-LOOP FIX2 report

Fix round for the Codex (gpt-6.2-sol, Ent1) re-review verdict **CHUA-DAT** on `708fc36`
(`aek-improve-rereview/REVIEW-IMPROVE-LOOP-R2.md`). Branch `claude/improve-loop`, code through
`81166de`. Not merged, not pushed. This report does not claim PASS; the re-review belongs to Codex.

Two lanes did the work. The first lane committed `d4a519e`..`2599f8c` (R2-N1, R2-B1, R2-M6, R2-B2)
and stopped at its 5-hour limit with R2-M1 uncommitted. The continuation lane did four things:
- It re-audited those commits against the verdict.
- It reviewed and committed R2-M1.
- It implemented R2-M2..M5 and one R2-M6 follow-up.
- It ran the full gate.

The 8 loop steps and the original invariants are kept. No gate was loosened. No existing assertion
was weakened or removed. Existing tests changed only where a contract became stricter (listed below).

## Finding → fix → test evidence

All tests are in `tests/test_improve_loop.py` unless noted, and all pass (see the gate below).
For red→green, a detached worktree of `2599f8c` (the base before this continuation) was run with the
current test file. All 31 new or changed R2-M1..M6 cases failed there; they pass on `81166de`. Some of
those failures come from new APIs rather than behaviour (`build_failure_bundle(..., fixture_path=)`,
`effective_suite(fingerprint, ...)`). The behaviour failures are the ones that matter:
- an `aggregate geometric mean decreased` reason was published;
- the old memory code lost reads after a head-write fault;
- duplicate registrations happened under the race;
- memory stayed at `approved` after the commit;
- a hook-amended commit was recorded;
- graduation accepted DRY_RUN, infra-error, foreign and duplicate runs.

| Finding | Fix (commit) | Regression tests |
| --- | --- | --- |
| **R2-B1** bind the run to the actual experiment | `aba78a8`: every eval run records an `experiment` block. It holds a self-verifying fixture fingerprint: manifest-bytes SHA-256, plus a per-task definition digest over resolved prompt text (an edited external `prompt_file` changes it), grader commands, hidden-file bytes and destinations, and suite tags. It also holds the resolved fixture commit, profile, adapter and tool-permission mode. The harness refuses a run whose hidden inputs changed during the run. `91a1ca8`: visible runs must carry the supplied fixture's digest. Held-out runs must carry the digest of the operator's held-out fixture, which `heldout-lock --heldout-fixture` records in the lock. Baseline and candidate must share the whole `experiment` (profile, adapter, permission mode, resolved commit) plus the held-constant controls. The noise floor must match the same experiment. Audit: re-read against the verdict's probe (edited external prompt, same name and commit label) and found nothing missing. | `test_edited_external_prompt_is_not_the_evaluated_experiment` (the reviewer's probe), `test_baseline_and_candidate_must_share_the_experiment_setup[profile,adapter,tool_permissions,resolved_commit]`, `test_recorded_experiment_must_be_self_consistent`, `test_heldout_runs_must_use_the_locked_heldout_fixture`, `test_heldout_lock_binds_a_fixture_matching_the_store`, `test_noise_floor_must_match_the_evaluated_experiment`, `tests/test_eval_harness.py::test_eval_run_records_experiment_inputs_and_an_edited_external_prompt_changes_them` |
| **R2-B2** held-out artifacts outside the proposer-visible tree | `8d94b3a`, `2599f8c`: `ensure_outside_repo` refuses paths inside the repository **and every Git worktree of it**. `evaluate`/`outcome` apply it to held-out run files. `heldout-lock` applies it to every held-out fixture input (manifest, fixture repo, prompt files, hidden files, reference solutions). The runbook writes all outputs under an absolute `$OPS` directory outside the checkout and its worktrees, and explains why a relative `--output` lands in the cwd. Audit: runbook and code paths re-read; nothing missing. | `test_heldout_runs_inside_the_checkout_or_a_worktree_are_refused`, `test_heldout_fixture_inputs_inside_the_checkout_are_refused_at_lock`, `test_heldout_store_inside_repo_or_tampered_is_refused` |
| **R2-M1** redact held-out diagnostics | `4347a8c`: `heldout.proposer_safe` is the single projection. Every held-out admissibility, setup, inventory or completeness reason collapses into one generic `heldout: … (details withheld)` reason in the result, `evaluation.json` and memory. The aggregate geometric-mean veto is folded into the held-out floor boolean, so no second held-out predicate is distinguishable: once the regression and evolve floors hold, the aggregate can only fall through the held-out rate. The manifest no longer publishes a held-out task count. Intake refusals name runs by position only, never by filename or validator diagnostic. | `test_heldout_admissibility_details_are_withheld[infra_error,dry_run,dup_trial,other_setup]`, `test_aggregate_drop_is_only_visible_as_the_heldout_floor_boolean`, `test_intake_refusals_do_not_name_files_or_quote_content`, `test_candidate_runs_must_execute_the_candidate_tree` (asserts no `heldout_tasks`) |
| **R2-M2** admissibility at every evidence consumer | `88334e5`: `evidence.evidence_set_reasons` is one shared check. It runs per-run admissibility (REAL, fixture inputs and revision, coverage, trials 1..k, runner status). It also requires distinct run ids **and** files, one AEK source (HEAD) and one setup. Noise, intake and graduation all use it, and evaluate/outcome use the same per-run `run_reasons`. `NOT_APPLICABLE` is admissible only when the run's fingerprinted task definition declares no regression command. Graduation loads CLI runs as hashed snapshots and counts each run once. Ledger entries bind fixture name, base commit and task-definition digest, so an edited task or a new revision is no longer graduated. Graduating the last capability task is refused, and the docs explain how to replenish the evolve suite first. `intake` now takes `--fixture`; the runbook already passed it. | `test_graduation_refuses_inadmissible_evidence[dry_run,infra_error,missing_task,other_inputs,other_source,same_file_twice,mixed_setup,na_with_regression_command]`, `test_graduation_cli_applies_the_same_admissibility`, `test_graduating_the_last_capability_task_requires_replenishing_evolve`, `test_graduation_is_bound_to_fixture_revision_and_task_definition`, `test_regression_not_applicable_only_without_a_declared_regression_command`, `test_intake_applies_the_shared_admissibility_checks[infra_error,not_run,other_inputs,other_source]` |
| **R2-M3** recover from an interrupted memory append | `e0b02f6`: commit protocol under the lock. (1) The head records an intent `pending={seq, record_hash, offset}` next to the committed head (atomic replace). (2) The full line is appended; short `os.write` returns are completed, and the log is fsynced. (3) The head advances and the intent is cleared. Every interruption leaves a state that readers accept. The next append rolls a fully written pending record forward, or truncates a torn tail after `offset`. Committed lines are never rewritten. Lines beyond the head without an intent are refused as tampering. | **Fault injection:** `test_interrupted_first_append_is_recoverable[1,2]` (first-head write fails before / after the log write: the next read and the retry both succeed), `test_torn_or_short_log_write_is_recoverable` (a short write is completed; a crash mid-line is ignored by reads and repaired by the retry), `test_head_anchor_still_detects_truncation_and_appended_lines`; existing `test_tail_truncation_is_detected` and `test_concurrent_appenders_never_share_a_predecessor` still pass |
| **R2-M4** reconcile Git commits with memory | `f81163c`: `commit_patch` verifies the commit actually created **after hooks**. Its parent must be the pre-apply HEAD, it must change exactly the touched paths, and their content must equal the evaluated tree. On a mismatch the commit is undone with a compare-and-swap `update-ref` (only while HEAD is still that commit) and the paths are restored. Apply and revert commits carry `AEK-Improve-Proposal:` / `AEK-Improve-Revert:` trailers. If memory fails after a commit, the error names the landed commit. The next `apply` finds it, verifies it against the signed evaluation (approval digest, diff hash, package digests, exact content) and records it as `applied` (reconciled), without committing again. The next `outcome` likewise finds a landed revert and records `reverted_by` without a second revert. A reverted change is never recorded with disposition `retain`. | **Fault injection:** `test_memory_failure_after_apply_commit_is_reconciled_on_retry` (the reviewer's probe: HEAD advanced and memory at `approved`, then resolved), `test_memory_failure_after_revert_commit_is_reconciled_on_retry`, `test_commit_rewritten_by_a_hook_is_undone_not_recorded` (a post-commit hook amends the commit) |
| **R2-M5** register a proposal id atomically | `5f92ad4`: `ImprovementMemory.exclusive()` holds the append lock across three steps: the id re-check (memory and artifact directory), the `proposal.json`/`screening.json` writes and the record append. Appends through the holder reuse the lock. A concurrent same-id screen becomes a recorded duplicate refusal and never overwrites artifacts. | **Concurrency:** `test_concurrent_same_id_screens_register_exactly_one`: four subprocesses race different payloads under one id, with a write window widened by 0.3 s. Exactly 1 registered, 3 duplicate stubs, and the artifact matches the registered record |
| **R2-M6** hash the bytes that were evaluated | `91a1ca8`: every artifact is read once, and the parsed bytes are the hashed bytes. This covers runs, screening, noise file, held-out lock (the store is checked against that same snapshot) and evaluation. `outcome` re-derives the approval digest from the evaluation it reads. It refuses pre-apply runs by file hash or hashed run id. **Audit gap closed in `81166de`:** `outcome` also requires the held-out lock and noise-floor bytes to hash to the values in the signed manifest. | `test_manifest_hashes_the_bytes_that_were_evaluated` (the file is replaced after validation, and the manifest still names the validated bytes), `test_outcome_requires_fresh_runs_and_the_approved_evaluation` (pre-apply runs refused, an edited evaluation refused, a noise floor re-estimated after apply refused) |
| **R2-N1** leading dots in grader destinations | `d4a519e`: the stray `lstrip("./")` was removed, so `.checks/x` stays `.checks/x`. `.git/...` destinations are refused explicitly. | `tests/test_eval_harness.py` hidden-destination dot cases (added in `d4a519e`) |
| Same-directory head (accepted limit) | Unchanged scope. The docs keep the claim at detectable corruption or truncation under the operator-trust model. | n/a |

## Design decisions (new, with reasons)

- **Intent-in-head memory protocol** (M3). A head written only after the log cannot tell
  "interrupted before the head write" apart from "truncated". Recording the intent *before* the log
  write makes every crash point unambiguous without a second file. Truncating a torn tail is
  allowed only past the recorded offset, which is never committed data.
- **Reconcile by trailer plus full re-verification** (M4). A landed commit is recorded only if its
  content, package digests and diff hash match the signed evaluation. A commit that merely claims
  the trailer is refused for manual reconciliation. A hook-altered commit is undone rather than
  recorded, because recording it would put unevaluated content in history.
- **Id reservation under the memory lock** (M5). Screening, including an optional critic command,
  runs before the lock. Only reservation, publication and append are serialized. An artifact
  directory without a record (a crash between them) also counts as used, because ids are never
  reused. The operator picks a new id in that case.
- **The aggregate folded into the held-out boolean** (M1). With the visible floors satisfied, the
  aggregate can only drop through the held-out rate. A separate veto would therefore be a second
  held-out-dependent signal.
- **Graduation evidence must be HEAD's source** (M2). Saturation is a claim about the current pack,
  and proposals diff against HEAD. Intake uses the same requirement so failures shown to the
  proposer come from the code it edits.

## Changed existing tests (contract became stricter; assertions not weakened)

- `test_capability_tasks_graduate_to_regression`: the runs are now admissible evidence (REAL, HEAD
  source, the manifest's experiment, full coverage including `e1-not`). `effective_suite` takes the
  fixture fingerprint. Every original assertion is kept.
- `test_graduated_tasks_are_required_in_the_regression_suite`: the ledger entry now carries base
  commit and definition digest (the R2-M2 binding).
- Intake call sites use `Env.intake`, which passes `repo_root` and `fixture_path`. The test in
  `test_intake_withholds_excerpts_with_heldout_content` now records `aek_source` and `experiment`.
- `test_outcome_requires_fresh_runs_and_the_approved_evaluation`: one added refusal case. Nothing
  was removed.
- `test_candidate_runs_must_execute_the_candidate_tree`: asserts the held-out count is absent
  (R2-M1).

## Commits (708fc36..HEAD)

```
81166de fix(improve): outcome uses the signed held-out lock and noise snapshots (R2-M6)
88334e5 fix(improve): one admissibility check at every evidence consumer (R2-M2)
f81163c fix(improve): reconcile git commits with memory after errors (R2-M4)
5f92ad4 fix(improve): reserve a proposal id atomically with its artifacts (R2-M5)
e0b02f6 fix(improve): recoverable commit point for memory log + head (R2-M3)
4347a8c fix(improve): one proposer-safe projection for held-out diagnostics (R2-M1)
2599f8c test(improve): heldout-lock id-mismatch case uses an operator-side fixture (R2-B1, R2-B2)
8d94b3a fix(improve): keep held-out artifacts outside every proposer-visible tree (R2-B2)
91a1ca8 fix(improve): bind runs to the actual experiment; hash what was evaluated (R2-B1, R2-M6)
aba78a8 feat(eval): record immutable experiment inputs in every eval run (R2-B1)
d4a519e fix(eval): keep literal leading dots in hidden-file destinations (R2-N1)
```

The report commit (this file plus the `STATE.md` entry) follows these.

## Diff stat (`git diff --stat 708fc36..81166de`)

```
 contracts/eval-run.schema.json              |  39 ++
 docs/self-improvement-loop.md               |  76 ++--
 src/aek/assets/schemas/eval-run.schema.json |  39 ++
 src/aek/eval/harness.py                     |   9 +
 src/aek/eval/spec.py                        |  70 +++-
 src/aek/improve/cli.py                      |  22 +-
 src/aek/improve/evidence.py                 | 173 ++++++--
 src/aek/improve/gates.py                    |  22 +-
 src/aek/improve/gitops.py                   |  57 ++-
 src/aek/improve/graduation.py               | 111 +++--
 src/aek/improve/heldout.py                  |  74 +++-
 src/aek/improve/intake.py                   |  51 ++-
 src/aek/improve/loop.py                     | 326 +++++++++++----
 src/aek/improve/memory.py                   | 157 ++++++--
 tests/test_eval_harness.py                  |  67 ++++
 tests/test_improve_loop.py                  | 601 +++++++++++++++++++++++++++-
 16 files changed, 1606 insertions(+), 288 deletions(-)
```

Source only (`src/`): 12 files, +866/−245. Every change maps to an R2 finding, with no unrelated
refactors. The feature as a whole (`e435dc5..HEAD`) remains above the original ~2,500-line budget
(see R1 N1); this round adds only finding-driven code.

## Full gate (login shell, Python 3.14.7, at `81166de`)

```
$ PYTHONPATH=src python3 -m pytest -q
339 passed, 1 warning in 238.97s (0:03:58)
$ ruff check src tests
All checks passed!
$ mypy src/aek
Success: no issues found in 60 source files
$ git diff --check 708fc36..HEAD ; echo $?
0
```

`tests/test_improve_loop.py` alone has 124 tests. The suite grew from 284 to 339. The warning is the
pre-existing pytest-asyncio `get_event_loop_policy` deprecation. The tree is clean after the report
commit.

## NOT_VERIFIED

- Python 3.11 and the GitHub Actions matrix were not run this round (only 3.14.7 locally). The
  code avoids 3.12+ APIs. `os.truncate`, `os.fsync` and `update-ref` with an old value are 3.11 and
  Git safe, but this is unverified.
- Windows: the `msvcrt` lock path, the memory truncate repair and CRLF behaviour were NOT_RUN.
- Live proposer, long-horizon drift, real held-out curation, real agent A/A and paired A/B runs,
  model-backed critic, and the design-pack `git-ssh-tag` verifier were NOT_RUN. All need owner
  budget or data.
- Crash recovery was tested by in-process fault injection (exceptions and short writes), not by
  killing processes or cutting power.
- Red→green for R2-B1/B2/N1 relies on the first lane's commits. The continuation re-read them
  against the verdict and re-ran their tests, but did not re-probe the old code for them.

AEK-IMPROVE-FIX2-DONE 81166de

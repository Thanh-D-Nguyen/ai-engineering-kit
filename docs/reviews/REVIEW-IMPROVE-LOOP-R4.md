# Improve-loop independent re-review, round 4 (Fix 4)

**Verdict: CHUA-DAT**

Reviewed the detached HEAD `9a9300b` in `aek-improve-rereview4`. The fix commits are `c79c076` and `619fdc9`, with the report and STATE update in `9a9300b`. The fix is based on `23030bf`. The working tree was clean at the start, and no source file was modified. The reviewer is Claude (Opus 5.5). The implementer was Codex.

Seven of the eight R3 findings are CLOSED. The code changes are real, and the probes could not re-trigger the original failure modes. **R3-B2 is PARTIALLY CLOSED.** The held-out containment check compares path spellings, not filesystem identity. On macOS, two independent alias spellings of a path *inside* the checkout pass the check: the APFS firmlink prefix `/System/Volumes/Data/...` and a Unicode-normalization variant of the same path. This was reproduced end to end with `aek eval --heldout-repo`, which wrote operator-only held-out results into the proposer-visible checkout (R4-M1 below). An open part of a blocker means the verdict cannot pass.

## Per-finding status

| Finding | Status | Evidence (fixed code) | Probe result |
| --- | --- | --- | --- |
| R3-B1 · Bind consumed inputs | CLOSED (with notes) | Hidden bytes and modes are captured once before any trial (`src/aek/eval/harness.py:607–616`, `src/aek/eval/spec.py:43`). The grader writes from the snapshot through a staged atomic replace (`src/aek/eval/grading.py:369–380`). The package is copied and digest-checked before execution (`harness.py:633`), and the shim and arm setup run from that copy (`harness.py:142–147,434`). The fixture is fetched by exact SHA into a fresh bare repository (`harness.py:644`). `resolved_commit` is inside `fixture_digest` (`spec.py` `fixture_digest`/`fixture_fingerprint`). The package is rechecked after the run (`harness.py:668`). Apply and outcome compare the signed parent commit and candidate tree (`src/aek/improve/loop.py` `_apply`, `record_outcome`). | `test_r3_b1` observes the captured bytes while the source is rewritten mid-grade. **Notes:** grading and runner adapters run in-process from the imported modules, not from the snapshot, so a change made and reverted before the post-run digest check is not detected (operator-trust residual). Mutants that reverted the package shim or the fixture-repo snapshot (`b1_live_package_shim`, `b1_live_fixture_repo`) **passed all of** `test_improve_loop.py` and `test_eval_harness.py`. Those two mechanisms are not pinned by any test. |
| R3-B2 · Containment on every held-out read | **PARTIALLY CLOSED** | Enumeration fails closed and uses `-z` (`src/aek/improve/heldout.py:84–100`). Store entries are walked through `checked_tree` with a check on every entry (`heldout.py:123–137`). The run layout and sidecars are validated and the validated paths are consumed (`heldout.py:139–157`, `loop.py:353`, `src/aek/improve/intake.py:69`). Fixture inputs and Git paths are checked before reads (`spec.py:365`, `load_fixture_spec(check_path=...)`). Held-out runs must be `operator_only` (`loop.py:167`; `_load_suites`). Symlinks and hardlinks are refused (`heldout.py:110`). **Open:** the boundary test is lexical (`heldout.py:103–109`). Casefolded string prefixes of `abspath` and `resolve()` are compared against the worktree roots. | **Firmlink alias accepted:** `check(<repo>/private-store)` is refused, but `check(/System/Volumes/Data<repo>/private-store)` is accepted, and `load_heldout_store` loaded a store located inside the checkout. **Unicode alias accepted:** with repo `répo` (NFC) and the store spelled in NFD, `samefile` is True and the check is accepted. **End-to-end CLI:** `aek eval --heldout-repo <repo> --output <repo>/heldout-results` gives `Error: ... (details withheld)` (exit 1), but the same command with the `/System/Volumes/Data` prefix gives `Operator-only eval run recorded.` (exit 0). `git status` in the checkout then shows `?? heldout-results/eval-run.json` and `?? heldout-results/eval-report.md`. The symlinked-entry case is refused, as is a symlinked `/tmp` prefix (fail-closed; see nit). |
| R3-M1 · One projection at every boundary | CLOSED | A single reason, `HELDOUT_WITHHELD` (`heldout.py:28`). Store, lock and CLI errors are all collapsed (`heldout.py:160–172,185–198`; `src/aek/cli.py:571–583`). A lock failure in evaluate drops the held-out pair, so it takes the same `not_run` path as other held-out failures (`loop.py:466–471`). Held-out run failures are `continue`d into the same reason (`loop.py:359`). Noise provenance now runs regardless of binding failures (`loop.py:426`). The lock holds aggregates only (`store_digest`, `fixture_digest`). Not-run manifests drop the held-out run identities and the lock hash. | A broken held-out run and a lock-digest mismatch produce identical tuples: `('not_run', [WITHHELD], ['evolve','regression'], None)`. A visible fixture that contains a held-out ID records the memory reason `[WITHHELD]` only. **Residual note:** visible runs and intake inputs are refused when `deterministic_leak_count(json.dumps(run))` is non-zero (`intake.py:67`, `loop.py` `_load_suites`). Whoever can submit runs and observe refusals has a membership oracle on held-out tokens and shingles. This is inherent to the filter and acceptable only because intake and evaluate are operator-run. |
| R3-M2 · Intake emits only validated trials; serialized graduation | CLOSED | Intake skips trials outside the validated evolve inventory (`intake.py:81`). The ledger read, the remaining-capability recheck and the write all happen under `graduations.lock` (`src/aek/improve/graduation.py:106–118`). Candidates must match the current fixture's capability keys. | `test_r3_m2_intake` fails on base at the intended assertion. **Concurrency probe** (2 forked processes, 6 rounds, each graduating half of the capability tasks): every round gave exactly one `ok` and one `LoopError`, and the ledger held 3 entries, so updates were never lost or fully graduated. **Note:** mutant `m2_no_ledger_lock` passed the full focused suites, so the lock itself is not pinned by a test (the sequential `test_r3_m2_ledger` cannot detect its removal). |
| R3-M3 · Pending anchor and coherent reads | CLOSED | The pending branch checks the committed prefix count and the anchor hash against the head (`src/aek/improve/memory.py:134–136`). `records()` and `append()` both take the exclusive lock (`memory.py:110–116,203`). | **Read-during-append probe:** the writer was paused 1 s inside the final head update. The reader blocked for 0.60 s and then saw 2 consistent records, with no false tamper report (the R3 failure). **Note:** mutant `m3_no_read_lock` passed the full focused suites, so the R3 race is not pinned by a test (only the anchor check is). |
| R3-M4 · Full entry verification and reconciliation | CLOSED | Entries compare `mode type oid` (`src/aek/improve/gitops.py:144–147,177`). Recovery trailers are parsed with `interpret-trailers` before a commit is accepted (`gitops.py:245–248`). The regression is persisted before any Git mutation (`loop.py:787`), and retry and reconcile run without rescoring (`loop.py:718`, `_finish_revert` at `loop.py:804`). | **Mode probe:** a pre-commit hook running `git update-index --chmod=+x` was refused with `differed from the evaluated tree ... undone`, and HEAD was restored. On a mutant that compares only blob IDs in `committed_matches`, the same probe was **accepted** (`100755`), so the fix is effective, **but no repository test pins the mode check** (that mutant passed all 133 `test_improve_loop.py` tests). **Landed-revert probe:** memory append failed after the revert landed, and the error advises `re-run 'outcome --revert'`. The retry with `{}` suites gave `vetoed, reconciled=True, status=regressed, disposition=remove`, and a later outcome was refused (`not applied`). The trailer check is pinned (mutant `m4_no_trailer_check` makes `test_r3_m4_apply_undoes...` fail). |
| R3-M5 · Post-apply freshness, inventory and setup | CLOSED (operator-trust note) | Each run must satisfy `applied_at < started <= completed <= now` and must not be a reused identity (`loop.py:753–762`). Signed visible inventories are compared (`loop.py:765`). Per-suite setup digests are signed and compared for every suite, including held-out (`loop.py:372,770`). | `test_r3_m5_*` pass. Mutant `m5_no_time_check` fails `test_r3_m5_distinct_pre_apply_runs_are_not_fresh`, so the check is pinned. **Note:** `started_at`/`completed_at` are self-reported run fields. An operator who re-labels an old run can still pass. The report lists this as NOT_VERIFIED (unauthenticated timestamps), which is acceptable under the operator-trust model. |
| R3-N1 · Reserved Git path spellings | CLOSED | Every component is checked after casefold, trailing space/dot stripping and NTFS stream stripping, against `.git` and `git~1` (`spec.py:144`). The resolved grading target is revalidated, and Git metadata is checked with `samefile` (`grading.py:369–375`). | Refused: `.GIT/x`, `.git./x`, `.git /x`, `GIT~1/x`, `.git::$INDEX_ALLOCATION/x`, `a/.Git/hooks/x`, `.gIT`. Allowed: `.checks/x`, `git/x`, `.gitignore`. `.g<U+200C>it` and fullwidth `．git` pass validation, but on this APFS volume `.g<ZWNJ>it` does **not** alias `.git` (probe: `False`), so they are harmless here (HFS+ is NOT_VERIFIED). **Note:** the test pins only `.Git/…`. Mutant `n1_first_part_only` (case-insensitive check of the first component only) passed all tests. |

## New findings

### R4-M1 · Major · Held-out containment can be bypassed with filesystem aliases (keeps R3-B2 open)

`operator_paths` (`src/aek/improve/heldout.py:84–116`) decides containment by comparing casefolded path components of `os.path.abspath(path)` and `path.resolve()` with the `resolve()`d worktree roots. On macOS, `resolve()` does not canonicalize APFS firmlinks or Unicode normalization. Paths that name the same directory as a checkout therefore pass the check:

- `/System/Volumes/Data/<path-inside-checkout>`: `/private`, `/Users` and other directories are firmlinked.
- An NFD spelling of a checkout path that contains non-ASCII characters. Older Finder drag-and-drop and some tools emit NFD, which is realistic for folder names with diacritics.

The same class likely covers Linux bind mounts and Windows junctions or `subst` drives (NOT_VERIFIED).

Reproduction (scratch, `/private/tmp/aek-r4/e2e`):

```text
--- direct spelling:
Error: heldout: held-out evidence is not admissible (details withheld)
exit=1
--- firmlink spelling:
Operator-only eval run recorded.
exit=0
?? heldout-results/eval-report.md
?? heldout-results/eval-run.json
```

The same alias makes `load_heldout_store` accept a store located inside the checkout (`/tmp/aek-r4/test_probes.py::test_b2_firmlink_alias_into_checkout`).

Fix direction: decide containment by filesystem identity. For the target path, or its nearest existing ancestor, walk the ancestors of the resolved path and compare `(st_dev, st_ino)` (or `os.path.samefile`) with each enumerated root. Add regression tests for the firmlink and NFD spellings on macOS.

### R4-m1 · Minor · `-I` isolation drops dependencies that are not in the interpreter's site-packages (regression vs `23030bf`)

Arm setup now runs `python -I -B -c ...` (`src/aek/eval/harness.py:434`), and the `aek` shim uses `-I` as well (`harness.py:142–147`). `-I` ignores `PYTHONPATH` and disables user site-packages. Installations that supply PyYAML, jsonschema and the other dependencies through `PYTHONPATH` or `pip install --user` now fail every eval. Reproduction: a dependency-free venv, with dependencies supplied via `PYTHONPATH`, running a DRY_RUN on the textstats fixture:

```text
--- reviewed tree (9a9300b):   ModuleNotFoundError: No module named 'yaml'   (Eval arm setup failed)
--- base tree (23030bf):       eval_report_md: .../out-old/eval-report.md    (success)
```

Fix: forward the parent's dependency `sys.path` entries explicitly, excluding the AEK source root, or document the supported install modes.

### R4-n1 · Nit · Stale comment and undocumented contract tightening

`aek_version` was added to `HELD_CONSTANT` (`src/aek/improve/evidence.py:25`), but the comment on line 24 still says "(aek_version may differ)". Compared runs, noise provenance and the new setup digests now require identical `aek_version`. This is stricter and fail-closed, but neither the report nor the docs mention it.

### R4-n2 · Nit · Some fail-closed spellings are refused

Any path with a symlinked component is refused, including macOS `/tmp/...` (`/tmp` → `/private/tmp`), which gives only the generic "details withheld" error (probe: `/tmp path REFUSED`). The runbook's `$OPS` examples avoid this. A one-line runbook note would save operators a confusing refusal.

### R4-n3 · Note · Weaknesses in the regression evidence

- **Red on base is partly confounded.** I ran the 11 new `test_r3_*` bodies against a clean `23030bf` export: `11 failed`. Only 6 fail at the intended assertion: B1, B2, N1, M2-intake and M3, plus M2-ledger, which fails with a `TypeError` from the new keyword argument. The other 5 (M1, M4-retry, M4-trailers and both M5 tests) fail earlier with `heldout suite run could not be loaded or schema-validated`, because the base schema rejects `operator_only`. The coordinator's "11/11 fail on base" is therefore weaker evidence than it looks. The implementer's adjusted 8-test run, with `operator_only` removed, was not repeated here (NOT_VERIFIED). My mutation results below are the stronger evidence.
- **Mutation check.** Each mechanism was reverted in a `/tmp` copy, and `test_improve_loop.py` and `test_eval_harness.py` were run against it:

| Mutant (partial revert) | Focused suites |
| --- | --- |
| `b2_no_alias_reject` | FAIL (`test_r3_b2_…`), pinned |
| `m4_no_trailer_check` | FAIL (`test_r3_m4_apply_undoes…`), pinned |
| `m5_no_time_check` | FAIL (`test_r3_m5_distinct…`), pinned |
| `m4_commit_blob_only` (mode check removed from `committed_matches`) | 133 passed, **not pinned** (the probe proves the code catches it) |
| `b1_live_package_shim` | all passed, **not pinned** |
| `b1_live_fixture_repo` | all passed, **not pinned** |
| `b2_enum_fail_open` | all passed, **not pinned** |
| `b2_no_sidecar_check` | all passed, **not pinned** |
| `m2_no_ledger_lock` | all passed, **not pinned** |
| `m3_no_read_lock` | all passed, **not pinned** |
| `n1_first_part_only` | all passed, **not pinned** |

None of the `test_r3_*` tests is vacuous: each fails on the original defect where it reaches its assertion. Coverage of the fixed mechanisms is narrow, however. Eight of the eleven mechanisms I mutated can be reverted without any repository test failing.

### R4-n4 · Note · Residual operator-trust gaps (non-blocking)

- `operator_only: true` records that some `--heldout-repo` boundary was enabled, but not which repository. A run produced with an unrelated `--heldout-repo` is accepted. Evaluate rechecks the run file and sidecar paths against the real repository, but not the fixture, temporary or workspace paths that were used during execution.
- `ImprovementMemory.records()` now takes the exclusive file lock, which creates `.aek/improve/*.lock`. Read-only consumers on a read-only checkout or filesystem can no longer read memory.
- `operator_paths` needs `git worktree list -z` (Git ≥ 2.36). Older Git fails closed for every held-out operation.

## Scope

`git diff --stat 23030bf..9a9300b`: 19 files, +937/−366. Source changes are confined to `src/aek/eval/{grading,harness,spec}.py`, `src/aek/improve/*`, and `src/aek/cli.py` (the `--heldout-repo` integration). The rest is the two `eval-run` schema copies (the new `operator_only` const and description), `docs/self-improvement-loop.md`, the two test files, the report, and STATE. There are no unrelated source changes. I found no weakened assertion: the existing tests changed only to the stricter contracts (aggregate lock, `fixture=` keyword argument, `operator_only`). Behavior changes beyond the findings: arm setup runs in a subprocess (R4-m1), `aek_version` is held constant (R4-n1), the ledger is keyed on `resolved_commit` (old ledger entries stop matching, so tasks revert to capability; the runbook says to regenerate evidence), and filtered runs carry a filtered digest that improve accepts through `SuiteInventory.filtered_digest`. `git diff --check 23030bf..9a9300b` exits 0. **Confidentiality:** the lines added in the fix diff contain no client name or codename. Pre-existing STATE lines that the diff does not touch were not assessed as part of this fix.

## Gate (run by me, login shell, this worktree, Python 3.14.7, git 2.54.0)

| Command | Result |
| --- | --- |
| `PYTHONPATH=src python3 -m pytest -q` | `352 passed, 1 warning in 289.43s (0:04:49)`, EXIT=0 (warning: pytest-asyncio `asyncio.get_event_loop_policy` deprecation) |
| `ruff check src tests` | `All checks passed!`, EXIT=0 |
| `mypy src/aek` | `Success: no issues found in 60 source files`, EXIT=0 |
| `git diff --check 23030bf..9a9300b` | exit 0, no output |
| New `test_r3_*` on a clean `23030bf` export | `11 failed, 147 deselected` (see R4-n3 for the confounding) |
| Probe file `/tmp/aek-r4/test_probes.py` | All probes ran. The single assertion failure was a probe bug (it used the lock-verifying store helper), corrected and rerun: `5 passed` for the B2/M1 subset, with the outcomes given above. |

## NOT_VERIFIED

- Windows (junctions, `subst`, 8.3 names in practice, `msvcrt` locking, CRLF shim), Linux bind mounts, and HFS+ ignorable-code-point aliases. Only APFS was probed.
- Python 3.11. Only 3.14.7 was run here.
- The implementer's adjusted 8-test red-on-base run, with `operator_only` removed.
- The exact-commit GitHub Actions matrix.
- Process-kill and power-loss durability of memory, ledger and Git reconciliation. Only in-process exceptions were injected.
- Live proposer, live paired agent runs, real held-out curation, a model-backed critic, and the design-pack SSH-tag verifier.
- Whether the docs runbook fully describes the new `--heldout-repo` requirements. I skimmed `docs/self-improvement-loop.md` but did not audit it line by line.

AEK-IMPROVE-REREVIEW4-DONE CHUA-DAT

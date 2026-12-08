# AEK production hardening: independent adversarial review

**Verdict: PASS-WITH-NOTES.** Merging code candidate `99fbbf0` to `main` is justified.
The local-only docs commit `84279a1` must be amended first, as listed under
[Required before merge](#required-before-merge). Those amendments are wording changes only.

- Reviewer: independent Claude (Opus) on a personal account. This review edited no production code or tests and made no commits, pushes or merges.
- Range reviewed: `186eb6d..84279a1`. The code comes from `186eb6d..99fbbf0`. There are 49 files with 2002 insertions and 306 deletions.
- Every repro used synthetic fixtures under `/tmp/aek-review/`.

## Summary

The branch makes real improvements over the baseline, and I found no regression that leaves a
path worse than it was at `186eb6d`:

- REAL eval now refuses permission bypass and host execution unless the operator explicitly asks for them.
- Docker confinement works, including timeout cleanup.
- Linked evidence files are refused.
- Opt-in cache reuse is off by default.
- Apply requires an operator SSH signature with an external one-use ledger.

I confirmed that three claimed regressions fail on base logic.

The adversarial pass found two major issues. Neither is a regression and both have bounded scope:

- **The W05 grader can be forged.** The agent can produce a hidden-acceptance PASS without implementing anything, and no protected input changes. I reproduced this inside the Docker boundary.
- **The W07 strict-CI example trusts the policy file in the PR under review.** A PR that breaks code and rewrites `.aek/project.yaml` gets exit code 0.

Several W02, W03 and W04 claims are also overstated. W05 is already PARTIAL. W07 is marked
FIXED, so its claim needs a downgrade or a fix.

## Findings

### Major

**MAJ-1 (W05/G06): an agent can forge a hidden acceptance PASS, inside the Docker boundary too.**
`src/aek/eval/grading.py:344` grades on exit status only. `grader_inputs`
(`src/aek/eval/grading.py:371-378`) guards only a fixed list of config globs and `tests/**`.

- Repro: `/tmp/aek-review/test_repro_w05.py::test_agent_forges_hidden_acceptance_pass_in_docker`. It runs the real `DockerIsolation` with image `sha256:d002a041…`, and the acceptance command is `{python} -m pytest -q private_test.py` with a hidden oracle.
  - Case (a): the agent writes `pytest.py` containing `raise SystemExit(0)`. The `-m` flag puts `/trial` first on `sys.path`, so this file shadows the real runner.
  - Case (b): the agent writes `solution.py` containing `import os; os._exit(0)`, which exits at import time.
- Result for both cases:
  - `acceptance_status: PASS`, `first_pass_success: True`, `protected_inputs_changed: []`
  - `task_completion_rate == 1.0`, although `clamp()` was never implemented.
- Impact: the summary metrics `task_completion_rate`, `hidden_regression_rate` and `gate_false_pass_count` can be gamed by a reward-hacking agent. The report sentence "rejects changes to protected grader inputs" is literally true, but readers will take it as grader integrity.
- Not merge-blocking, because W05 and G06 are PARTIAL and the smoke claims plumbing only. **This must be fixed before any live paired pilot.** Possible fixes:
  - Run graders with `python -I`/`-P` or a safe-path launcher.
  - Require positive confirmation from the hidden test: a nonce printed by the oracle, or a JUnit report checked for the expected test count.
  - Add a guard for new top-level modules that shadow runner names.

**MAJ-2 (W07/G09/G10): the strict-CI example reads the policy from the PR under review.**
`examples/team-ci/verify.py:20-37` runs `aek plan/verify -C <project>`, which loads the
candidate commit's `.aek/project.yaml`. `docs/team-adoption.md:34` says to use "an
operator-controlled copy of the script, the lock and the policy", but the script has no way to
supply an external policy. `.aek/` is also filtered out of the changed-file scope, so a policy
edit never escalates the route.

- Repro: `/tmp/aek-review/ci_repro.sh` builds a synthetic repo with a required test check.
  - A PR that only breaks `app.py` gets rc=1 (correct).
  - The same PR that also replaces the check with `true` gets **rc=0**, overall PASS.
  - If the PR removes all checks instead, the result is rc=2 (fail-closed), which is good.
- Impact: as written, the example's required CI gate can be bypassed by the change it gates. The fix is small: load policy from the trusted base commit, or refuse when `.aek/project.yaml` differs between base and HEAD.
- Until fixed, W07 should read **PARTIAL**, and the runbook should require CODEOWNERS or branch protection on `.aek/`.

### Minor

**MIN-1 (W02/G03): some inputs that change a cacheable outcome are not fingerprinted.** Repro: `/tmp/aek-review/test_repro_w02.py`. Both cases below are reproduced; the cached run returns rc=0 and the `--strict` run returns rc=1.

- Watched files ignored by Git. `list_repo_files` uses `--exclude-standard` (`src/aek/packs/engineering/git_scope.py:90`), so a `watch_paths` entry matching an ignored file, such as `local.cfg`, is silently never hashed.
  - `docs/INSTALL.md` says ignored files make a check "unsuitable for reuse", but the code accepts the declaration without warning.
  - Suggested fix: when a watch glob matches an ignored path, refuse `aek:cacheable`.
- Installed external modules (site-packages, or a fixed `PYTHONPATH` directory). Upgrading a dependency without touching a manifest reuses a stale PASS.
  - `cache_toolchain` hashes only executable files (`gates.py:155`), and entry-point scripts such as `pytest` do not change when their package changes. The docs instruction to "include transitive tools" therefore cannot be followed for packages.

Opt-in reuse stays safe by default: no `cache_toolchain` means no reuse. The whole environment
is hashed, so in practice reuse rarely triggers across shells. Legacy evidence migration is
honest: old receipts read as stale. `HARDENING-REPORT.md` should state these two limits
instead of saying FIXED without qualification.

**MIN-2 (W02): secret scrubbing misses common credential names.**
`src/aek/quality/runner.py:21` requires `_`/start before the keyword and `_`/end after it.
Repro `test_common_credential_names_not_scrubbed`: the values of `PGPASSWORD`, `DATABASE_URL`,
`MYSQL_PWD` and `GH_PAT` appear verbatim in `evidence.json`. `AWS_SECRET_ACCESS_KEY` and
`GITHUB_TOKEN` are scrubbed. `CREDENTIALS` (plural) also does not match. This is not a
regression; base had only pattern redaction. The report's "common credential variable names"
(`HARDENING-REPORT.md:112`) overstates the coverage.

**MIN-3 (W05): some infrastructure failures still abort the run or are misclassified.**

- `harness.py:494` catches only `OSError`/`TrialLaunchError`. `DockerIsolation.run` raises `ValueError` when cleanup is unconfirmed (`execution.py:148`). `_control` and `run_git` raise `TimeoutExpired` at 15 s and 60 s (`execution.py:100`, `:36`).
- Repro `test_infra_valueerror_discards_whole_run`: a completed native trial is discarded and no `eval-run.json` is written. This fails closed, which is acceptable, but it contradicts "retains infrastructure failures".
- In the grader, a `docker create` timeout is caught at `grading.py:359` and recorded as acceptance **FAIL**, not NOT_RUN. That counts an infrastructure fault against the agent.

**MIN-4 (W03): `--allow-local-approval` on rollback runs no verifier.** At
`src/aek/improve/loop.py:806`, `outcome --revert --allow-local-approval` proceeds with no
verifier call. `docs/self-improvement-loop.md` says a "repository-local verifier is available"
for this path. Either run `policy.approval_verifier` there or document it as unauthenticated
local rollback. Rollback is lower risk, and the baseline had no rollback authorization at all.

**MIN-5 (W03): the repository binding is a hash of the absolute path** (`loop.py:572`). It does
not identify the repository. Clones at the same path on different machines, such as CI runner
paths, share the binding. Replay is then stopped only if both use the same ledger, and the
ledger lives next to `allowed_signers` (`approval.py:77`). Bounded by documented operator
custody. Consider binding the HEAD commit or the remote URL plus the root commit.

**MIN-6 (W04/G05): the `workflow` and `quality_gates` capabilities can never fail, and the claim of tested invocation is overstated.**

- Both capabilities default to `"supported"` for every adapter (`src/aek/adapters/base.py:69-70`), so requiring them can never fail.
- `test_adapter_invokes_shared_workflow_and_gate` checks that the rules text contains `aek plan`/`aek verify`. It then calls the AEK CLI directly, without going through any adapter or agent.
- `HARDENING-REPORT.md:57` says "Actual workflow and quality-gate invocation were independently exercised", which overstates this. It should say that projection, idempotency, doctor, and AEK CLI execution were exercised offline, and that the agent following the rules was not.
- Required-capability enforcement on init, sync and doctor is correct. `init --force` overwrites the config, so it is an explicit reset rather than a bypass.

**MIN-7 (W06): `run_git` now imposes a hard 60 s timeout** (`execution.py:36`) on fixture `fetch` and `worktree add`, which had no timeout before. It also strips `HOME` and all non-runtime environment variables. A large fixture can now abort the run with an uncaught `TimeoutExpired`. Hooks are disabled through `core.hooksPath=<devnull>`, which is equivalent to the old `--no-verify`, and Windows CI passed.

### Nits

- N1: Containers set `--pids-limit 128`, but have no `--memory`/`--cpus` limit (`execution.py:113`). An agent can exhaust the Docker VM.
- N2: `CODEX_UNVERIFIED_REASON` (`src/aek/adapters/codex.py:30`) is stale now that `CODEX_LIVE_VERIFIED = True`.
  - Codex was flipped to VERIFIED on a local discovery-only smoke test, and no transcript is committed.
  - Claude Code still reports VERIFIED in `doctor` from historical evidence, while this round's report says LIVE_NOT_VERIFIED. The report should say which applies.
- N3: `approval-request` emits an opaque digest. The operator cannot see what they are signing unless they recompute it in a trusted checkout. The docs say to review first; consider printing the bound fields beside the digest.
- N4: Authority files are checked only for group/other write bits. Ownership is not checked, and Windows has no checks at all. A same-UID agent outside the worktree could edit `allowed_signers`. This is documented ("separate operating-system authority"), and the docs are honest about it.
- N5: Pre-push incident restoration verifies: `hardening/aek-production` is at `84279a1`, the remote is at `99fbbf0`, `core.bare=false`, and `main` is at `186eb6d`. The reflog shows about 19 stray fixture "init/adopt aek" commits between 21:11 and 21:12. They are now unreachable and were not pushed.
  - The repo-local `.git/config` carries `user.name`/`user.email` overrides equal to the global values.
  - The report should list the exact keys altered and restored, and say whether those repo-local `user.*` entries existed before the incident.
- N6: In `--allow-unisolated` mode, an agent process that calls `setsid` escapes the process-group kill and could race host-side hidden-file injection. This mode is explicitly trusted and documented as best-effort.

## Answers to the review questions

1. **W01:** No default path reaches host execution or bypass. The CLI (`cli.py` `_execute_eval`), `run_eval` and `AgentRunRequest.execute` each enforce this independently.
   - Evidence reads reject a symlinked `.aek`, task directory or `evidence.json`. The base read the outside file (confirmed). Hardlinks cannot cross the container mounts.
   - There is no check-to-read TOCTOU in Docker mode, because the container is removed before any host read.
   - The grader runs in its own offline container with a read-only workspace and `.git`. Timeout cleanup was verified live (`docker rm -f`, no leftover `aek-eval-*`).
   - Fixture refusals (Git symlinks, submodules, `.aek/` including case and trailing-dot variants) run before host setup. I found no other fixture input that host setup executes, since global and system Git config are disabled and the repo is freshly initialized.
   - Remaining gaps: MAJ-1 (grader integrity, not containment) and N1.
2. **W02:** See MIN-1 and MIN-2. The environment, command, cwd, shell, interpreter, declared tools, watched modes and link targets, and manifests are covered. A recheck after the run demotes a PASS to NOT_RUN if inputs changed during it.
3. **W03:**
   - Workspace content cannot forge, replay or redirect an approval:
     - The signature covers repo-path, proposal-bytes, diff, policy (excluding the verifier command), evaluation-bytes, identity and decision digests.
     - The ledger records each authorization with `O_EXCL` before mutation.
     - Rollback uses a separate digest bound to the commit and outcome evidence.
   - `ssh-keygen` runs from an absolute path with an argv list, so there is no shell. `-I <identity>` consumes the next argv, so a leading `-` is safe.
   - Identity confusion is bounded by `allowed_signers` principal patterns, which are under operator control.
   - Local fallback: see MIN-4.
4. **W04:** There is no sync/doctor bypass. On whether invocation was tested, see MIN-6: it covers projection and AEK CLI execution, not agent invocation. LIVE_NOT_VERIFIED for Claude Code, Copilot and Generic is honest in the report; see N2 for the `doctor` inconsistency.
5. **W05:**
   - Arm-order rotation is correct (`harness.py` offset rotation).
   - The summary adds complete-evidence counts.
   - Launch failures are retained, but other infrastructure failures are not (MIN-3).
   - Grader input protection is bypassable (MAJ-1).
   - The offline smoke supports PARTIAL as a plumbing claim only, with zero model calls. It must not be read as evidence of grader strength.
6. **W06/W07:** The shared Git path disables hooks and fsmonitor, uses UTF-8, and sets a timeout. The timeout and the stripped environment are a minor behavior change (MIN-7). The hash-lock script is sound but needs Python 3.11 or later (`hashlib.file_digest`). For the CI example, see MAJ-2. The Windows wheelhouse and lifecycle drill was not run.
7. **Tests:**
   - No assertions were weakened beyond contract changes that are documented and intended: cache off by default changes `cached` from True to False, and v1 evidence is now stale/PARTIAL by design. Unsafe defaults in test controls moved to `plan` with explicit `allow_unisolated=True`.
   - New skips are gated on the environment only. The CI log for the exact SHA shows the Docker tests **PASSED** on ubuntu-latest/3.11 (`376 passed, 3 skipped`) and SKIPPED elsewhere.
   - I confirmed three claimed regressions fail on base (see below).
8. **Report accuracy:** G01–G07, G09 and G10 are correctly PARTIAL, and G08 PASS is backed by local results plus the 6/6 CI run on `99fbbf0`. The overclaims are W07 FIXED (MAJ-2), the W04 invocation sentence (MIN-6), W02 scrubbing (MIN-2) and W02 FIXED without stated limits (MIN-1). Pre-push incident disclosure is adequate apart from N5. A PARTIAL overall verdict is correct.

## Required before merge

These are documentation edits only, made by amending the local commit `84279a1`:

1. W07: change to PARTIAL, or fix `verify.py`. Document the MAJ-2 limit and require CODEOWNERS on `.aek/`.
2. W05/G06: add MAJ-1 as an explicit open item that blocks any live paired pilot.
3. Correct the W04 invocation sentence (MIN-6) and the W02 scrubbing and cache-limit wording (MIN-1, MIN-2).

## What I verified myself

All runs used a login shell with `PYTHONPATH=src` and framework Python 3.14. Docker engine
29.8.1 was running.

- Targeted suites on the candidate: `tests/test_eval_execution_boundary.py`, `test_eval_grader_integrity.py`, `test_eval_smoke_pilot.py`, `test_verification_cache_contract.py`, `test_adapters.py` and `test_improve_loop.py`.
  - Command: `AEK_TEST_DOCKER_IMAGE=AEK_TEST_DOCKER_PILOT_IMAGE=sha256:d002a041…be2a`.
  - Result: **161 passed, 0 skipped**, including the live Docker confinement and timeout test, the 10-trial Docker smoke, and the real `/usr/bin/ssh-keygen` sign/verify approval tests.
- Base-failure spot checks: candidate tests run against the `186eb6d` source, exported with `git archive` to `/tmp/aek-review/base`. All three failed at the expected point.
  - `test_undeclared_environment_dependency_cannot_return_cached_pass` failed with `assert 0 == 1`: base reused a stale cached PASS.
  - `test_grader_input_changes_and_failed_runner_are_retained` (kwarg removed) failed: base aborted the run with `OSError`.
  - Linked evidence test failed: base `collect_aek_evidence` returned `{'sentinel': True}` from the outside file.
- Reviewer repros:
  - `/tmp/aek-review/test_repro_w02.py`: 3/3 reproduce MIN-1 (ignored watched file, external module) and MIN-2.
  - `/tmp/aek-review/test_repro_w05.py`: 3/3 reproduce MAJ-1 (two cases, both in Docker) and MIN-3.
  - `/tmp/aek-review/ci_repro.sh`: reproduces MAJ-2 (rc=1 for the broken change; rc=0 with the PR-weakened policy; rc=2 with all checks removed).
- CI: `gh run view 48059116879` shows conclusion `success`, headSha `99fbbf0320fc…`, and 6/6 jobs passed. The log confirms the Docker tests PASSED on ubuntu/3.11 and SKIPPED on the other jobs.
- Git state was inspected read-only (see N5).
- Code read in full for the following diffs: `eval/{execution,harness,grading,runners,report,spec}.py`, `cli.py`, `packs/engineering/gates.py`, `quality/{gates,runner}.py`, `improve/{approval,loop,cli,evidence,gitops}.py` and `heldout.operator_paths`, `adapters/*`, the CI workflow, the Dockerfile, `examples/team-ci/*`, and `docs/{INSTALL,team-adoption,self-improvement-loop}.md`.

## NOT_VERIFIED

The following must remain NOT_VERIFIED after merge:

- Full test suite: I did not rerun it. I rely on the coordinator's 377 passed / 2 skipped and the CI 6/6 run.
- Authenticated, model-backed agent execution inside the sandbox. The offline boundary cannot reach model APIs, so live runs need `--allow-unisolated`, which means host execution.
- Docker isolation on Windows and macOS CI runners. Docker tests run only on ubuntu/3.11 in CI and locally on macOS.
- Live effectiveness, productivity, token and cost, and the operator-side strength of the black-box grader (see MAJ-1).
- Production key custody, separation of operator OS accounts, and operator approval permission checks on Windows. The posix-only mode checks were not exercised on Windows by me.
- Live adapter verification for Claude Code, Copilot and Generic. The Codex and Antigravity live smokes are the implementer's evidence only; I did not reproduce them.
- The wheelhouse install, upgrade and rollback drill: not rerun by me, and not run at all on Windows.
- The docs commit `84279a1`: local-only and not pushed. I did not verify its content against a pushed state.

AEK-HARDENING-REVIEW-DONE PASS-WITH-NOTES

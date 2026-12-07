# IMPROVE-LOOP report — gated self-improvement loop

- Branch: `claude/improve-loop` (base `main` @ `e435dc5`). Implementation commit: `58b9ad4`.
- Lane: Claude Opus implementation lane. Not merged. Coordinator verification and the Codex review
  are still pending. This report is not a self-PASS.

## Design decisions and reasons

1. **The loop consumes eval runs; it does not run agents.** `evaluate` and `outcome` take
   `eval-run.json` files from the existing `aek eval` harness: baseline on HEAD, candidate on a
   worktree with the diff applied. This reuses the harness's isolated worktrees, held-constant
   controls and grading without changing its contract. The loop also requires matching controls
   and task sets between baseline and candidate.
2. **Protected paths are hard-coded, not configurable.** `PROTECTED_GLOBS` in `policy.py` covers
   Base core, quality, eval/graders, the improve package, adapters, CLI, schemas, every `*.py`,
   `pack.yaml`, verifiers/signers/approvers, held-out paths, eval fixture manifests, tests, CI and
   all of `.aek/`. Policy can only narrow the allowlist. A configurable denylist would let a
   proposal widen its own permissions through the policy file.
3. **The diff parser tracks hunk lengths, and git confirms the paths.** A naive parser can be
   fooled by a `---/+++` header hidden inside a hunk. The parser therefore treats lines after a
   hunk's declared length as headers, and `git apply --numstat -z` must report the same path set
   at screen and at apply.
4. **The annealing round comes from memory, not from the proposer.** The round number is
   1 + the distinct proposals on the same target since its last *confirmed* improvement, so a
   proposer cannot reset its budget by renaming the attempt.
5. **The held-out store lives outside the repo and is locked by hash.** Loading checks the store
   against `.aek/improve/heldout.lock.json`, so tampering or staleness is detected. Leakage
   reasons report only counts. Evaluation keeps held-out results to one boolean floor (the
   geometric-mean aggregate scalar is the only number derived from held-out data). Intake and
   non-held-out suites refuse runs that contain held-out task ids.
6. **Noise floor:** max(`min_noise_floor` = 0.05, largest |A/A paired effect| across ≥2 repeat
   runs of the unchanged pack). Screening fails if no floor exists. To be eligible, the observed
   effect must exceed the floor **and** the 95% CI lower bound must be above 0. With fewer than
   2 paired tasks the CI is maximal, so the effect can never pass.
7. **Infra-error trials count as failures.** Excluding them would let a regression task that
   crashed silently pass the veto.
8. **Approval reuses the Base verifier protocol.** The request has the same stdin keys as
   `core/runs.py::_verify_decision` (plus `run_id`) and expects `{"accepted": true}` on stdout.
   This means the design pack's `git-ssh-tag` verifier can plug in. The digest binds
   `proposal_id`, the diff SHA-256 and the `evaluation.json` SHA-256. Apply re-runs the verifier.
   A verifier refusal (signature not yet present) can be retried. An owner `reject` is final.
9. **Memory is append-only.** It is JSONL with `O_APPEND`, a SHA-256 hash chain, schema
   validation on every read, and no update or delete API. Each event appends a full snapshot,
   and rejected, vetoed and refused proposals are recorded. `latest_by_proposal` and `relevant`
   give later proposers evidence-aware history. `removal_candidates` feeds the pruner.
10. **Apply does not bypass the user's git hooks.** It commits only the touched paths
    (`git commit -- paths`) and refuses if those paths are dirty.
11. **Imports stay lazy.** `aek.improve/__init__` resolves names lazily (PEP 562) and the
    exceptions live in `errors.py`. The existing contract test
    `test_eval_decoupled_from_runtime_core` (runtime CLI must not import `aek.eval`) caught an
    eager import, and this fixes it.
12. **Graduation uses a ledger.** `.aek/improve/graduations.json` overrides suite tags, so
    fixture YAML is not rewritten and comments are not lost. The new task fields are optional
    with backward-compatible defaults, and `counterpart` must exist with the opposite polarity.

## Module map

| File | Responsibility |
| --- | --- |
| `src/aek/improve/policy.py` | Protected globs, allowlist, strict glob matcher, annealed `EditBudget`, thresholds, `policy.yaml` loader |
| `src/aek/improve/proposal.py` | Proposal schema validation, unified-diff parser, path / budget / complexity checks |
| `src/aek/improve/heldout.py` | Out-of-repo held-out store, hash lock, deterministic leakage scan, `LeakageCritic` protocol, `CommandCritic` |
| `src/aek/improve/stats.py` | Per-task outcomes, pass@k, pass^k, paired effect + CI, noise floor, geometric mean |
| `src/aek/improve/intake.py` | Failure bundle from evolve runs (refuses held-out runs) |
| `src/aek/improve/gates.py` | `screen`, `evaluate` (controls → veto → floors → aggregate → effect), `evaluate_removal`, `blind_compare` |
| `src/aek/improve/approval.py` | Digest + Base-protocol verifier call |
| `src/aek/improve/memory.py` | Append-only hash-chained memory, annealing round, relevant history, removal candidates |
| `src/aek/improve/loop.py` | Orchestration: noise, screen, evaluate, decide, apply, outcome (rollback), proposer view |
| `src/aek/improve/graduation.py` | Capability → regression graduation ledger, should/should-not balance report |
| `src/aek/improve/cli.py`, `errors.py`, `__init__.py` | `aek improve` verbs, exceptions, lazy public API |
| `src/aek/assets/schemas/improve-{proposal,memory-record,failure-bundle}.schema.json` (+ `contracts/` mirrors) | JSON Schemas |
| `src/aek/eval/spec.py` | Additive optional task fields `suite`, `polarity`, `counterpart`, `reference_solution` |
| `src/aek/cli.py` | Registers `aek improve` (4 lines) |
| `docs/self-improvement-loop.md` | Design, trust boundaries, threat model, cited sources, runbook |

## Invariant test evidence (`tests/test_improve_loop.py`, 36 tests)

Each invariant was also **mutation-checked**: I disabled the gate in the source, confirmed its
test fails, then restored the source.

| Invariant | Test(s) | Mutation → result |
| --- | --- | --- |
| Proposal touching Base/validators/approval/graders/held-out/loop state → rejected | `test_protected_or_non_allowlisted_paths_rejected` (13 paths), `test_protected_proposal_is_rejected_and_recorded`, `test_header_smuggled_inside_hunk_is_refused` | `is_protected → False`: 2 failed |
| Proposal referencing held-out content → rejected at screening | `test_heldout_leak_rejected_without_echoing_heldout_content`, `test_model_critic_can_veto_and_missing_store_fails_closed`, `test_heldout_store_inside_repo_or_tampered_is_refused` | deterministic hits → 0: 1 failed |
| Apply without valid signed approval → refused | `test_apply_without_valid_signed_approval_is_refused` (no decision, no signature, wrong signer), `test_no_verifier_configured_refuses_and_tampered_evaluation_refuses_apply`, `test_cli_screen_and_memory` (exit 4) | apply status check removed: 1 failed; verifier `accepted` check removed: 1 failed |
| Regression veto beats evolve gain | `test_regression_veto_beats_evolve_gain` (effect > 0.5 still vetoed), `test_heldout_floor_drop_vetoes` | regression floor → True: 1 failed |
| Effect below noise floor cannot pass | `test_claimed_effect_below_noise_floor_cannot_pass_screening`, `test_observed_effect_below_noise_floor_cannot_pass_evaluation`, `test_no_noise_floor_fails_closed` | claimed-effect check removed: 1 failed; observed-effect check removed: 1 failed |
| Memory append-only; rejected/failed recorded | `test_memory_is_append_only_and_tamper_evident`, status sequences asserted in the e2e and unsigned tests | hash check removed: 1 failed |
| Held-out content never in proposer-visible artifacts | e2e test scans the failure bundle, every file under `.aek/`, and the proposer view for the held-out id and prompt text; `test_intake_refuses_runs_with_heldout_tasks` | intake guard removed: 1 failed |

End-to-end synthetic loop tests:

- `test_end_to_end_good_proposal_flows_to_apply_and_memory`: intake → noise → screen →
  evaluate (eligible, CI lower bound above the floor, pass^k reported) → owner signature →
  decide → apply (one commit touching only the skill file) → outcome confirmed. Memory sequence:
  screened, eligible, approved, applied, confirmed (retain). The annealing round resets.
- `test_post_apply_regression_surfaces_and_performs_rollback`: the revert command is surfaced,
  `--revert` restores the file, and the proposal is listed as a removal candidate.
- Also covered: cheating paths, leaking proposals, an unapproved apply, the regression veto,
  the noise floor, held-constant controls, edit-budget annealing, the complexity budget,
  evidence citations, pass@k vs pass^k, blind compare, CLI exit codes, and graduation with
  should/should-not counterpart validation.

## Verification

| Check | Result |
| --- | --- |
| Full suite, Python 3.14.7 (login shell, `PYTHONPATH=src`) | **227 passed** (191 pre-existing + 36 new), 0 failed |
| Full suite, Python 3.11 (temporary venv with declared deps) | **227 passed** |
| `ruff check src tests` | clean |
| `mypy src/aek` | clean (57 source files) |
| `python3.11 -m compileall` on new/changed files | OK. No PEP 701 f-strings. Text writes use `encoding="utf-8"` and `newline="\n"`. Artifacts record POSIX paths. |
| GitHub CI | NOT_RUN (branch not pushed) |

Environment note: the framework Python 3.14 did **not** have `rfc3339-validator` installed, even
though the task said it was. Without it, the baseline had 1 failure
(`test_malformed_run_state_is_rejected_before_pack_validation`). I installed the declared
dependency with `pip`, and the baseline became 191/191 before any change.

## Back-pressure checklist

- **Diff budget: EXCEEDED.** 3,010 inserted lines across 25 files, against ~2,500 lines / 30
  files. The file count is within budget; lines are about 20% over. Breakdown: about 2,170
  lines of package code, 537 lines of tests, 186 lines of schemas plus a 186-line `contracts/`
  mirror (required by `test_bundled_schemas_match_contracts`), and 120 lines of docs. I
  compacted the schema formatting (840 → 372 lines). Cutting further would mean dropping
  required features or invariant tests, so the overage is flagged for the coordinator instead.
- Only specific paths were added with `git add`; no `-A` and no `__pycache__`.
- No gate was weakened and no existing assertion was deleted. `tests/test_schemas.py`'s pinned
  schema list was **extended** with the 3 new schema names, because the contract legitimately
  grew.
- Pre-existing bug found, not fixed (outside the additive scope): `aek.core.glob.posix_glob_match`
  / `_compile_glob` call `.lstrip("./")`, which strips the leading dot from patterns and paths.
  As a result, `.aek/**` and `.github/**` never match dot-directories. The improve policy uses
  its own strict matcher so it is unaffected. Base callers that use dot-prefixed globs may be.

## NOT_VERIFIED (needs owner budget or data)

- Proposal quality from a live proposer model. Only a stub proposer was used, and no LLM client
  is embedded by design.
- Long-horizon drift and annealing behaviour over many real rounds.
- Real held-out curation. Tests use a synthetic one-task store.
- A real SSH-signed owner approval for an improve proposal. Only a fixture verifier that checks
  an out-of-band signature file was used. The `git-ssh-tag` verifier lives in the design pack
  and was not wired here.
- Live paired eval runs feeding `evaluate` and `outcome`. Tests use schema-valid synthetic
  eval runs.
- The model-based leakage critic (`CommandCritic`). Only the interface is tested, with a stub.

AEK-IMPROVE-LOOP-DONE 58b9ad4

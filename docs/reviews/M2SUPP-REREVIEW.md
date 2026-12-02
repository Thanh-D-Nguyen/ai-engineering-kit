# M2-supplement re-review: P1-1 fix

**CHƯA ĐẠT**

- **Reviewer:** Claude Code (Opus 5.5). I wrote the original review (`docs/reviews/M2SUPP-REVIEW.md` on `claude/aek-m2supp-review` @ `a28407c`). I did not implement the fix.
- **Reviewed:** `codex/aek-m2supp` @ `2b83697` ("Reverify recorded decisions before relying on them") against base `3961c4f` (`git diff 3961c4f...HEAD`: 5 files, +150/−43). I also read `M2SUPP-FIX-REPORT.md`.
- **Result:** my exact P1-1 repro is fixed. The resume half of P1-1 is closed, and so is the forged-receipt variant of the cross-run half. The receipt mechanism is gone, and M2-era decisions still resume. **But one residual variant of the cross-run half of P1-1 is still open (P1-1-R below).** A forged upstream `state.json` can claim a *different* enabled pack whose decision step declares no verifier. That record then authorizes cross-run consumption with **0 verifier calls**. The threat model, the outcome, and the "cannot be used as an `approval_ref`" expectation are the same as P1-1, so I cannot pass P1-1 yet. The fix is small (see "What closes it").
- **Not failed over:** the 5 deferred P3 notes from the first review (P3-4 `role` is planned for the design-pack milestone). Approver identity strength remains out of scope.

## Environment and gates I re-executed

macOS (Darwin), Homebrew Python 3.14.6 and 3.11.15. I used the same venvs as the first review (`/tmp/aek-rev-venv-<ver>`), with `PYTHONPATH=<worktree>/src` and the venv `bin/` on `PATH`.

| Check | Result |
| --- | --- |
| Focused: `pytest -q tests/test_m2_supplement.py tests/test_v1_compat.py tests/test_runs_engine.py tests/test_cli_run.py tests/test_packs_loader.py tests/test_schemas.py tests/test_cli_packs.py tests/test_config_packs.py` | **PASS**: 96 passed on 3.14.6 and 96 passed on 3.11.15 |
| Full `pytest -q` | **PASS**: 179 passed on 3.14.6 (339 s) and 179 passed on 3.11.15 (333 s) |
| `ruff check src` · `ruff check examples/fixture-design-contracts tests/test_m2_supplement.py` | **PASS**: `All checks passed!` (both) |
| `mypy src/aek --ignore-missing-imports` | **PASS**: `Success: no issues found in 43 source files` |
| `git diff --check 3961c4f...HEAD` | **PASS**: exit 0 |
| `git diff --stat 3961c4f -- tests ':(exclude)tests/test_m2_supplement.py' pyproject.toml contracts src/aek/assets` | **PASS**: empty. There are no schema or dependency changes, and no other test file was touched. |
| `grep -rn "decision-\|_receipt\|receipt" src/` | Only `evidence.schema.json` description strings remain, and they are unrelated (the v1 evidence "receipt"). No code writes or reads `decision-*.json`. |

## P1-1 adjudication

### Repro 1: the exact forged-receipt repro (`r1_forged_receipt.py`). Fixed.

**Which tree it ran against.** I copied `/tmp/aek-rev-repros/` to `/tmp/aek-rerev-repros/`. In that copy I changed only `common.py`, setting `REPO` to **this worktree (`aek-m2supp-rereview` @ `2b83697`)**. `r1_forged_receipt.py` is byte-identical to the original (`diff` exit 0). I confirmed `aek.__file__` resolves inside this worktree. As cross-checks, I also ran the coordinator's corrected copy `/tmp/aek-rev-repros-fix/` against the `aek-m2supp` worktree (`2b83697`, clean). For the control, I ran the original copy against the old tree (`aek-m2supp-review` @ `a28407c`, whose `src/` and `examples/` are identical to `3961c4f`).

| Tree / Python | 1. upstream run | 2. `aek decide`, refusing verifier | 3. resume after forged state + receipt | 4. downstream cross-run consume |
| --- | --- | --- | --- | --- |
| `2b83697` (this worktree), 3.14.6 | exit 3 `blocked_on_decision` | exit 1, 1 verifier call | **exit 3 `blocked_on_decision`**, `published.txt` absent, **1 verifier call during resume** | **exit 1 `failed`**, `consumed.json` absent |
| `2b83697` (this worktree), 3.11.15 | same | same | same | same |
| `2b83697` (`aek-m2supp`, coordinator's copy), 3.14.6 | same | same | same | same |
| control: `3961c4f` src (old tree), 3.14.6 | exit 3 | exit 1, 1 call | exit 0 `completed`, `published.txt` present, 0 verifier calls | exit 0 `completed`, `consumed.json` present |

This matches the coordinator's evidence. I re-executed it rather than relying on that evidence.

### Repro 2: M2-era back-compat (`r3_compat.py`). PASS.

I extracted base `7feb533` with `git archive`. Base source ran a `tool → decision → tool` workflow that has no verifier, giving exit 3 `blocked_on_decision`, hash `15bdaca8ae47`. I then ran `aek decide approve` with base source, getting exit 0. It wrote no receipt; the run dir holds only `state.json` and `make.evidence.json`. Next I ran `aek run` with **`2b83697` source**: exit 0 `completed`, same hash `15bdaca8ae47`. Steps without a verifier keep M2 semantics (`_decision_is_verified` returns `True` when `_verifier(step) is None`).

### Repro 3: pack-swap forgery on the cross-run path (`r4_pack_swap.py`, new). **Still bypasses.**

Setup (`/tmp/aek-rerev-repros/r4_pack_swap.py` and `plainpack/`): the fixture project also enables a second local pack, `plain-approval`, using a legitimate M2-shaped workflow `plain = [make (tool), ok (decision, no verifier)]`. The fixture verifier is replaced with one that logs each call and always refuses.

1. `design-source` runs as `upstream`. It builds `design.json` and stops at exit 3 on `approve-design`.
2. Without running any verifier, `.aek/runs/upstream/state.json` is overwritten to claim `pack_id=plain-approval`, `workflow=plain`, and the correct `workflow_hash`. The forger computes these with `_identity` from the enabled pack, which is public data. The forged step records are built with the engine's own `_new_step`. `make` is `completed` with `outputs_fingerprint {"design.json": D}`. `ok` holds `{"decision": "approve", "by": "nobody", "artifact_digest": sha(fp), "approval_ref": "approve-design:<set-sha>"}`. There is no `verification` and no receipt.
3. `aek run --workflow fixture-design-contracts:design-consumer --run downstream`.

| Tree | Result |
| --- | --- |
| `2b83697`, 3.14.6 | **exit 0 `completed`, `consumed.json` present, 0 verifier calls** |
| control: `3961c4f` src, 3.14.6 | exit 1 `failed`, `… has no matching approval for approval_ref 'approve-design:0afffc6c…'`. The old code required a receipt for every decision on this path. It was forgeable (P1-1), but this exact state-only forgery was refused. |

### Answers to the packet's questions

1. **Is a recorded decision on a verifier-declared step approved only after the verifier is re-invoked and accepts, on resume and in `_reference_digest`?** **Yes on resume.** `execute_run` computes `approved` through `_decision_is_verified`. That function takes the command from the `StepSpec` of the run's own pack, which is checked against state by `_assert_identity`, and calls `_verify_decision` afresh. It applies to approvals and also to the terminal-reject short-circuit. **Only partly in `_reference_digest`.** When the upstream state really belongs to a verifier-declared workflow, the verifier is re-invoked (repro 1, step 4). However, *which* spec, and so *whether* a verifier applies at all, is chosen from `upstream["pack_id"]`/`upstream["workflow"]` in `state.json`. `_assert_identity` only checks that the state is self-consistent with whatever enabled pack it names. The consumer's reference `{run, artifact, sha256, approval_ref}` pins neither the upstream pack or workflow nor the approving step, and `_reference_digest` compares the stored `approval_ref` string without deriving it from the spec step. So the verifier is effectively selected by `state.json`. That is the P1-1-R finding below.
2. **Is the receipt mechanism gone?** **Yes.** `_receipt_file`, `_has_receipt` and the `atomic_write_json(_receipt_file(...))` call are removed, and the now-unused `atomic_write_json` import is dropped. No code in `src/` references `decision-*.json`. Legacy receipt files on disk are inert: repro 1 plants one, and the engine still blocks and calls the verifier.
3. **Does an M2-era decision with no verifier still resume?** **Yes** (repro 2).
4. **Test-coverage gap: the committed regression test plants no receipt.** **Acceptable, recorded as a non-blocking P3 (P3-6).** No code reads receipts anymore, and repro 1 shows a planted receipt is ignored on `2b83697`. The receipt is therefore not a live control the test would need to defeat. What remains is a guard against someone later reintroducing a receipt trust path. To close it, in `tests/test_m2_supplement.py::test_current_verifier_can_refuse_a_recorded_decision`, after `_decide(...)` and before rewriting `verify_approval.py`, write the recorded decision to `_run_file(project, f"decision-{_digest([state['run_id'], state['workflow_hash'], state['steps'][1]['decision']])}.json")`, which is the legacy receipt name and content. Keep every existing assertion. All three parametrized cases must still give exit 3 or exit 1, with the refusing verifier receiving the request.

Other observations on the fix (no action needed): the `test_state_only_decision_does_not_unblock_or_authorize_cross_run` identity change (`fixture-reviewer` → `unauthorized-reviewer`) is a legitimate contract update and does not weaken the test. Under the fix, the pack verifier is the authority, and the fixture verifier correctly accepts `fixture-reviewer`. My first review predicted exactly this. The new "Decision artifacts changed." vs "Decision is missing valid approval." split is computed from `artifact_digest` rather than from verification, which is correct. `_finish_step` recomputes `_input_fingerprints`, so a cross-run consumer invokes the upstream verifier twice per dispatch. This is harmless but should be kept in mind for costly real verifiers.

## New findings

### P1-1-R: a cross-run approval can come from a forged upstream run that claims a different enabled pack whose decision step has no verifier

- **Where:** `src/aek/core/runs.py` `_reference_digest`. It resolves `pack = packs.get(upstream["pack_id"])` and `spec = lookup_workflow(pack.workflows, upstream["workflow"])` from the **upstream `state.json`**. It then accepts any `decision` record whose stored `approval_ref` string equals the consumer's, and `_decision_is_verified` returns `True` because the chosen step declares no verifier.
- **Repro:** repro 3 above (`/tmp/aek-rerev-repros/r4_pack_swap.py`). On `2b83697` the consumer gives exit 0, `consumed.json` is written, and there are 0 verifier calls.
- **Precondition:** the same writer-of-`state.json` threat model as P1-1, plus any second enabled pack with a decision step that has no verifier. Every M2-style approval workflow has that shape, so this is the normal case in mixed projects, not an exotic one.
- **Expected (from P1-1):** "a record not accepted by the verifier … cannot be used as an `approval_ref`." Here a record the verifier never saw authorizes consumption, and the forged record is not even on a step named `approve-design`.
- **Why it is P1-1 and not a new P2:** same attacker, same asset, same outcome. The only difference is that the forger picks the verifier-free spec instead of forging a receipt. The fix also removed the one (forgeable) check that refused this state-only form on `3961c4f`.

#### What closes it (minimal, no contract change to the reference shape)

In `_reference_digest`, for the matching decision record:

1. **Bind `approval_ref` to the spec, not to stored text.** Require `source["approval_ref"] == f"{step.id}:{decision['artifact_digest']}"`, where `step` is the `StepSpec` from the enabled pack. The existing stored-string comparison can stay as an additional check.
2. **Require a verifier for cross-run approval.** Require `_verifier(step) is not None`, so that a decision on a verifier-free step can never authorize cross-run consumption. Cross-run references are new in this supplement, so this does not break M2 back-compat: M2 resume semantics for verifier-free steps are untouched. *If the coordinator decides that cross-run references may deliberately point at verifier-free M2 approvals, that is a product decision. In that case item 1 alone is the minimum, and the residual exposure must be documented as accepted.*
3. **Committed regression test** in `tests/test_m2_supplement.py`: enable a second local pack in the test project whose workflow has a verifier-free decision step. Overwrite `upstream/state.json` to claim that pack/workflow, with a `completed` record whose output is `design.json` at the baseline digest and an `approve` decision carrying the consumer's `approval_ref`. Assert that `design-consumer` exits 1 with `has no matching approval`, that `consumed.json` is absent, and that a logging refusing fixture verifier recorded 0 calls or refused. Add a second case where `approval_ref` is reused from a decision on a differently named step.

Optional, stronger, and a contract change, so it is not required for this round: let the cross-run reference pin the upstream `pack:workflow` so `_reference_digest` never takes the pack choice from state.

### P3-6 (non-blocking): the regression test does not plant a legacy receipt

See answer 4 above for the exact test change. It is non-blocking because no receipt-reading code remains (verified by `grep`) and repro 1 exercises the planted-receipt case on `2b83697`.

## Remove / Simplify

- Nothing to remove. The receipt code is fully gone, and so is its import.
- When fixing P1-1-R, compute the expected `approval_ref` once from `step.id` and `artifact_digest` and compare against it. That lets the stored `decision["approval_ref"]` comparison become a consistency check instead of the authority.

## Deferred (unchanged, not failed over)

P3-1 … P3-5 from the first review remain deferred. One note on P3-5 (upstream read without the upstream lock): `_reference_digest` now runs the upstream verifier subprocess between reading and using the upstream state, which widens that window slightly. It is still non-blocking.

---

CI caveat: I did not check GitHub Actions. Even after P1-1-R is fixed and re-reviewed, the verdict can be at most PASS (pending CI) until the coordinator confirms Actions are green on the exact reviewed commit. For this round that commit is `2b83697`.

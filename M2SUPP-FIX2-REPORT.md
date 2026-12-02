# M2 supplement P1-1-R fix report

## Summary of fix

Closed the residual cross-run pack-swap bypass (P1-1-R) in
`src/aek/core/runs.py::_reference_digest` without changing the cross-run
reference contract (`{run, artifact, sha256, approval_ref}`) or M2
single-run resume semantics:

1. **Spec-bound `approval_ref` check:** Compute
   `expected_ref = f"{step.id}:{decision['artifact_digest']}"` once from
   the enabled pack's `StepSpec` and the recorded `artifact_digest`
   (which is verified against `_digest(record["inputs_fingerprint"])`),
   and require `source["approval_ref"] == expected_ref`. The stored
   `decision.get("approval_ref") == expected_ref` check remains as a
   consistency check rather than the authority.
2. **Verifier required for cross-run approval:** Require
   `_verifier(step) is not None` before accepting a decision record on
   the cross-run path, so a decision on a verifier-free step can never
   authorize cross-run consumption. Single-run M2 resume behavior in
   `execute_run` / `_decision_is_verified` is untouched.

No schemas, dependencies, or other source files were modified.

## Regression tests (`tests/test_m2_supplement.py`)

- Added `test_cross_run_refuses_pack_swap_and_reused_approval_ref` with
  three parametrized cases, each enabling a second local pack
  (`plain-approval`), replacing the fixture verifier with a logging
  refusing verifier, overwriting `.aek/runs/upstream/state.json` to
  claim `plain-approval:plain` with a `completed` step outputting
  `design.json` at the baseline SHA-256 and an `approve` decision
  carrying the consumer's `approval_ref` (`approve-design:<set_digest>`),
  and asserting that `design-consumer` exits 1 with
  `has no matching approval`, `consumed.json` is absent, and the fixture
  verifier recorded 0 calls:
  - `verifier-free-different-step`: verifier-free step `ok` (matches
    `r4_pack_swap.py`).
  - `verifier-free-same-step`: verifier-free step `approve-design`
    (isolates `_verifier(step) is not None`).
  - `verified-different-step`: verifier-declared step `approve-other`
    with an accepting verifier and matching verification metadata,
    reusing the consumer's `approval_ref` (isolates
    `source["approval_ref"] == f"{step.id}:{decision['artifact_digest']}"`).
- Verified all three cases fail (consumer exits 0 `completed`) when run
  against `2b83697` (`PYTHONPATH=<2b83697>/src`) and pass on the fixed
  tree.
- **P3-6:** Updated
  `test_current_verifier_can_refuse_a_recorded_decision` to plant the
  legacy decision receipt file
  `decision-{_digest([state['run_id'], state['workflow_hash'], recorded])}.json`
  with the recorded decision JSON after `_decide(...)` and before
  replacing `verify_approval.py`. All existing assertions are kept, and
  all three parametrized cases (`approve-resume`, `approve-consumer`,
  `reject-resume`) continue to exit 3 or exit 1 with the refusing
  verifier receiving the original request.
- No other pre-existing tests were modified.

## Reviewer repro before/after (`r4_pack_swap.py`)

Copied `/tmp/aek-rerev-repros/` into a scratch directory without altering
`r4_pack_swap.py` (`diff -u` confirmed byte-identical) and updated only
`common.py`'s `REPO` path:

- **Before tree:** clean `git archive 2b83697` snapshot
  (`aek.__file__` resolved to `<scratch>/tree-2b83697/src/aek/__init__.py`).
- **After tree:** this worktree
  `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-m2supp`
  (`aek.__file__` resolved to
  `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-m2supp/src/aek/__init__.py`).

| Tree | `r4_pack_swap.py` step 2 (downstream `design-consumer`) |
| --- | --- |
| Before (`2b83697`) | `exit 0 completed \| consumed.json exists: True \| verifier calls: 0` |
| After (`aek-m2supp`, fixed tree) | `exit 1 failed \| consumed.json exists: False \| verifier calls: 0` (`stop_reason`: `Step 'consume-design' could not verify inputs: Artifact 'design.json' from run 'upstream' has no matching approval for approval_ref 'approve-design:0afffc6c3de470f98697ee0fe8cce56dfe38ca7358d49b8cd6387a0460da19cf'.`) |

Additional smoke checks against this worktree (`aek-m2supp`) on Python
3.14.7:

- `r1_forged_receipt.py`: upstream resume exited 3 `blocked_on_decision`
  (`published.txt` absent, 1 verifier call during resume); downstream
  cross-run consume exited 1 `failed` (`consumed.json` absent).
- `r3_compat.py` (created run and verifier-free approval on `7feb533`,
  resumed on `aek-m2supp`): exited 0 `completed` with unchanged workflow
  hash prefix `15bdaca8ae47`.

## Local checks

Run from `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-m2supp`
with `zsh -l -c`, framework Python 3.14.7
(`/Library/Frameworks/Python.framework/Versions/3.14/bin/python3`), and
`PYTHONPATH=src`:

- `PYTHONPATH=src pytest -v tests/test_m2_supplement.py`: `20 passed, 1 warning in 2.49s`
- `PYTHONPATH=src pytest -q`: `182 passed, 1 warning in 92.84s`
- `ruff check src`: `All checks passed!` (exit 0)
- `ruff check src tests/test_m2_supplement.py examples/fixture-design-contracts`: `All checks passed!` (exit 0)
- `mypy src`: `Success: no issues found in 43 source files` (exit 0)
- `git diff --check 2b83697`: exit 0

## NOT_VERIFIED

- Python 3.11 / cross-version matrix and non-macOS OS environments
  (`NOT_RUN`; local runs used macOS + framework Python 3.14.7 only).
- GitHub Actions CI on the final commit (`NOT_RUN`; branch not pushed).
- Independent re-review of the final commit (`NOT_RUN`).
- Production approval verifier integration (`NOT_RUN`; local checks used
  the fixture verifier and test double scripts).

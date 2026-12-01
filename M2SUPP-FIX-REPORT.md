# M2 supplement P1-1 fix report

The run engine re-invokes the enabled workflow's declared verifier before
relying on a recorded approval or terminal rejection. A cross-run reference
resolves the upstream pack and workflow from the enabled packs, checks their
identity against the run, and uses the same verifier check before allowing
consumption. The verifier receives the recorded step ID, artifact-set SHA-256,
approver identity, and decision. Stored verification metadata is a
prerequisite for verifier-declared steps. Fresh acceptance is required.
Steps without a declared verifier continue to support base M2 decisions.

Removed receipt generation and validation. Existing receipt files are
ignored. No state schema changes were needed.

## Regression evidence

The review records that its forged-receipt reproduction on `3961c4f`
completed both runs with exit 0 without consulting the refusing verifier.
That result is from the review. The local before/after check instead recorded
decisions through `aek decide`, then changed the verifier to refuse the same
request.

| Scenario | Before, on `3961c4f` | After, on the fix |
| --- | --- | --- |
| Resume after approval | Exit 0, completed | Exit 3, blocked on decision |
| Consume an approved upstream artifact | Exit 0, completed | Exit 1, failed before consumption |
| Resume after rejection | Exit 4, terminal rejection | Exit 3, blocked on decision |

All three new regression cases failed against the old engine and passed
against the fix. The fixed-engine cases assert that the verifier received
the original request and neither publication nor consumption took place.
A separate upgrade check repeated all three cases with genuine receipts
written by `3961c4f` still present. It produced the same fixed-engine exit
codes and confirmed the verifier was invoked.

The base M2 compatibility script used `7feb533` to create a verifier-free
run and record its approval. The fixed engine resumed it to completion
with exit 0 and the same workflow hash (`15bdaca8ae47` prefix).

A cross-pack CLI smoke check completed with the upstream pack enabled
and returned exit 1 when the same upstream pack was disabled.

Existing test adjustments in `tests/test_m2_supplement.py`

- Renamed `test_decision_cannot_reuse_receipt_after_identity_is_changed`
  to `test_decision_is_reverified_after_identity_is_changed` to describe
  the current gate. Its behavior assertions are unchanged.
- Updated `test_state_only_decision_does_not_unblock_or_authorize_cross_run`
  to use an identity the fixture verifier refuses. Both original cases
  remain, with and without stored verification metadata.
- Extended `test_decide_records_verifier_acceptance_bound_to_artifact_set`
  to assert that a successful decision creates no receipt.

## Local checks

- `pytest -q tests/test_m2_supplement.py tests/test_runs_engine.py tests/test_cli_run.py tests/test_v1_compat.py`
  reported 51 passed on Python 3.14.6.
- Full `pytest -q` reported 179 passed in 96.55 seconds on Python 3.14.6.
- `ruff check src` and `ruff check src tests/test_m2_supplement.py`
  both exited 0.
- `mypy src` exited 0 with 43 source files checked.

## NOT_VERIFIED

- Exact forged-state-plus-receipt reproduction on the fixed tree
  (`NOT_RUN`). Local upgrade and regression checks used decisions
  recorded through the CLI, including genuine legacy receipts.
- Full GitHub Actions matrix and independent re-review on the fix
  commit (`NOT_RUN`).
- Production approval service integration (`NOT_RUN`). Local checks
  used the bundled fixture verifier and a local refusing verifier.

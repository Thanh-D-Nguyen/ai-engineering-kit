# Production hardening review inputs

Audit baseline `186eb6d`. Implementation candidate `99fbbf0` on
`hardening/aek-production`. Use the order and output format in
[the lean review protocol](../REVIEW-CLAUDE-LEAN.md).

1. Read [architecture](../architecture.md) and the changed project and eval-run
   contracts in `contracts/`.
2. List the exact file delta with `git diff --name-status 186eb6d..99fbbf0`.
   Review the relevant patches in that range.
3. Start at `src/aek/cli.py` and `src/aek/improve/cli.py`. Follow eval execution and
   grading in `src/aek/eval/`, deterministic fingerprints and receipts in
   `src/aek/packs/engineering/gates.py` and `src/aek/quality/`, and signer validation
   and state mutation in `src/aek/improve/`.
4. Run only the tests needed to decide critical findings.

| Question | Reproduction or test |
| --- | --- |
| Can a fixture reach host data or launch an agent before isolation? | Baseline default parsed as permission bypass. A synthetic evidence symlink returned the outside file's JSON. Re-run `tests/test_eval_execution_boundary.py` with a pinned local image ID in `AEK_TEST_DOCKER_IMAGE`. |
| Does deterministic verification reuse PASS after execution inputs change? | Baseline verify returned 0, changing `AEK_CACHE_PROBE` still returned 0, and `--no-cache` returned 1. Re-run `tests/test_verification_cache_contract.py`. |
| Can a replacement verifier, modified receipt or replayed signature authorize a protected commit? | Baseline workspace verifier could echo the request as accepted. Re-run `tests/test_improve_loop.py -k "operator_approval or workspace_verifier"` with system OpenSSH. |
| Are workflow and quality contracts portable? | Re-run `tests/test_adapters.py`. Check each adapter's projection paths and distinguish discovery from actual CLI workflow execution. |
| Can a changed grader or infrastructure failure disappear from a pair? | The baseline launch error in `tests/test_eval_grader_integrity.py` aborted the run. Re-run it and the ten-trial offline fixture in `tests/test_eval_smoke_pilot.py`. The smoke uses a deterministic actor and zero model requests. |
| Are upgrade and rollback reproducible? | The team guide and two example scripts show the wheel hash lock and CI entry point. Verify the archived lock identifies a previous wheel and that legacy evidence refreshes. |

Use a login shell with `PYTHONPATH=src` for local tests. Build the optional Linux
test image from `tests/fixtures/eval-sandbox.Dockerfile` and use its immutable image ID
for `AEK_TEST_DOCKER_PILOT_IMAGE`. Distinguish local test outputs from the exact
candidate's matrix run and the independent coordinator gate.

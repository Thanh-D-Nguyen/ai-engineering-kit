# M2-supplement review: the four §2.2 contracts

**CHƯA ĐẠT**

- **Reviewer:** Claude Code (Opus 5.5). I am independent of this work and implemented none of it.
- **Reviewed:** `codex/aek-m2supp` @ `3961c4f` vs base `7feb533` (`git diff 7feb533...HEAD`: 14 files, +846/−54). I measured it against `docs/AEK-DESIGN-PACK-PLAN.md` §2.2 (contracts 1–4), §2.4 (approval record) and §7.2, row "M2 (phần bổ sung)".
- **Result:** contracts 1, 2 and 3 **PASS**. Contract 4 is **CHƯA ĐẠT** because of **one P1**: a decision record that never went through the verifier unblocks the run and also authorizes a cross-run reference. There are no P0 or P2 findings and 5 P3 notes. Both scope changes are justified.
- **Out-of-scope boundary (not failed over):** full cryptographic verification of approver identity is out of scope for this contract. The P1 below is not about identity strength. It is about whether the verifier is consulted at all before a recorded decision takes effect.

## Environment and gate evidence I re-executed

macOS (Darwin), Homebrew Python **3.14.6** and **3.11.15**, in fresh venvs under `/tmp/aek-rev-venv-<ver>` with `PyYAML`, `jsonschema 4.26.0`, `referencing 0.37.0`, `pytest`, `ruff`, `mypy`. `PYTHONPATH=<worktree>/src`. The repro scripts are in `/tmp/aek-rev-repros/`. Each one copies `examples/fixture-design-contracts` into a fresh temp project and drives `aek.cli.main`.

| Check | Result |
| --- | --- |
| `pytest -q tests/test_m2_supplement.py tests/test_v1_compat.py tests/test_runs_engine.py tests/test_cli_run.py tests/test_packs_loader.py tests/test_schemas.py tests/test_cli_packs.py tests/test_config_packs.py` | **PASS** on 3.14.6 and 3.11.15: 93 passed each |
| Full suite `pytest -q`, venv `bin/` on `PATH` | **PASS** on 3.14.6 (176 passed, 83.7 s) and 3.11.15 (176 passed, 80.0 s) |
| (Note on the full suite) | My first full run had the venv **off** `PATH`. 6 subprocess-gate tests failed (`overall_status: NOT_RUN`, exit 2 ≠ 1) because `pytest` was not an executable on `PATH`. This was my environment, not a regression. With `PATH` fixed, all 176 pass. |
| `ruff check src` · `ruff check examples/fixture-design-contracts tests/test_m2_supplement.py` | **PASS**: `All checks passed!` (both) |
| `mypy src/aek --ignore-missing-imports` (the CI form) | **PASS**: `Success: no issues found in 43 source files` |
| `cmp contracts/run-state.schema.json src/aek/assets/schemas/run-state.schema.json` | **PASS**: exit 0, byte-identical |
| Runtime `_RUN_STATE_SCHEMA` == `contracts/run-state.schema.json` (also asserted by `test_runs_engine.py:294`) | **PASS**: `True` |
| `git diff --exit-code 7feb533 -- contracts/project.schema.json src/aek/assets/schemas/project.schema.json` | **PASS**: exit 0. The frozen project schema is untouched. |
| `git diff --stat 7feb533 -- tests ':(exclude)tests/test_m2_supplement.py' pyproject.toml` | **PASS**: empty. No pre-existing test was edited and no dependency was added. |
| `git diff --check 7feb533...HEAD` | **PASS**: exit 0 |
| Core → packs boundary: `import aek.core.runs, aek.core.schemas, aek.core.packs` in an isolated interpreter, then list `aek.packs*` in `sys.modules` | **PASS**: `[]`. `PackManifest`/`ResolvedPack` are imported only under `TYPE_CHECKING`. The static AST and runtime boundary tests in `test_v1_compat.py` also pass. |
| M2 → M2-supp resume compatibility (`r3_compat.py`): a `tool → decision → tool` workflow without a verifier. I ran it and recorded `aek decide approve` with **base `7feb533` source** (`git archive`), then ran `aek run` with **HEAD source** | **PASS**: workflow hash identical (`15bdaca8ae47…`). HEAD accepted the M2-era decision, which has no receipt and no `approval_ref`, and completed the run (exit 0). |

## Per-contract adjudication

### 1. Pack-declared schemas — **PASS**

What I checked: a step validates output against `<pack-id>:<schema-name>` declared by an enabled pack and loaded from the pack directory. Path containment is enforced, bundled lookup is unchanged, and core does not import `aek.packs`.

Repros (`r2_contracts.py`, CLI `aek run`):

| Case | Result |
| --- | --- |
| Valid output against `fixture-design-contracts:screen` | exit 3, `build-design` `completed`, evidence `PASS` |
| Output `{"title": ""}` (violates `minLength`) | exit 1, `failed`: `Output 'design.json' did not validate against schema 'fixture-design-contracts:screen': Schema validation failed for …: title: '' …` |
| Pack schema with remote `$ref: https://example.invalid/remote.json` | exit 1, `Step 'build-design' failed: Unresolvable: https://example.invalid/remote.json`. Pack schemas get an empty `referencing.Registry()`, so there is no network retrieval. |
| Pack schema using a local `#/$defs/...` `$ref` | completes |
| Manifest `schemas.screen` = `/etc/passwd`, `C:\x.json`, `..\items.json` | each rejected at `load_pack_manifest` (`SchemaValidationError`) |
| Fixture tests: `../items.json` rejected at manifest load; schema file swapped for a symlink to a file outside the pack, then rechecked at load time; `load_schema("<pack>:screen")` without enabled manifests | `escapes repository root` / `escapes repository root` / `unknown or disabled pack` (all pass) |
| Bundled lookup: `load_schema("project")`; `load_schema("../x")` | dict; `Invalid schema name: '../x'`. `_load_bundled_schema` is the old `load_schema` body unchanged, still `lru_cache`d. |

The schema is validated in `_finish_step` for both `tool` and `agent` steps, so the §2.3 rule "agent artifact does not pass schema ⇒ stop" holds. Preflight restricts `output_schemas` keys to declared output files and forbids them on decision steps. See P3-1 for the timing of schema-ID resolution.

### 2. Projection fingerprint (`select:`) — **PASS**

What I checked: the input fingerprint covers the canonical JSON of exactly the selected top-level items. A missing selected item is a clear error. Without `select:` the whole file is hashed. Resume honours the projection.

| Case | Result |
| --- | --- |
| `items.json = {"screen":{"title":"Vocabulary"},"notes":0}`, `select: ["screen"]` | recorded `inputs_fingerprint == {"items.json": sha256('{"screen":{"title":"Vocabulary"}}')}`: `True` (sorted keys, `(",", ":")`, `ensure_ascii=False`, UTF-8) |
| Change only `notes` and reformat whitespace, then resume | step **not** re-run (evidence bytes identical), fingerprint unchanged |
| Change `screen.title` to `Grammar`, then resume | step **re-ran**, `design.json` = `{"title":"Grammar"}` |
| Fixture test with `\u8a9e\u5f59` vs literal `語彙`, key reorder, `notes` change | same fingerprint, no re-run (pass) |
| `{"notes":0}` (selected item missing) | exit 1, `Step 'build-design' could not verify inputs: Cannot project JSON input 'items.json': missing selected item(s): 'screen'`, `design.json` not created |
| `[1,2]` / `{"screen": NaN}` / `not json` | exit 1 with `expected a JSON object with top-level item IDs` / `Out of range float values are not JSON compliant: nan` / `Expecting value…`. In every case the step was not dispatched. |
| Whole-file behaviour: `inputs=("design.json",)` and `{"artifact": "design.json"}` | `publish-design` records `{"design.json": sha256_file}` (fixture test `test_decide_records_verifier_acceptance_bound_to_artifact_set`) |

`_stale_reason` now whole-file-hashes only recorded keys that are not covered by the current declarations. Without this, resume would have re-hashed projected inputs as whole files. Explicit declarations take precedence over implicit whole-file decision inputs and over handler-reported fingerprints, and a conflict is reported.

### 3. Cross-run artifact references — **PASS** (but see P1: the approval check inherits the contract-4 gap)

What I checked: `{run, artifact, sha256, approval_ref}` is verified before the step runs, and any mismatch stops the run with a clear error before the step executes.

| Case | Result |
| --- | --- |
| Upstream built, verifier-approved; downstream `design-consumer` | exit 0, `consumed.json` written |
| Upstream built but **not yet approved** | exit 1, `… has no matching approval for approval_ref 'approve-design:0afffc6c…'`, `consumed.json` not written |
| Referenced run does not exist | exit 1, `Run 'upstream' does not exist.` |
| Upstream selected input changed and upstream re-run (decision reset to `None`, `design.json` rebuilt) | consumer exit 1, `SHA-256 mismatch: expected 802a98cd…`, not consumed |
| Fixture tests: tamper `design.json` after consumption, then delete it; wrong `approval_ref` | `SHA-256 mismatch` / `is missing` / `has no matching approval`. The step is not re-run and `consumed.json` keeps the approved content (pass). |

`_reference_digest` requires several things. The current file hash must equal the pinned `sha256`. A `completed` upstream step must have recorded it as an output at that hash. An upstream decision step must hold an `approve` whose `approval_ref` matches, whose `inputs_fingerprint[name]` is the same hash, and whose `artifact_digest` binds the snapshot. Finally, the decision's receipt file must exist. Per P1, the receipt does not prove the upstream verifier accepted anything.

### 4. Pluggable approval verifier — **CHƯA ĐẠT** (P1-1)

What works (fixture tests plus my repro):

- `aek decide` on a step with `verifier:` pipes `{step_id, artifact_set_sha256, approver_identity, decision}` to the pack command. It records only on exit 0 with `{"accepted": true}`, stores the redacted acceptance plus `verified_by = <pack>:<step>`, and binds it to `artifact_digest`. It rechecks the artifact set after verification.
- A refusal, a missing command, or malformed output leaves `state.json` byte-identical and writes no receipt. In my repro, a refusing verifier made `aek decide` exit 1 after 1 verifier call.
- A changed `by` in state, a state-only planted decision (with or without a fabricated `verification` object), and stale artifacts all fail to unblock.

What fails is the required property "records bypassing the verifier do not unblock the run". The plan states it in §2.4 ("Kết quả do agent ghi … cho `NOT_RUN`") and §7.2 ("Bước `human` từ chối kết quả agent ghi"). The verifier is consulted **only** inside `aek decide`. When the run resumes, a decision counts as verified if `state.json` contains a `verification` object with the expected `verified_by` and a file `decision-<sha256(json([run_id, workflow_hash, decision]))>.json` exists. The receipt's name is a public function of data in `state.json`. Any process that can write `state.json`, such as the agent in the user's session, can write a matching receipt without ever running the verifier. See P1-1.

## New findings

### P1-1: A forged decision record plus receipt bypasses the verifier, unblocks the run and authorizes cross-run consumption

- **Where:** `src/aek/core/runs.py` `_has_receipt` / `_decision_is_verified` (resume gate) and `_reference_digest` (cross-run approval check). The verifier runs only in `record_decision` → `_verify_decision`.
- **Repro** (`/tmp/aek-rev-repros/r1_forged_receipt.py`, executed on `3961c4f`):
  1. Run `design-source` as run `upstream`. It stops at exit 3 `blocked_on_decision` on `approve-design`.
  2. Replace the fixture verifier with one that logs each call and always refuses (`{"accepted": false}`, exit 1). `aek decide --by fixture-reviewer` then exits 1, with 1 verifier call.
  3. Without running any verifier, write a decision into `state.json`: `{step_id, decision:"approve", by:"fixture-reviewer", note:null, decided_at, artifact_digest: D, approval_ref:"approve-design:"+D, verification:{verified_by:"fixture-design-contracts:approve-design", acceptance:{accepted:true}}}`. Here `D = sha256(json.dumps(inputs_fingerprint, sort_keys=True, separators=(",",":")))`. Then write the same object to `.aek/runs/upstream/decision-<sha256(json.dumps([run_id, workflow_hash, decision], sort_keys=True, separators=(",",":")))>.json`.
  4. Run `aek run` on `upstream`.
- **Observed:** `exit 0 status completed`, `published.txt exists: True`, **0 verifier calls during resume**. Then `aek run design-consumer --run downstream` gave `exit 0 status completed`, `consumed.json exists: True`.
- **Expected:** a record not accepted by the verifier stays blocked (`NOT_RUN`) and cannot be used as an `approval_ref`.
- **Why the bundled tests miss it:** `test_state_only_decision_does_not_unblock_or_authorize_cross_run` plants the state record but not the receipt. The receipt is therefore the only thing failing that test, and it is not a security control.
- **Fix direction:** no cryptography is needed. Make the pack verifier the authority whenever a recorded decision is relied on:
  - On resume, a verifier step's decision counts as approved, or as a terminal reject, only after the step's verifier (resolved from the enabled pack spec, **never** from `state.json`) is re-invoked with the recorded request `{step_id, artifact_set_sha256, approver_identity, decision}` and accepts it.
  - `_reference_digest` must do the same when the upstream workflow's decision step declares a verifier. It must resolve the upstream pack and workflow from the enabled manifests or packs, and it must at least require the `verification` field.
  - Add a regression test with a refusing verifier plus a planted state **and** receipt. It must stay blocked and must fail the cross-run reference.
  - With the bundled mock verifier, re-invocation would still accept `fixture-reviewer`, which is correct. A real project verifier, such as a signed-tag or approval-system lookup, is then the gate the plan intends. The strength of the approver identity check stays out of scope.

### P3 notes (non-blocking)

- **P3-1 (late schema resolution):** `_preflight` checks only that `output_schemas` keys are declared outputs. It does not check that the schema ID resolves: an enabled pack, a declared name, and a valid Draft 2020-12 document. An unknown or disabled pack ID, an undeclared name, or an invalid schema document is detected only **after** the step has executed. For an agent step, that is after the agent's work. Also, an invalid schema document is reported as `Output 'design.json' did not validate against schema …: 7 is not valid …`, which blames the output. Repro: replace `screen.schema.json` with `{"type": 7}`, then run.
- **P3-2 (transitive dependency imported directly):** `src/aek/core/schemas.py` imports `referencing` directly. It is not declared in `pyproject.toml`; it arrives only as a dependency of `jsonschema>=4.18`. This is safe in practice, but declare it or import via `jsonschema`'s own surface.
- **P3-3 (registry chosen by name sniffing):** `validate_against_schema_dict` picks an empty `Registry()` when `":" in schema_name`. This couples a network-retrieval policy to a display label. Have `load_schema` and `validate_against_schema` pass the registry explicitly.
- **P3-4 (approval record shape vs §2.4):** the recorded decision has `by`, `verification.verified_by`, `artifact_digest`, `decided_at` and `decision`, but no `role`. §2.4 lists `{role, approver_identity, verified_by, artifact_set_sha256, decided_at, decision}`. §2.2 does not require `role`, so this is not an M2-supplement blocker. Plan it for the design-pack milestone, and keep the field names aligned with §2.4 when it is added.
- **P3-5 (cross-run upstream read without upstream lock):** `_reference_digest` reads the upstream `state.json` without taking that run's lock. A concurrent `aek run`/`aek decide` on the upstream run can be observed mid-update. The atomic writes make a torn read unlikely, but the check and the use are not serialized.

## Scope-note verdicts

- **`src/aek/quality/runner.py` (+12, stdin handling): justified, stands.** The verifier contract needs a JSON request on stdin and a JSON acceptance on stdout. Reusing the shared runner keeps the timeout, process-tree termination and bounded output for pack verifiers. Existing callers are unaffected: `stdin=None`, which is the previous inherit behaviour, unless `input_text` is passed. The new `stdout` field defaults to `None` and is set only when `input_text` is given and the output fits `MAX_OUTPUT_TAIL_BYTES`. The full suite passes.
- **`STATE.md` status line: justified, stands.** `AGENTS.md` rule 1 requires a `STATE.md` update in the same commit as a milestone change. The added line is factual, and I reproduced its 176-pytest, ruff and mypy claims. It does not claim merge or review status.
- **Run-state schema:** the two copies are byte-identical and equal the runtime schema. The new fields `approval_ref` and `verification` are optional on read. `contracts/project.schema.json` is untouched. **No new runtime dependency** was declared, apart from the `referencing` import (P3-2).

## Remove / Simplify

- **Receipt files (`_receipt_file`, `_has_receipt`, `decision-*.json`):** as built they add no integrity beyond `state.json`, because the name is derivable from state content (P1-1). Replace them with verifier re-invocation as part of the P1-1 fix. Keep them only if they serve a documented non-security purpose.
- **`":" in schema_name` registry switch:** pass the registry explicitly (P3-3).

## Gate to clear CHƯA ĐẠT

Fix P1-1 and add the forged-state-plus-receipt regression test. Then a re-review of contract 4 (and the verifier-related part of contract 3's approval check) is sufficient. Contracts 1 and 2 need no re-review unless they are touched.

CI caveat: I did not check GitHub Actions. Even after P1-1 is fixed and re-reviewed, no PASS (pending CI) verdict applies until the coordinator confirms Actions green on the exact reviewed commit; for this review that commit is `3961c4f`.

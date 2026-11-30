# M2 supplement

Implemented the four Base contracts in the design-pack plan §2.2. The
separate `examples/fixture-design-contracts` pack exercises §7.2 through
`aek run` and `aek decide`.

## Contracts

1. **Pack schemas.** A pack declares a `schemas` mapping from schema names
   to pack-relative files. `RunStepSpec.output_schemas` maps declared output
   file names to schema IDs such as `fixture-design-contracts:screen`.
   The CLI passes enabled manifests to Base. Manifest validation and schema
   loading both enforce containment, including symlink resolution. Pack
   schemas support local JSON Schema references within the document. Bundled
   schema stems retain their existing lookup behavior.
2. **Projection fingerprints.** A run step can declare
   `{"artifact": "items.json", "select": ["screen"]}`. Base fingerprints a
   JSON object containing the selected keys and their original values. It
   sorts keys at every level, encodes UTF-8, and omits insignificant
   whitespace. An empty selection hashes the empty object. Both a plain
   file string and an artifact object with no selection use whole-file
   hashing. An explicit projection takes precedence over an implicit
   decision input for the same file. Resume and post-execution checks use
   the same declared fingerprint rules.
3. **Cross-run inputs.** A reference names a project-relative file recorded
   as a completed output by another run in the same project. The current
   file, the producer's recorded output, and the approval's input snapshot
   must agree with the pinned SHA-256. Base also checks the approval
   reference and its decision receipt before dispatch and on resume.
   Decisions expose an `approval_ref` in the form
   `<step-id>:<artifact-set-sha256>`, scoped to the referenced run. This
   gives the same artifact snapshot a stable reference without introducing
   an additional CLI argument. A recorded approval is usable immediately
   after `aek decide`. An approval for a projection alone cannot authorize
   a whole-file cross-run reference.
4. **Approval verifier.** A decision step can declare a `verifier` command.
   It runs from the project root through the same subprocess runner as
   pack tool commands. The command reads one JSON document on stdin with
   `step_id`, `artifact_set_sha256`, `approver_identity`, and `decision`.
   A successful exit with a JSON object containing `"accepted": true` on
   stdout is required. Stdout must fit the runner's 4,096-byte output
   limit. Base stores the acceptance, with shared secret redaction, and
   identifies the verifier by the pack and step IDs. It rechecks the
   artifact snapshot after verification. Refusal, an unavailable command,
   or malformed output leave a waiting decision unrecorded.

   Base writes a separate decision receipt before updating state. The
   receipt name depends on the run ID, workflow hash, and complete decision,
   so editing `state.json` alone cannot mint a verifiable decision or
   change an accepted identity. Receipts rely on the local run directory
   and the enabled pack as trust boundaries. Cryptographic authentication
   and resistance to rewriting both the state and its receipt are outside
   this contract.

The two run-state schema copies are byte-identical and match the runtime
schema. The new decision fields are optional on read for M2 compatibility.
Existing decisions for steps without a verifier retain their resume
behavior. Cross-run references require a decision recorded with the new
reference and receipt. The frozen project schema and pre-existing tests
are unchanged. This work adds no runtime dependency declarations.

## Verification

The fixture checks valid and invalid schema output, path traversal and
symlink escapes, UTF-8 projection and resume behavior, missing selected
items, approved cross-run consumption, upstream tampering and removal, and
an incorrect approval reference. It checks acceptance and rejection through
the verifier, stale approval after artifact changes, a changed approver
identity, state-only records with and without fabricated acceptance, and
verifier refusal or execution failure.

Checks used Python 3.14.7.

| Command | Result |
| --- | --- |
| `PYTHONPATH=src pytest -q` | PASS. 176 passed, 1 warning in 371.98s (0:06:11). |
| `PYTHONPATH=src pytest -q tests/test_m2_supplement.py` | PASS. 14 passed, 1 warning in 1.01s. |
| `ruff check src` | PASS. All checks passed. |
| `mypy src` | PASS. Success: no issues found in 43 source files. |
| `ruff check examples/fixture-design-contracts tests/test_m2_supplement.py` | PASS. All checks passed. |
| `cmp contracts/run-state.schema.json src/aek/assets/schemas/run-state.schema.json` | PASS. Exit 0. |
| `git diff 7feb533 --exit-code -- contracts/project.schema.json src/aek/assets/schemas/project.schema.json tests ':(exclude)tests/test_m2_supplement.py'` | PASS. Exit 0 for the frozen schema and all pre-existing tests. |
| `git diff --check` | PASS. Exit 0. |

The full suite includes all 162 pre-existing v1 and M2 tests and 14 new
fixture cases. The existing static and runtime checks of the Base boundary
against `aek.packs` passed. The warning in both pytest runs was a
`pytest-asyncio` deprecation warning for `asyncio.get_event_loop_policy`.

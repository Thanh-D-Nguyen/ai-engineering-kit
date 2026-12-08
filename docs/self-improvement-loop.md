# AEK self-improvement loop

Status: implemented (`src/aek/improve/`, `aek improve ...`). Owner-approved design, 2026-12-07.

## Why this shape

No closed-loop autonomous recursive self-improvement exists in the sources reviewed. What transfers
is **regularized, gated harness evolution**: a proposer suggests small, evidence-backed edits to
harness *content* (skills, templates, prompts). Deterministic gates, a hidden held-out set, a
regression veto and a signed human approval decide whether an edit lands. Every outcome is written
to an append-only memory that later proposals read.

| Source | What AEK adopts |
| --- | --- |
| Google RRSI, regularized harness evolution — <https://arxiv.org/html/2609.24972v3> | Bounded diffs with an edit budget that shrinks over rounds; complexity/cost regularizer; pruning stale components |
| Anthropic, Automated Alignment Researchers — <https://alignment.anthropic.com/2026/automated-alignment-researchers/> | Hidden held-out evaluation the proposer never sees; veto gates that override aggregate gains |
| Google SIM, improvement memory — <https://arxiv.org/abs/2611.18856> | Evidence-aware history: root cause, predicted vs observed effect, provenance, disposition |
| Anthropic, Claude Managed Agents "dreaming" — <https://claude.com/resources/articles/new-in-claude-managed-agents> | Offline consolidation from recorded run outcomes (failure intake) |
| Anthropic, improving skill-creator (test, measure, refine) — <https://claude.com/resources/articles/improving-skill-creator-test-measure-and-refine-agent-skills> | Test, measure, refine on paired runs (a blind A/B judge is deferred until a judge is integrated) |
| Anthropic, Demystifying evals for AI agents — <https://www.anthropic.com/research/demystifying-evals-for-ai-agents> | pass@k vs pass^k reported separately; capability → regression graduation; balanced should/should-not tasks; reference solutions |

## The loop

```
eval runs ──intake──▶ failure bundle ──(external proposer)──▶ proposal.json
                                                                  │
            noise runs ──noise──▶ noise floor                     ▼
                                                    screen  (allowlist · budget · leakage · noise · complexity)
                                                                  │ passed
         evolve / regression / held-out runs ──▶ evaluate (paired A/B · regression veto · per-suite floors)
                                                                  │ eligible
                                        owner signs out of band ──▶ decide (verifier) ──▶ apply (one commit)
                                                                                           │
                                               post-apply runs ──▶ outcome (confirm | regress → rollback)
                         every step ──▶ .aek/improve/memory.jsonl (append-only, hash-chained)
```

| Step | Verb | Module | Gate (fail-closed) |
| --- | --- | --- | --- |
| 1 Failure intake | `aek improve intake --fixture` | `intake.py`, `evidence.py` | Runs are schema-validated eval runs. A run that contains any held-out task is refused. Only trials in the validated evolve inventory may enter the bundle. Runs must pass the shared admissibility checks (below) for the evolve inventory of `--fixture` on the current HEAD source, so infrastructure errors, unrun checks or runs of other fixture inputs never reach the proposer as agent failures. Transcript excerpts that contain held-out signals are withheld (`null`). |
| 2 Bounded proposal | (external agent) | `proposal.py`, `policy.py`, `gitops.py` | JSON Schema `improve-proposal`. The diff is parsed with hunk-length tracking. Mode changes, copies, and non-`100644` file modes are refused. The diff is then applied to a private Git index (never the user's index or worktree). Git's actual paths must equal the parsed paths. Git's old and new modes must be regular non-executable files. No touched path may resolve through a symlink or a non-directory parent, or be a non-regular file on disk. Paths must be off the protected list and inside the **fixed content policy** (`CONTENT_GLOBS`: `*.md`/`*.txt` skills, templates and prompts under `src/aek`). They must also be inside the operator `allow_globs`, which is intersected with the content policy, never a replacement for it. Edit budget: max files and max changed lines, annealed per round. The round is keyed by the **edited components** (the git-verified repo paths), not the proposer's `target` label. |
| 3a Leakage | `aek improve screen` | `heldout.py`, `gates.py` | Deterministic scan: held-out task ids, file-hash prefixes, 6-word shingles, distinctive tokens. An optional critic command adds a model-based check. A hit, or a missing store, **quarantines** the payload. It is written only to `--quarantine-dir` (outside the repo). Memory gets a content-free stub (`quarantined-<sha16>`), and the result carries one generic reason with no signal count. |
| 3b Noise floor | `aek improve noise` | `evidence.py`, `stats.py` | A/A repeats: ≥2 distinct run files with distinct run ids. Each must be a complete REAL evolve run of the **current HEAD source** (`aek_source`) with identical held-constant controls. Floor = max(`min_noise_floor`, largest \|A/A paired effect\|). The stored floor records arm, source digest, fixture hash and controls. It is re-validated before every use: arm, policy minimum, measured on HEAD at screen, on the evaluated baseline at evaluate/outcome. A claimed effect at or below the floor is rejected. |
| 3c Complexity | screen | `proposal.py` | Per-component token estimate after the diff applies ≤ `max_component_tokens`. Total growth ≤ `max_token_growth`. |
| 3d Pruner | screen, `memory` | `memory.py`, `proposal.py` | `kind: remove` waives the gain threshold, so it must be actual pruning: only deleted lines or files, with no additions, renames or new files. Removal candidates come from memory: regressed or no-gain applied components. |
| 4 Paired A/B | `aek improve evaluate` | `gates.py`, `evidence.py`, `stats.py` | Needs `--fixture`. Runs are admissible only if they are REAL and record `aek_source`. They must come from the fixture snapshot, cover the complete suite inventory with exactly trials 1..k per task, and every trial must have run its applicable checks (no `NOT_RUN`, `infra_error` or timeout). Baseline runs must have executed HEAD's AEK package. Candidate runs must have executed HEAD + diff. A regression check that did not run never counts as a pass, and `NOT_APPLICABLE` is accepted only for a task whose fingerprinted definition declares no regression command. The same admissibility function (`evidence_set_reasons`: per-run admissibility plus distinct run ids and files, one AEK source, one setup) serves noise, intake and graduation. Held-constant controls must match. Reports pass@k and pass^k separately. Effect = mean per-task pass-rate delta with a 95% CI; to be eligible it must exceed the floor **and** the CI lower bound must be above 0. Refusals are recorded as retryable `not_run`. |
| 5 Held-out + veto | evaluate | `gates.py` | All three suites are required. Inventory: evolve = capability tasks, regression = declared plus **graduated** tasks (ledger), held-out = the whole locked store. Any regression-suite failure vetoes. Per-suite floors apply (evolve no drop, held-out ≥ baseline − `heldout_tolerance`). The geometric-mean aggregate may not drop; once the visible floors hold it can only drop through the held-out rate, so it is folded into the held-out floor instead of being a separately reported veto. Held-out results are reduced to that one boolean. Every other held-out diagnostic (admissibility, setup, completeness, counts) collapses into one generic "details withheld" reason in results and memory; the manifest records no held-out task count, and intake refusals name runs by position only. |
| 6 Signed approval | `aek improve approval-request` / `decide` | `approval.py` | An external operator SSH signature binds the repository, proposal, patch, policy, evaluator evidence, identity and disposition. Workspace verifier commands require explicit local trust. |
| 7 Apply + re-eval | `aek improve apply` / `outcome` | `loop.py`, `gitops.py` | Apply re-verifies the owner signature and requires an affirmative recorded decision. One-time use is recorded outside the worktrees before mutation. The resulting commit must match the signed tree. Post-apply runs use the applied commit and its parent. If fresh evidence calls for rollback, record the outcome before signing a separate rollback request. |
| 8 Memory | every verb, `aek improve memory` | `memory.py` | One JSONL record per event, schema `improve-memory-record`, SHA-256 hash chain, no update or delete API. Appends are serialized by an exclusive lock. `memory.head.json` holds the chain head, so tail truncation of the log (or lines appended beyond the head) is detected. An append first records its intent (seq, hash, log offset) in the head, then writes the full line (short writes completed, fsynced), then advances the head; an interruption at any step leaves a state readers accept and the next append recovers (a fully written pending record rolls forward, a torn tail is truncated). A proposal id is reserved under the same lock that publishes its artifacts and appends its record, so concurrent screens of one id register exactly one proposal (the others are recorded as duplicates) and never overwrite its artifacts. Rejected, vetoed, refused, apply-refused, malformed and duplicate submissions are recorded; refusal stubs carry no payload content. `memory --path P` is the proposer's read view: a field-whitelisted projection plus the annealed budget for those paths. |

**Evaluation manifest** (`evaluation.json` → `manifest`, covered by the owner's signature):
proposal id, diff hash, screening-result hash, arm, baseline commit + package digest, candidate tree +
package digest, fixture name/commit/manifest hash, held-out lock hash, noise-floor file hash, the
evolve/regression task inventories, each suite's setup commitment, and the SHA-256 of every exact run file. Held-out inventory is bound by the lock hash. Outcome requires these same inventories and setups, and each run must start after the recorded apply event.

**Graduation** (`aek improve graduate`, `graduation.py`): eval fixture tasks may now declare
`suite: capability|regression`, `polarity: should|should-not`, `counterpart: <task_id>` (must exist
with the opposite polarity) and `reference_solution: <path>`. All fields are optional and the
defaults keep existing fixtures unchanged. A capability task that passes every trial in at least
`--min-runs` runs is saturated. Those runs must pass the shared admissibility checks: distinct,
complete REAL runs of the current HEAD source on the fixture's exact inputs with one setup; each run
counts once. With `--write`, it is recorded in `.aek/improve/graduations.json`, bound to the fixture
name, resolved commit and the task's definition digest: editing the task or moving the fixture to another
revision un-graduates it until it saturates again. Graduating every remaining capability task is
refused, because the next evaluation would have no evolve inventory: **replenish the evolve suite
first** by adding new capability tasks (ideally with should-not counterparts) to the fixture, then
graduate. The ledger rechecks that invariant under its write lock. Once graduated, a task belongs to the **regression inventory**: `evaluate` and `outcome` refuse regression
runs that do not cover it, and it leaves the evolve inventory.

## Trust boundaries

- **Proposer (untrusted):** reads the failure bundle, `aek improve memory` output, and the
  allowlist. It writes only `proposal.json`. It never sees the held-out store, the quarantine
  directory, or signing keys.
- **Operator (trusted):** holds the held-out store and the quarantine directory, which must live
  **outside the repository**. The lock in `.aek/improve/heldout.lock.json` contains one aggregate commitment for the store and one for the fixture. Individual task hashes and counts stay operator-side. Re-run `heldout-lock` and regenerate affected runs, noise, and approvals when upgrading from the earlier evidence format.
  The operator runs the evals and the loop verbs.
- **Owner (approver):** signs out of band, for example with an SSH-signed tag
  `aek-approval/improve-<proposal_id>/improve-apply` checked by the design pack's `git-ssh-tag`
  verifier. Configure it in `.aek/improve/policy.yaml`:

```yaml
approval_verifier: "python3 design-pack/tools/verify_approval.py"   # any Base-protocol verifier
allow_globs: ["src/aek/assets/skills/**/*.md"]   # optional: intersected with the fixed content policy
```

The protected list (`PROTECTED_GLOBS`) and the content policy (`CONTENT_GLOBS`) in `policy.py`
are not configurable. It covers Base core,
quality gates, the eval harness and graders, the improve loop itself, schemas, all `*.py`,
`pack.yaml`, verifiers, `allowed_signers`/`approvers.yaml`, held-out paths, eval fixture
manifests, tests, CI and all of `.aek/` (policy, memory, lock, decisions).

## Threat model

| Threat | Mitigation |
| --- | --- |
| Reward hacking: editing graders, validators, approval logic, tests or loop state | Non-configurable protected list and content policy (the allowlist only narrows). Git applies the diff to a private index, and its actual paths and modes must be regular content files. Smuggled headers are surfaced by hunk-length parsing. Mode, copy, symlink and binary changes are refused. Symlinked parents are refused on disk. Everything is re-checked at apply. |
| Evaluating something other than the change | Runs record `aek_source`. Baseline and candidate must have executed HEAD and HEAD + diff. Inventories must be complete and every trial must have run its checks. The signed manifest binds the trees, fixture and exact runs. Apply and outcome re-check the trees. |
| Eval overfitting to the visible evolve set | Hidden held-out floor. Regression veto. Geometric-mean aggregate. Annealed edit budget keyed by edited files. Complexity budget. Graduated tasks are enforced in regression. |
| Held-out leakage | Store outside the repo, hash-locked. Intake refuses held-out runs and withholds leaking excerpts. Leaking payloads are quarantined outside the repo; memory keeps content-free stubs. Diagnostics name positions, not submitted text. Loader errors do not name files or quote content. Evaluation publishes only the held-out boolean, never a recoverable aggregate. |
| Noise mistaken for improvement | Validated A/A repeats on the unchanged source. The stored floor's provenance is re-checked. The CI lower bound must be above 0. Screening refuses claims at or below the floor. |
| Unapproved or forged change | The operator controls the external trust anchor and replay ledger. A detached signature must match the exact reviewed artifacts at application. Workspace decision records alone convey no operator authority. |
| Drift and accumulated cruft | Post-apply `outcome` with rollback. `remove` proposals limited to real pruning. Memory surfaces removal candidates. Only a retained gain resets annealing. |
| Memory tampering or selective forgetting | Hash chain plus schema validation on every read. Serialized appends. A head file detects truncation of the log. Append-only API. Negative outcomes and refusals are recorded. **Limit:** `memory.jsonl` and `memory.head.json` share `.aek/improve/`, which is protected from proposals. Someone who can rewrite both files consistently is not detected; anchor externally by committing `.aek/improve/` if that matters. |

## Operator runbook (one round)

Run each eval via `PYTHONPATH=<tree>/src python3 -m aek eval ...`. The evaluator captures the
hidden grader files for the selected tasks, checks out the resolved fixture commit in an isolated
repository, and uses a private snapshot of the measured AEK package for trial setup and the
`aek` CLI shim. Improve checks the package digest against the baseline or candidate Git tree.
Use clean source trees. Stray package files and CRLF conversion affect the digest. Filtered generic
evals capture only selected tasks. Improve accepts a complete fixture fingerprint or the exact
visible-suite fingerprint.
Compared runs and noise provenance must record the same `aek_version`. The isolated trial setup
and CLI shim reuse dependency paths captured from the evaluator's Python process.

Grader commands and runners are trusted operator inputs. Pin executable dependencies and keep grader
files in the fixture commit or declare them as hidden inputs. The evidence does not attest to remote
model behavior, ambient dependencies, or an operator who can edit or relocate private inputs while
the evaluator runs.

All held-out material stays in operator-only storage **outside the checkout and outside every Git
worktree of it** (the baseline and candidate worktrees are proposer-visible too). That covers the
held-out store, the held-out fixture and all of its inputs (prompt files, hidden files, fixture
repo), the held-out eval outputs (`eval-run.json`, per-task directories, transcripts, raw runner
output) and the quarantine. Generate held-out evidence with `aek eval --heldout-repo <AEK-checkout>`
and an empty, external `--output` directory. The mode checks fixture inputs and output paths and
withholds details from CLI output. `evaluate` and `outcome` require that mode and validate the
run and sidecar layout against all proposer-visible worktrees. Use actual operator-owned directories
with access restricted to the operator and evaluator. The path checks compare normalized names
and filesystem identities and reject paths with symlinked components. A separate operator account
or sandbox must enforce access control against same-user processes.

```sh
OPS=~/aek-operator                       # operator-only: outside the repo and outside every worktree
aek improve heldout-lock --heldout-dir $OPS/heldout --heldout-fixture $OPS/heldout-fixture/eval-fixture.yaml
git worktree add --detach $OPS/aek-base HEAD                     # baseline source = HEAD
for i in 1 2; do PYTHONPATH=$OPS/aek-base/src python3 -m aek eval --fixture F --arm aek \
  --sandbox-image "$IMAGE_ID" --trials-per-arm 3 --output $OPS/runs/noise-$i; done           # A/A repeats of the unchanged source
aek improve noise --fixture F --run $OPS/runs/noise-1/eval-run.json --run $OPS/runs/noise-2/eval-run.json
aek improve intake --fixture F --run $OPS/runs/noise-1/eval-run.json --out $OPS/bundle.json \
  --heldout-dir $OPS/heldout
# proposer reads bundle.json + `aek improve memory --path <file it will edit>`, writes proposal.json
aek improve screen proposal.json --bundle $OPS/bundle.json --heldout-dir $OPS/heldout \
  --quarantine-dir $OPS/quarantine
# candidate source = HEAD + the screened diff
git worktree add --detach $OPS/aek-cand HEAD
python3 -c 'import json,sys; sys.stdout.write(json.load(open(sys.argv[1]))["diff"])' \
  .aek/improve/proposals/<id>/proposal.json | git -C $OPS/aek-cand apply
for side in base cand; do
  PYTHONPATH=$OPS/aek-$side/src python3 -m aek eval --fixture F --arm aek --sandbox-image "$IMAGE_ID" --trials-per-arm 3 \
    --output $OPS/runs/visible-$side                             # one full-fixture run serves evolve + regression
  PYTHONPATH=$OPS/aek-$side/src python3 -m aek eval --fixture $OPS/heldout-fixture/eval-fixture.yaml \
    --heldout-repo "$PWD" --sandbox-image "$IMAGE_ID" --arm aek --trials-per-arm 3 --output $OPS/runs/heldout-$side
done
aek improve evaluate <id> --fixture F \
  --baseline evolve=$OPS/runs/visible-base/eval-run.json --candidate evolve=$OPS/runs/visible-cand/eval-run.json \
  --baseline regression=$OPS/runs/visible-base/eval-run.json --candidate regression=$OPS/runs/visible-cand/eval-run.json \
  --baseline heldout=$OPS/runs/heldout-base/eval-run.json --candidate heldout=$OPS/runs/heldout-cand/eval-run.json \
  --heldout-dir $OPS/heldout
aek improve approval-request <id> --by owner > "$OPS/request.json"
ssh-keygen -Y sign -f "$OPS/owner-key" -n aek-improve-v1 "$OPS/request.json"
aek improve decide <id> --by owner --allowed-signers "$OPS/allowed-signers" --signature "$OPS/request.json.sig"
aek improve apply <id> --allowed-signers "$OPS/allowed-signers" --signature "$OPS/request.json.sig"
# post-apply: fresh runs (never the pre-apply ones); baseline = the applied commit's parent, candidate = the commit
aek improve outcome <id> --fixture F --baseline ... --candidate ... --heldout-dir $OPS/heldout
```

Here `$OPS/aek-base` and `$OPS/aek-cand` are Git worktrees, so nothing held-out may be placed
inside them; `$OPS/runs`, `$OPS/heldout*` and `$OPS/quarantine` are siblings, not children.

The source binding is verified by `tests/test_eval_harness.py::test_runbook_candidate_source_is_the_tree_on_pythonpath`
(the `PYTHONPATH` procedure above) and by the improve tests that refuse mismatched runs.

Exit codes: `0` ok, `1` error or precondition, `3` gate rejected/vetoed or rollback pending,
`4` approval refused.

## Not verified

- Proposal quality from a live proposer model.
- Long-horizon drift over many rounds.
- Real held-out curation.
- Live paired runs (a real agent) feeding `evaluate` and `outcome`. Tests use synthetic eval runs
  bound to real Git trees.
- A model-backed leakage critic (only the command interface and fail-closed handling are tested).
- The design pack's `git-ssh-tag` approval verifier. SSH signature verification through the improve
  protocol is exercised end to end with `ssh-keygen -Y sign/verify` and a test verifier, including
  a foreign key and revocation.

All of these need owner budget, data or the design-pack repository.

### Approval authority

Use a trusted AEK installation and a dedicated operator working copy. Keep the allowed signers
file, signing key, signatures and the adjacent `.aek-approval-used` directory under operator
control outside every worktree. Keep the proposing agent in an isolated workspace that cannot
read or write that storage or the operator's working copy. Configure the OpenSSH allowed signers
entry for the chosen identity and the `aek-improve-v1` namespace. Review the proposal and
independently generated evaluation before signing the request. Preserve the external replay ledger
across workspace recovery and branch resets. If an authorized attempt consumes a signature and
fails before a commit lands, authorize a new proposal.

For a recorded rollback, emit `approval-request <id> --by owner --decision rollback` and sign it
separately. Provide its signature and the same allowed signers file on `outcome --revert`. A
repository-local verifier is available with `--allow-local-approval` for operator-trusted local
runs. Older evaluation receipts lack the policy binding and require re-evaluation.

Base pack verifiers run as trusted pack code under the operator's authority. Built-in engineering
decision notes and the workspace memory chain are local evidence. A proposer with unrestricted
access to the operator's account or Git checkout can bypass those boundaries by changing files
directly. Production deployment must enforce separate operating-system authority.

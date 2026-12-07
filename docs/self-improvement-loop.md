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
| 1 Failure intake | `aek improve intake` | `intake.py` | Runs are schema-validated eval runs. A run that contains any held-out task is refused. |
| 2 Bounded proposal | (external agent) | `proposal.py`, `policy.py` | JSON Schema `improve-proposal`. The diff is parsed with hunk-length tracking and cross-checked with `git apply --numstat`. Paths must be on the allowlist and off the protected list. Edit budget: max files and max changed lines, annealed by `anneal_factor` per round on the same target. Rounds are counted from memory, not declared by the proposer. |
| 3a Leakage | `aek improve screen` | `heldout.py` | Deterministic scan: held-out task ids, file-hash prefixes, 6-word shingles, distinctive tokens. An optional critic command adds a model-based check. Reasons report counts only and never echo held-out text. |
| 3b Noise floor | `aek improve noise` | `stats.py` | Floor = max(`min_noise_floor`, largest \|A/A paired effect\| across ≥2 repeat runs of the unchanged pack). If no floor exists, screening fails. A claimed effect at or below the floor is rejected. |
| 3c Complexity | screen | `proposal.py` | Per-component token estimate after the diff applies ≤ `max_component_tokens`. Total growth ≤ `max_token_growth`. |
| 3d Pruner | screen, `memory` | `memory.py` | `kind: remove` proposals may only shrink files and need no gain above the floor, only no regression. Removal candidates come from memory: regressed or no-gain applied components. |
| 4 Paired A/B | `aek improve evaluate` | `gates.py`, `stats.py` | Consumes eval runs produced by the existing harness (`aek eval`, isolated worktrees) for the old and new pack. Held-constant controls must match. Task sets must match. Reports pass@k and pass^k separately. Effect = mean per-task pass-rate delta with a 95% CI. To be eligible, the effect must exceed the floor **and** the CI lower bound must be above 0. |
| 5 Held-out + veto | evaluate | `gates.py` | All three suites are required. Any regression-suite failure vetoes. Per-suite floors apply (evolve no drop, held-out ≥ baseline − `heldout_tolerance`). The geometric-mean aggregate may not drop. Held-out results are reduced to one boolean. |
| 6 Signed approval | `aek improve decide` | `approval.py` | Uses the Base approval-verifier protocol (stdin JSON `step_id`, `artifact_set_sha256`, `approver_identity`, `decision`, plus `run_id`; stdout `{"accepted": true}`). The digest binds the exact diff and the exact `evaluation.json`. If no verifier is configured, there is no approval. |
| 7 Apply + re-eval | `aek improve apply` / `outcome` | `loop.py` | Apply re-verifies the approval and the digest. It refuses dirty touched paths and commits only those paths. `outcome` re-runs the gates on post-apply runs. On regression it records `regressed`, prints `git revert --no-edit <sha>`, and runs the revert when `--revert` is given. |
| 8 Memory | every verb, `aek improve memory` | `memory.py` | One JSONL record per event, schema `improve-memory-record`, SHA-256 hash chain, no update or delete API. Rejected, vetoed and refused proposals are recorded. `memory --target` is the proposer's read view. |

**Graduation** (`aek improve graduate`, `graduation.py`): eval fixture tasks may now declare
`suite: capability|regression`, `polarity: should|should-not`, `counterpart: <task_id>` (must exist
with the opposite polarity) and `reference_solution: <path>`. All fields are optional and the
defaults keep existing fixtures unchanged. A capability task that passes every trial in at least
`--min-runs` runs is saturated. With `--write`, it is recorded in `.aek/improve/graduations.json`
and from then on is treated as regression (`effective_suite`).

## Trust boundaries

- **Proposer (untrusted):** reads the failure bundle, `aek improve memory` output, and the
  allowlist. It writes only `proposal.json`. It never sees the held-out store or signing keys.
- **Operator (trusted):** holds the held-out store, which must live **outside the repository**
  and is locked by SHA-256 in `.aek/improve/heldout.lock.json`. The operator runs the evals and
  the loop verbs.
- **Owner (approver):** signs out of band, for example with an SSH-signed tag
  `aek-approval/improve-<proposal_id>/improve-apply` checked by the design pack's `git-ssh-tag`
  verifier. Configure it in `.aek/improve/policy.yaml`:

```yaml
approval_verifier: "python3 design-pack/tools/verify_approval.py"   # any Base-protocol verifier
allow_globs: ["src/aek/assets/skills/**/*.md"]                      # optional: narrow only
```

The protected list in `policy.py` (`PROTECTED_GLOBS`) is not configurable. It covers Base core,
quality gates, the eval harness and graders, the improve loop itself, schemas, all `*.py`,
`pack.yaml`, verifiers, `allowed_signers`/`approvers.yaml`, held-out paths, eval fixture
manifests, tests, CI and all of `.aek/` (policy, memory, lock, decisions).

## Threat model

| Threat | Mitigation |
| --- | --- |
| Reward hacking: editing graders, validators, approval logic, tests or loop state | Non-configurable protected list. `git apply --numstat` cross-check. Smuggled headers are surfaced by hunk-length parsing. Binary patches are refused. Paths are checked again at apply. |
| Eval overfitting to the visible evolve set | Hidden held-out floor. Regression veto. Geometric-mean aggregate. Annealed edit budget. Complexity budget. |
| Held-out leakage | Store outside the repo, hash-locked. Intake refuses held-out runs. Screening runs the deterministic scan plus the optional critic. Evaluation keeps held-out results to a boolean. Tests assert held-out ids and text never appear in proposer-visible files. |
| Noise mistaken for improvement | Noise floor from A/A repeats. CI lower bound must be above 0. Screening refuses claims at or below the floor. |
| Unapproved or forged change | Verifier protocol. Digest bound to the diff and evaluation. Re-verification at apply. Any change to the proposal or evaluation after approval refuses apply. |
| Drift and accumulated cruft | Post-apply `outcome` with rollback. `remove` proposals. Memory surfaces removal candidates. A confirmed gain resets annealing. |
| Memory tampering or selective forgetting | Hash chain plus schema validation on every read. Append-only API. Negative outcomes are recorded. |

## Operator runbook (one round)

```sh
aek improve heldout-lock --heldout-dir ~/aek-heldout            # once, when the held-out set changes
aek eval --fixture F --arm aek --trials-per-arm 3 --output runs/noise-1   # repeat 2+ times
aek improve noise --run runs/noise-1/eval-run.json --run runs/noise-2/eval-run.json
aek improve intake --run runs/evolve-base/eval-run.json --out bundle.json --heldout-dir ~/aek-heldout
# proposer reads bundle.json + `aek improve memory --target skill:x`, writes proposal.json
aek improve screen proposal.json --bundle bundle.json --heldout-dir ~/aek-heldout
# run aek eval for each suite on HEAD (baseline) and on a worktree with the diff applied (candidate)
aek improve evaluate <id> --baseline evolve=... --candidate evolve=... \
  --baseline regression=... --candidate regression=... \
  --baseline heldout=... --candidate heldout=... --heldout-dir ~/aek-heldout
aek improve decide <id> --by owner        # after the owner signs the printed digest out of band
aek improve apply <id>
aek improve outcome <id> --baseline ... --candidate ... --heldout-dir ~/aek-heldout [--revert]
```

Exit codes: `0` ok, `1` error or precondition, `3` gate rejected/vetoed or rollback pending,
`4` approval refused.

## Not verified

- Proposal quality from a live proposer model.
- Long-horizon drift over many rounds.
- Real held-out curation.
- A real SSH-signed approval for an improve proposal (exercised only with a fixture verifier).

All of these need owner budget or data.

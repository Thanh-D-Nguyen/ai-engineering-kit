# M2 Cross-family RE-review: fix lanes 1 and 2, plus coordinator integration fixes

**PASS (pending CI)**

- **Reviewer:** Claude Code (Opus). I am independent of this work: I wrote the first review (`docs/reviews/M2-REVIEW.md` on `claude/aek-m2-review` @ `64afbba`, CHƯA ĐẠT, 0 P0 · 2 P1 · 5 P2 · 7 P3) and implemented none of the fixes.
- **Reviewed:** `codex/aek-m2-integration-2` @ `d6b2b00` vs base `9f228fc` (`git diff 9f228fc...HEAD`: 17 files, +1268/−125). This covers fix lane 1, fix lane 2, and coordinator commit `d6b2b00`.
- **Result:** all 2 P1 and 5 P2 findings are closed, and so are P3-1/2/3/4. No new P0, P1 or P2. There are 7 new non-blocking P3 notes (below).
- **CI caveat:** I did not check any GitHub Actions run. This verdict stays **PASS (pending CI)** until the coordinator confirms Actions are green on the exact reviewed commit `d6b2b00`.

## Environment and gate evidence I re-executed

macOS, framework Python 3.14.7, `PYTHONPATH=<worktree>/src`, `aek` = `python3 -m aek`. All scratch projects are under `/tmp/aek-m2rr/`. The scripts are in `/tmp/aek-m2rr/scripts/` (`p11.sh`, `p11b.sh`, `v1cmp.sh`, `p21.py`, `p12.py`, `p24.sh`). As instructed, I did not re-run the full suite; I relied on the coordinator's 162-passed gate for that.

| Check | Result |
| --- | --- |
| Targeted `pytest -q tests/test_packs_loader.py tests/test_config_packs.py tests/test_runs_engine.py tests/test_cli_run.py tests/test_cli_packs.py tests/test_v1_compat.py tests/test_schemas.py` | **PASS**: 79 passed, 1 warning (pytest-asyncio deprecation) |
| `ruff check src` / `mypy src` | **PASS**: `All checks passed!` / `Success: no issues found in 43 source files` |
| Coordinator fix `d6b2b00`: `cmp contracts/run-state.schema.json src/aek/assets/schemas/run-state.schema.json` | **PASS**: byte-identical |
| `d6b2b00` test edits | **PASS**: the changes are legitimate and weaken nothing. `test_schemas.py` adds `run-state.schema.json` to the exact-list assertion. `test_packs_loader.py` splits `TOOL_STEPS` (still asserted equal to the handler keys) from `STEPS` (+ `agent-review`, `decision-approve`), and also adds an `Invalid skill name` case and a "no hard-coded `Selected skills: none`" assertion. |
| Frozen v1 contract | **PASS**: `git diff 9f228fc...HEAD --stat -- contracts/` shows only the new `run-state.schema.json`. `contracts/project.schema.json` is untouched. |
| Single-writer lock regression (`TP_SLEEP=4` first run, second `aek run` on the same run id after 1.5 s) | **PASS**: second rc 1 `Cannot acquire lock for run 'lk': [Errno 35]`. The first run finished normally (rc 2 `awaiting_agent`). |
| Path containment regression (`--run ../x`; pack-skill target dir symlinked outside the repo) | **PASS**: `Invalid run id '../x'` / `Path escapes repository root … '.agents/skills/design-review/SKILL.md'`, rc 1. Nothing was written outside the repo. |

## The 8 required items

### 1. P1-1: `packs:` config through the CLI — **PASS**

**Repro `p11.sh`:** `aek init --adapter generic --adapter codex --no-sync`, then I appended `packs: [{id: aek-engineering}, {id: fixture-design, path: fixture-design}]`.

| Command | Result |
| --- | --- |
| `sync` | rc 0. AGENTS.md contains `## Fixture design pack` and its rule lines. `.agents/skills/design-review/SKILL.md` is staged from the manifest with `<!-- aek:managed-skill -->`. A second `sync` is all-unchanged. |
| `doctor` | rc 0 (`[OK] config`) |
| `status` | rc 1 `No AEK tasks exist yet` (correct for a fresh project) |
| `plan --task t1` | rc 0 |
| `status --task t1` | rc 0 |
| `verify --task t1` | rc 2 (semantic gates `NOT_RUN`, the expected engineering result) |

**Repro `p11b.sh`:** external-only config (`profile: studio`, `workflows: [basic-design]`, `packs: [{id: fixture-design, …}]`, adapters generic+codex).

| Command | Result |
| --- | --- |
| `sync` | rc 0. Writes the fixture rules and stages `design-review`. |
| `doctor` | rc 0 |
| `status`, `plan`, `verify` | each rc 1 `Error: engineering pack not enabled. Select 'aek-engineering' in packs.` |

Further checks:

- **Skill-staging safety:**
  - A user-owned `.agents/skills/design-review/SKILL.md` is refused (`Refusing to overwrite user-owned skill`, file content preserved).
  - `sync --remove` removes the staged pack skill and AGENTS.md (`removed=['.agents/skills/design-review']`).
- **v1 unchanged without `packs:` (`v1cmp.sh`).** I ran the same flow with `7cdc6bf` and HEAD sources: `init` with all five adapters, then `sync`, `plan`, `status` and `doctor`. All returned rc 0. `diff -r` of the two project trees (excluding `.git` and task state) is identical. The `init`, `sync`, `status` and `doctor` outputs are identical.

### 2. P1-2: liveness after upstream evidence loss / byte-identical agent output — **PASS**

**Repro `p12.py`:** test pack `tpack:flow` = tool `build` (in.txt→out.txt) → `agent-write` (kind `agent`, inputs `out.txt`, output `agent.txt`) → `decision-approve` (kind `decision`).

- **A. Delete only `build.evidence.json` after completion.**
  - Resume rc 0 `completed`. A second resume is also rc 0.
  - `build` re-executed (new `completed_at`, `invalidation_reason` null).
  - The agent and decision records are identical to the original completion, including the saved approval.
  - At `9f228fc` this was rc 2 `Regenerate stale output files…` forever.
- **B. Change `in.txt`, then rewrite byte-identical `agent.txt`.**
  - Resume rc 2 `awaiting_agent [Step inputs changed.]`. A plain resume is still rc 2, which is correct: explicit confirmation is required.
  - `aek run --agent-done agent-write` with the **same bytes** gives rc 3 `blocked_on_decision [Decision artifacts changed.]`. Then `decide approve` rc 0, and the final run is rc 0 `completed`.
  - A repeated `--agent-done agent-write` while not awaiting is rc 1 `Run 'r1' is not awaiting agent step 'agent-write'.`
- **D. Delete `agent-write.evidence.json`.**
  - Resume rc 2 `awaiting_agent [Step evidence changed or is missing.]`, then `--agent-done agent-write` gives rc 0 `completed`.
  - The approval survived, because the decision digest was unchanged.
- **Regression test:** `tests/test_runs_engine.py::test_missing_upstream_evidence_preserves_unchanged_agent_and_approval`.
- **Mechanism:** `src/aek/core/runs.py:456-459` (`--agent-done` guard) and `:502-511` (reopened agent steps need `--agent-done`). `stale_outputs` and the `stale` status are removed.

### 3. P2-1: Base load without `packs:` — **PASS**

**Repro `p21.py`:** a meta-path finder blocks `aek.packs*` and `_aek_local_pack*`. The Base config is `profile: studio`, `workflows: [basic-design]`, `skills: [design-review]`, with no `packs:`. I ran `render_agents_block(load_project_config(...))`:

| Source | Result |
| --- | --- |
| `7cdc6bf` | rc 0 |
| HEAD | rc 0 |
| `9f228fc` | rc 1, `Configured workflow 'basic-design' is not provided by any selected pack` |

The `7cdc6bf` and HEAD renders are byte-identical (`cmp` = 0, 340 bytes). No `aek.packs*` or `_aek_local_pack*` module was loaded. The mechanism is `src/aek/core/config.py:307`: when `packs` is absent, the config is returned unresolved. The hard-coded `Selected skills: none` line is gone from the engineering manifest `RULES_LINES` (`src/aek/packs/engineering/manifest_exports.py:11-12`).

### 4. P2-2: decide TOCTOU — **PASS**

**Repro `p12.py` E:** `tpack:sign` = a single decision over `spec.md`.

1. `run` → rc 3.
2. Wrote `unreviewed v2` to `spec.md`.
3. `decide approve` → rc 1 `Decision artifacts changed since the run stopped. Run 'aek run' again, then decide.` `decide reject` → the same rc 1 refusal.
4. `run-status` → rc 3, snapshot unchanged.
5. `run` → rc 3 with a refreshed fingerprint. `decide approve` → rc 0.
6. Drift after approval → `run` rc 3 `[Decision artifacts changed.]`.
7. `decide reject` → rc 4. Later `run` / `run-status` → rc 4.

The check is at `src/aek/core/runs.py:549-550`, under the writer lock. The old test `test_decide_binds_the_current_review_files` was rewritten deliberately: it now asserts that both approve and reject are refused against drifted artifacts and that the snapshot is preserved.

### 5. P2-3: run-state v1-freezable — **PASS**

**Repro `p12.py` F:** `tpack:tooldec` = tool step **`decision-log`** (plain `RunStepSpec`, a command writing `log.txt`) → decision `gate`.

- **Kind:** `decision-log` ran as `kind: tool` and completed. Kind is now declared (`RunStepSpec.kind`, `runs.py:116`). There is no id-prefix inference, and plain `StepSpec` is always `tool`.
- **Keys:** every step record has exactly these 14 keys: `id, kind, status, declared_outputs, inputs_fingerprint, outputs_fingerprint, outputs, evidence_path, evidence_digest, exit_code, decision, started_at, completed_at, invalidation_reason`. Unset values are `null`, as seen on the blocked `gate` record. The 13 top-level keys are always present.
- **Split and rename:** for `decision-log`, `outputs: ['log.txt']` and `evidence_path: .aek/runs/t1/decision-log.evidence.json`. The decision keys are `artifact_digest, by, decided_at, decision, note, step_id`.
- **Invalidation reason:** `invalidation_reason` is cleared on completion (item 2 A: `None` after re-execution).
- **Schema validated on load:**
  - With `steps[0].inputs_fingerprint` deleted, both `run-status` and `run` → rc 1 `Schema validation failed for run-state: steps.0: 'inputs_fingerprint' is a required property`. There is no traceback.
  - A legacy `evidence_refs` key → rc 1 `Additional properties are not allowed`.
- **Schema validated on save:** `test_invalid_generated_run_state_is_rejected_before_pack_validation`.
- **Exit codes:**
  - `run-status` returns `RUN_EXIT_CODES[status]`: 3 at a decision stop, 0 when completed, 4 when rejected, 2 when awaiting. A saved `running` snapshot returns 0, as documented in `--help`.
  - `decide` returns 0 for approve, 4 for reject, and 1 for a refusal.

### 6. P2-4: shipped fixture exercises handoff and decision — **PASS**

**Repro `p24.sh`:** real CLI with the shipped `examples/fixture-design`. I ran it on **both** the external-only config and the engineering + fixture config:

1. `run` → rc 2 `awaiting_agent` at `agent-review`, with 4 tool steps completed. `run-status` → rc 2.
2. Wrote `design-notes.txt`, then ran a plain `run` → rc 3 `blocked_on_decision` at `decision-approve`.
3. `decide approve` → rc 0.
4. `run` → rc 0, with all 6 steps `completed`. `deliverables/design.txt` exists.
5. Another `run` → rc 0, with the step records unchanged.
6. `run-status` → rc 0.

This matches the coordinator's probe, which used `--agent-done` on the initial handoff. The CLI test is `tests/test_cli_run.py::test_external_design_pack_runs_agent_handoff_and_decision`.

### 7. P2-5: selective invalidation — **PASS**

- **Repro `p12.py` A:** an upstream re-run with identical output leaves `agent-write` and `decision-approve` untouched. The approval record is identical.
- **Repro `p12.py` C:** this agent step declares no inputs. Changing `in.txt` re-runs `build`. The agent step stays `completed`, and only the decision (whose artifact set includes `out.txt`) is reopened.
- **Repro `p12.py` D:** a decision with deleted evidence and an unchanged digest completes again without a new approval.
- **Mechanism:** `runs.py:477-488` rechecks each step against its own fingerprints after its predecessors have run. An `approved` decision is carried over when its digest still matches.

### 8. P3-1/2/3/4 — **PASS**

- **P3-1:** `grep ModuleNotFoundError src/aek/cli.py` finds nothing. `_resolve_run_pack` imports directly.
- **P3-2:** `python3 -m aek.cli --version` prints `aek 0.1.0`, rc 0 (`cli.py:924-925`).
- **P3-3:** `aek run --workflow aek-engineering:feature` returns rc 1 `aek-engineering workflows run via 'aek plan' and 'aek verify'.` I checked both explicit `packs:` and implicit (v1 config) selection. No `.aek/runs/<id>` directory is created.
- **P3-4:** I moved the fixture skill to `docs/review/SKILL.md`, updated `pack.yaml`, and deleted the `skills/` dir. `aek run` preflight still passes (rc 2 `awaiting_agent`) through `pack.manifest.skills` (`runs.py:209-213`). Test: `test_preflight_resolves_manifest_skill_at_nonstandard_path`.

### Accepted follow-ups P3-5 / P3-6 / P3-7

Neither lane report claims to record them, and no file in this tree mentions them (`grep -rniE 'P3-5|P3-6|P3-7|per-run-id|trust model' --include='*.md'` finds only unrelated older reviews). `docs/reviews/M2-REVIEW.md` lives only on `claude/aek-m2-review`. This is not a blocker, per the packet. **Action for the coordinator:** record the three accepted follow-ups (per-run-id lock scope, the pack-code trust model, and a crash leaving `running`) in `STATE.md` or the M3 plan when you update the milestone.

## New findings

No P0, P1 or P2. All of the following are P3 and non-blocking.

### P3-A: An explicit `packs:` selection that includes `aek-engineering` drops the engineering heading and skill-selection guidance from the managed block

- **Where:**
  - `src/aek/packs/engineering/manifest_exports.py:11-12` keeps only the three generic bullets.
  - `src/aek/core/config.py:312-321` (`resolve_project_packs`) adds no project heading or skills line, although the comment says these "belong to the caller".
- **Repro (ran, `p11.sh`):** the AGENTS.md block begins directly with `- **Before editing:** …`. Compared with the v1 block it is missing:
  - `## AEK Harness (profile: … | project: …)`
  - `- **Selected skills:** …`
- **Impact:** this applies only to the new opt-in `packs:` configs. The agent loses the hint about which skills to load on `STANDARD`/`DEEP` tasks, now including pack skills such as `design-review`.
- **Fix:** render the heading and a `Selected skills: <config.skills>` line from the resolved config in `resolve_project_packs`, or in the engineering wrapper when engineering is selected. Alternatively, record the omission as intended.

### P3-B: `aek approve` and `aek init` (on an existing config) dump the raw v1 schema error for an external-only `packs:` config

- **Where:** `src/aek/cli.py:90` and `:431` still call `load_project_config(repo_root)` without `require_engineering=True` or `for_adapters=True`.
- **Repro (ran, `p11b.sh`):** both `aek approve --task t1 --gate human` and `aek init --no-sync` return rc 1 with:
  `Schema validation failed for project: profile: 'studio' is not one of [...]; workflows.0: 'basic-design' is not one of [...]`
- **Fix:**
  - `approve`: use `require_engineering=True`, which gives the same clear message as `plan`/`verify`/`status`.
  - `init` on an existing config: use `for_adapters=True`.

### P3-C: A snapshot can show downstream steps `completed` while an upstream step is reopened

- **Repro (ran, `p12.py` B):** after `in.txt` changed, the persisted state is `agent-write=awaiting_agent[Step inputs changed.]` and `decision-approve=completed`.
- **Why it is safe:** the decision is re-validated by digest before it can count (it re-blocks with `Decision artifacts changed.`). The behaviour is safe, but M3 consumers of `run-state` v1 must not read per-step `completed` as current once the run is stopped earlier.
- **Fix:** document in `contracts/run-state.schema.json` (description) or the M3 notes that only steps before `stop_step` are authoritative. Do not reset them to `pending`, because that would undo P2-5 reuse.

### P3-D: `_EngineeringRunHandlers` is a `dict` subclass whose `get()` raises

- **Where:** `src/aek/core/packs.py:67-71, 271`.
- **Problem:** this is brittle. Iteration, `in` and `[]` behave like an empty dict, and only `.get()` signals the error. It works today because `_preflight` calls `.get()` first.
- **Fix:** check explicitly in `_resolve_run_pack`/`execute_run` with `if pack.manifest.id == ENGINEERING_PACK_ID: raise ValueError(...)`, and keep `handlers` as a plain dict.

### P3-E: Three copies of the run-state schema

- **Where:** `src/aek/core/runs.py:45-112` builds the runtime dict in code. Since `d6b2b00`, the identical bundled asset `src/aek/assets/schemas/run-state.schema.json` ships too but is unused at runtime.
- **Current state:** the parity tests (`test_published_run_state_schema_matches_runtime`, `test_bundled_schemas_match_contracts`) prevent drift.
- **Fix (simplify):** load the bundled asset with the existing schema loader and delete the in-code copy.

### P3-F: `format: date-time` is not enforced in this environment

- **Repro (ran):** I set `created_at` to `"not-a-date"` in `.aek/runs/e2e/state.json`. `run-status` printed the state, with no validation error.
- **Cause:** `FormatChecker` validates `date-time` only when the optional `rfc3339-validator` is installed.
- **Note:** this is the same class of behaviour as the existing v1 `evidence.schema.json` and is informational. Either add the extra as a dependency, or drop the reliance on `format` for freeze guarantees.

### P3-G: Initial agent handoffs accept pre-existing files on a plain rerun

- **Where:** `runs.py:502-511`.
- **Behaviour:** on the *first* handoff, a declared output file that is already present (for example, left over from an earlier attempt) is accepted by the next plain `aek run` without `--agent-done`. Only reopened steps need explicit confirmation.
- **Status:** the M2FIX2 report documents this as a design choice, and it is acceptable for M2. Consider requiring `--agent-done` uniformly when the M3 agent integration lands.

## Remove / simplify

- `_EngineeringRunHandlers` (P3-D).
- The in-code `_RUN_STATE_SCHEMA` copy (P3-E).

**CI (coordinator-verified):** Success 6/6 on d6b2b00 — https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/46485437210

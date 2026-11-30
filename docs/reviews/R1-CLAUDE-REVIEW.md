# Gate R1 — Independent Review (Claude Opus 5.5)

- **Scope:** Phase 2 vertical slice, `main` @ `737c8c0` (diff `d496a0c..737c8c0`).
- **Protocol:** `docs/REVIEW-CLAUDE-LEAN.md`. `PHASE-02-REPORT.md` self-assessment not read.
- **Read:** `BRIEF.md`, `STATE.md` (status lines), packet architecture excerpt, `cli.py`,
  `core/{router,state,config,profiles,context}.py`, `quality/{gates,runner}.py`,
  `adapters/{antigravity,base,generic}.py`, `contracts/*.schema.json`, test names and key asserts.
- **Re-ran:** `python3 -m pytest -q` (Python 3.14.7, pytest on PATH) → **18 passed, 1 warning** (PASS).
- **Reproductions:** scratch git fixtures in `/tmp` with `HOME` redirected, CLI run via
  `PYTHONPATH=src python3 -m aek`. Every finding marked **[repro]** was reproduced; the steps are in the Appendix.
- **Gate verdict: FAIL.** Fix the three P0s and the P1s, then run a focused re-check (no full re-review needed).

## Findings

### P0 (fix before R1 passes)

P0 — `src/aek/quality/gates.py:356-358, 408-410` — Semantic and human-decision entries are copied from the prior `evidence.json` on every run and have no input fingerprint. **[repro A]** Record `architecture-and-requirements=PASS` + `breaking_change=PASS`, then rewrite `src/a.py` entirely; `aek verify` returns `overall_status: PASS`, exit 0 — Approvals and reviews made on old code still count after any later code change, so the semantic and human gates are fail-open — Store an `inputs_fingerprint` (scope file hashes + HEAD) on each semantic/human entry. When it no longer matches, reset the entry to `NOT_RUN`. In `evaluate_evidence_staleness`, flag these entries as stale too.

P0 — `src/aek/quality/gates.py:263-280, 335` + `aggregate_overall_status:193-203` — If every configured check is `NOT_APPLICABLE` (its `applies_to` doesn't match), nothing runs, yet the code change is reported as PASS. The `no-deterministic-checks` guard only fires when `config.checks` is empty. **[repro C]** Standard profile with one check `applies_to: [src/**]`; edit `lib/z.py`; `aek verify` → `t: NOT_APPLICABLE`, `overall_status: PASS`, exit 0 — A code change passes with zero checks executed. That is the "NOT_RUN treated as success" failure mode BRIEF forbids — Emit the blocking `NOT_RUN` entry whenever the active scope touches code and no required check ran (or was cached). Better still, emit one per `required_check_kinds` kind that had no applicable check.

P0 — `src/aek/quality/gates.py:101-106` — If no `watch_paths` is set, the check fingerprint is the hashes of changed/target files only. `git_head` is added only when there are no changed files. **[repro D]** Verify PASS with `src/a.py` dirty; commit a breaking change to `src/b.txt` (a.py stays dirty with the same content); `aek verify` → `PASS (cached)`, exit 0, while `--no-cache` gives `FAIL` — The cache returns a PASS for a check that currently fails. This hits every auto-detected `npm-*` check, since none has `watch_paths` (`core/config.py:144-171`) — Always include `aek:git_head` in the fallback fingerprint (plus the staged/unstaged diff hash). Add a regression test for this scenario.

### P1

P1 — `src/aek/core/profiles.py:33-35`, `contracts/project.schema.json:31,112` — `policy_overrides` can replace any policy key, including lowering `regulated` limits. **[repro E]** `profile: regulated` + overrides `{min_path_for_code: FAST, required_check_kinds: [], require_all_policy_kinds_configured: false, require_semantic_review_on: [], require_human_decision_on: []}` → `doctor` reports `valid (profile=regulated)`; a `--security-impact` task gets no human gate — Profiles can be silently weakened, and the evidence still says `profile: regulated`. This contradicts architecture §3.1 ("never silently downgrade … without check_waiver") — Make overrides raise-only: lists union, `min_path_for_code` = max, `fast_path_max_files` = min, booleans OR. Reject any downgrade unless a recorded `check_waiver` exists. Record the overrides digest in the evidence.

P1 — `src/aek/quality/gates.py:428-456`, `src/aek/cli.py:306-317` — A "human decision" is any CLI call with `--decision/--rationale/--approver` strings. There is no interactive confirmation and no provenance. **[repro A]** recorded `breaking_change=PASS --approver me` from a non-interactive shell — The agent being governed can approve its own sensitive, security or breaking changes, so the human-authority gate is cosmetic — Require an interactive TTY prompt (refuse non-TTY recording, or mark it `recorded_via: non-interactive` and treat that as `NOT_RUN`) on a separate `aek approve` command. Document that an agent with shell access can still forge this, and that real enforcement needs a commit or signature by a human.

P1 — `src/aek/adapters/antigravity.py:26, 127-139, 343-350`; `tests/test_e2e_vertical_slice.py:70-72` — The adapter writes `.agents/skills.json` → `~/.aek/skills`. Per STATE.md "Open questions", live `agy` shows `NONE` skills for external paths. Yet `doctor` reports that entry as `ok` and `healthy: true`, and the e2e test asserts this — The vertical slice is not end-to-end. The "skill selection" leg does not load in the primary agent, so the acceptance criteria "Skills load selectively" and "Antigravity verified by actual usage" are unmet, and `doctor` gives a false-healthy signal — Decide ADR-0005 now. Recommendation: stage skills into a gitignored workspace-local `.aek/skills/`, which `agy` has been verified to load from workspace-relative paths; it also pins versions per repo and removes skew from the global `~/.aek/skills`. Then re-run the live `agy` check and record its output. Until it passes, `doctor` must say `warn: skills UNVERIFIED in agy`, not `ok`.

### P2

P2 — `src/aek/core/state.py:378-409` — Re-running `aek plan --task X` re-routes from scratch. Earlier risk flags are dropped and the route can drop to a lower tier. No escalation or downgrade record is written. **[repro B2]** `--security-impact` → DEEP; re-plan without the flag → FAST, `escalations: []` — Contradicts architecture §3.1 ("never silently downgrade"); a task already marked high risk can be quietly un-marked — On an existing task, OR the boolean risk signals with the stored ones, merge `sensitive_paths_matched`, and keep `max(existing.path, decision.path)` unless an explicit, recorded downgrade decision exists.

P2 — `src/aek/core/config.py:118` + packet §4 — The auto-detected check is a bare `pytest -q` run via `/bin/sh`. The e2e test fails (exit 127) when `pytest` is not on PATH, and 127 is reported as a test `FAIL` — The check is environment-dependent, so the evidence reports a tool-missing problem as a code failure, and the e2e test is flaky across shells/CI — Detect `python -m pytest -q`, preferring the repo's `.venv` interpreter if present. Map exit 126/127 to `NOT_RUN` with reason `command not found` (still fail-closed). Make the e2e fixture check use `sys.executable -m pytest`.

P2 — `contracts/task-state.schema.json:141`, `contracts/eval-run.schema.json:57` (and their `assets/schemas` copies) — `"minLength": 1` is set on arrays. That keyword only applies to strings, so it does nothing here — Empty `phases` validates, and an eval run with **zero trials** validates as `VALID eval-run` (an eval-methodology hole) — Change to `minItems: 1` in both copies and add negative tests.

P2 — `src/aek/quality/gates.py:27, 65-73, 94-99` — With `watch_paths` set, every `verify`/`status` walks the whole tree with `os.walk`. It skips only a fixed dir list (e.g. `venv/`, `build/`, `dist/`, `target/` are walked) and ignores `.gitignore` — Hashing is O(repo) on every call, and ignored or generated files trigger cache misses: the small-task-pays-big-cost failure mode — Enumerate candidates with `git ls-files -co --exclude-standard`, and fall back to the walk only outside git.

P2 — `tests/test_adapters.py:20`, `tests/test_e2e_vertical_slice.py:24`; `tests/test_gates.py:75-76`, `tests/test_invalidation.py:38-45`; no `.github/` — Tests isolate home with `HOME` only. On Windows `Path.home()` reads `USERPROFILE`, so tests would write to the real `~/.aek`. `sys.executable` is put unquoted into `shell=True` commands, which breaks on paths with spaces — The Windows/macOS/Linux portability claim in AGENTS.md rule 5 is unverified — Patch `aek.adapters.antigravity.user_skills_dir` in tests (or also set `USERPROFILE`), quote with `shlex.quote`/`subprocess.list2cmdline`, and add a minimal 3-OS CI matrix running `pytest`.

### P3

P3 — `src/aek/cli.py:410-415` — `aek eval` with no `--validate` prints "not implemented" and exits 0 — A non-implemented command returns success — Exit 2 (NOT_RUN), or remove the subcommand until Phase 4.

P3 — `src/aek/quality/runner.py:47` — A check's `cwd` can leave the repo (`cwd: "../.."` accepted by `doctor`) — A config-controlled command can run outside the target repo — Reject a resolved `workdir` that is not inside `root`.

P3 — `src/aek/core/config.py:265-268` — `ensure_aek_gitignore` overwrites `.aek/.gitignore` whenever its content isn't exactly `tasks/\n` — User edits are silently clobbered (violates invariant 3) — Append the `tasks/` line if missing; never rewrite.

P3 — `src/aek/adapters/antigravity.py:29-31, 220-230` — Skills are staged in one global `~/.aek/skills`, shared by all repos — Projects pinned to different AEK versions overwrite each other's skills (last sync wins) — Resolved by the workspace-local staging proposed in P1.

## Verdict

The evidence does not yet show that AEK beats native agent behaviour, and in its current state the quality harness can certify work it never verified. The deterministic core has real value: the two-axis router gives a one-file, low-risk edit a 3-phase FAST path, with no LLM calls and minimal ceremony. Per-check SHA-256 caching is the right mechanism against the "40-minute one-line change" failure. Conflict-safe AGENTS.md/JSON merging and the ≤1.5 KB block keep context injection small. But the 25%-weight "Evaluation & Quality Gates" pillar has three reproduced fail-open paths: stale approvals carry over, all-N/A reports PASS, and the cache returns a stale PASS. Profiles can be quietly weakened, and human approval can be granted by the agent itself. The Antigravity skill-loading leg of the vertical slice does not work in the real agent, while `doctor` reports healthy. No comparative eval exists yet (expected for Phase 4), so any value claim is untested. The 18 passing tests are real, but they don't cover the failure modes above, so they give partial false confidence. R1 should FAIL. The fixes are small and local: fingerprint the semantic/human entries, add HEAD to the cache key, fix the all-N/A path, make overrides raise-only, and make the ADR-0005 skills-path decision with a live `agy` re-check. None of them needs new architecture.

## Remove / simplify

- **Planning-phase fingerprinting + `--complete-phase` ceremony** (`core/state.py` `PLANNING_PHASES`, `compute_phase_fingerprint` planning branch; `cli.py` `--complete-phase` on `plan`/`status`): AEK never runs or gates these phases. They are self-reported labels that cost the agent extra calls. Keep only the `verify`/`validate` phase and check-level caching until the Phase 4 eval shows that phase tracking helps resumption.
- **`GenericAdapter`** (`adapters/generic.py`): it writes the identical AGENTS.md block. Make Antigravity = generic block + skills.json (one code path) rather than two adapters managing the same file.
- **Four copies of atomic-write helpers** (`state.py:_atomic_write_json`, `gates.py:_atomic_write_json`, `config.py:_atomic_write_text`, `adapters/base.py:atomic_write_text`): keep one.
- **`aek eval` stub**: drop the no-arg branch; keep `--validate` only (or move it under `doctor`).
- **`_walk_repo_files` + `SKIP_WALK_DIRS`**: replace with `git ls-files` (see P2).

## Appendix — reproduction steps (for regression tests)

Each run: `git init` fixture, `.aek/project.yaml` with `adapters: [generic]`, CLI `PYTHONPATH=src python3 -m aek`.

- **A** (standard; check `{id: t, kind: test, command: "true", applies_to: ["src/**"]}`):
  `plan --task a --files src/a.py --breaking-change` → edit → `verify --record-semantic architecture-and-requirements=PASS --notes ok --record-decision breaking_change=PASS --decision ok --rationale ok --approver me` → rewrite `src/a.py` → `verify --task a` ⇒ `PASS`, exit 0.
- **C** (same config): `plan --task c --files lib/z.py` → create `lib/z.py` → `verify --task c` ⇒ `t: NOT_APPLICABLE`, `PASS`, exit 0.
- **D** (standard; check `{id: t, kind: test, command: "grep -q ok src/b.txt"}`, no `watch_paths`): `plan --task d --files src/a.py` → edit a.py → `verify` PASS → `echo BROKEN > src/b.txt; git commit src/b.txt` (a.py still dirty) → `verify` ⇒ `PASS (cached)`; `verify --no-cache` ⇒ `FAIL`.
- **B2**: `plan --task b2 --files src/a.py --security-impact` ⇒ DEEP; `plan --task b2 --files src/a.py` ⇒ FAST, `escalations: []`.
- **E** (`profile: regulated` + downgrade `policy_overrides`, `checks: []`): `doctor` ⇒ `valid (profile=regulated)`; `plan --security-impact` ⇒ DEEP with no human gate in `verify`.

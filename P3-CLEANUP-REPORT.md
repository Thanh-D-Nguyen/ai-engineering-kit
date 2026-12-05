> This file holds two reports. The earlier M1-REVIEW P3 cleanup (commit `80f7da1`) is first, unchanged. The FIN-P3 closeout for the deferred M2 P3 notes follows it and ends with the marker line.

# AEK P3 Cleanup Report

**Branch:** `antigravity/aek-p3-cleanup` (based on `87b4ff7`)  
**Spec:** `/tmp/AEK_P3_TASK.md` & [`docs/reviews/M1-REVIEW.md`](docs/reviews/M1-REVIEW.md) (2 P3 findings + Remove/Simplify list)  
**Environment:** Login `zsh`, framework Python `3.14.7`, `PYTHONPATH=src`

## Commits

1. `1baff42` — `refactor(core,engineering): type ContextHints.ignore_paths as Sequence and move base_commit to GitFilesystemContextProvider (P3)`
2. `88e5088` — `refactor(core,packs): remove unused workflow/pack helpers and freeze DEFAULT_SKILLS (P3)`
3. `9015f12` — `refactor(engineering): consolidate POLICY_PATH_ORDER into shared PATH_ORDER (P3)`
4. Final commit — `docs(p3-cleanup): add P3-CLEANUP-REPORT.md`

---

## Work Item Summaries & Grep Evidence

### 1. `core/context.py` & `GitFilesystemContextProvider` (`1baff42`)

- [`src/aek/core/context.py`](src/aek/core/context.py):
  - Imported `Sequence` from `collections.abc`.
  - Changed `ContextHints.ignore_paths` from `list[str] = ()  # type: ignore[assignment]` to `Sequence[str] = ()`, removing the type-ignore suppression.
  - Removed Git-specific `base_commit: str | None = None` from Base `ContextHints`.
- [`src/aek/packs/engineering/git_scope.py`](src/aek/packs/engineering/git_scope.py):
  - Added `def __init__(self, base_commit: str | None = None) -> None:` on `GitFilesystemContextProvider` (preserving 0-arg construction, e.g., `tests/test_security_and_packaging.py:133`, and `ContextProvider.discover(self, repo_root: Path, hints: ContextHints)` conformance).
  - Updated `GitFilesystemContextProvider.discover` to pass `base_commit=self.base_commit` to `get_git_changed_files`.
- [`src/aek/packs/engineering/state.py`](src/aek/packs/engineering/state.py):
  - Updated `GitFilesystemContextProvider(base_commit=existing["base_commit"] if existing else None)` and removed `base_commit=...` from the `ContextHints(...)` call.

### 2. Dead Code Removal & Immutable `DEFAULT_SKILLS` (`88e5088`)

Pre-edit grep across `src/` and `tests/` established caller counts for every named item:

| Item | Action | Pre-edit grep evidence (`src/` + `tests/`) | Post-edit grep (`src/` + `tests/`) |
| --- | --- | --- | --- |
| `lookup_workflow_step` (`core/workflows.py`) | Deleted | 0 external callers (defined `core/workflows.py:50`; only called by dead `get_workflow_step` in `packs/engineering/workflows.py:13,419`) | 0 matches |
| `get_workflow_step` (`packs/engineering/workflows.py`) | Deleted | 0 callers (defined `packs/engineering/workflows.py:416`; re-exported `packs/engineering/__init__.py:30,74`) | 0 matches |
| `DEFAULT_WORKFLOWS` (`packs/engineering/workflows.py`) | Deleted | 0 callers (defined `packs/engineering/workflows.py:39`; re-exported `packs/engineering/__init__.py:25,61`) | 0 matches |
| `DEFAULT_SKILLS` (`packs/engineering/workflows.py`) | Frozen to `tuple[str, ...]` | 3 active uses (`packs/engineering/config.py:23,37,62`, `packs/engineering/__init__.py:24,43,60`) | Kept as immutable `tuple[str, ...]` |
| `EngineeringPack.name` (`packs/engineering/__init__.py`) | Deleted | 0 callers | 0 references on `EngineeringPack` |
| `EngineeringPack.workflow_names` (`packs/engineering/__init__.py`) | Deleted | 0 callers | 0 matches |
| `EngineeringPack.builtin_profiles` (`packs/engineering/__init__.py`) | Deleted | 0 callers | 0 matches |
| `EngineeringPack.workflows` (`packs/engineering/__init__.py`) | Deleted | 0 callers (0 `.workflows` accesses on `EngineeringPack`; all `.workflows` matches are on `ProjectConfig` in `config.py`, `router.py`, `adapters/base.py`, `tests/test_v1_compat.py`) | 0 matches on `EngineeringPack` |
| `get_engineering_pack` (`packs/__init__.py`) | Deleted | 0 external callers (defined `packs/__init__.py:8`; only called internally by `get_default_pack` at `packs/__init__.py:15` and listed in `__all__`) | 0 matches |
| `get_default_pack`, `EngineeringPack`, `ENGINEERING_PACK`, `default_workflows`, `default_skills`, `resolve_policy` | Kept | Retained as active internal descriptor surface (`get_default_pack` now returns `ENGINEERING_PACK` directly) | Active |

### 3. Consolidate `POLICY_PATH_ORDER` into `PATH_ORDER` (`9015f12`)

- **Pre-edit grep evidence:** `POLICY_PATH_ORDER` had 0 external callers across `src/` and `tests/` (only defined at `packs/engineering/profiles.py:18`, referenced at `profiles.py:21,32`, and re-exported in `packs/engineering/__init__.py:11,65`).
- **Change:** Deleted `POLICY_PATH_ORDER` from [`src/aek/packs/engineering/profiles.py`](src/aek/packs/engineering/profiles.py) and its re-export in [`src/aek/packs/engineering/__init__.py`](src/aek/packs/engineering/__init__.py); imported shared `PATH_ORDER` from `aek.packs.engineering.router` into `profiles.py` for `ENGINEERING_POLICY_SCHEMA.ordered_enums["min_path_for_code"]`.
- **Circular-import & identity verification:** Isolated imports of `aek.packs.engineering.profiles` and `aek.packs.engineering.router` succeed cleanly, and `ENGINEERING_POLICY_SCHEMA.ordered_enums["min_path_for_code"] is PATH_ORDER`.
- **Post-edit grep:** 0 remaining matches for `POLICY_PATH_ORDER` across `src/` and `tests/`.

---

## Verification Results

- **Full test suite (`zsh -l -c 'eval "$(fnm env)" && PYTHONPATH=src python3 -m pytest -q'`):**
  - `95 passed, 1 warning in 80.23s (0:01:20)` (exit `0`; includes `tests/test_v1_compat.py` verifying byte-identical `AGENTS.md` / adapter managed blocks and `FAST` routing weight/subprocess behavior).
- **Linter (`zsh -l -c 'ruff check src'`):**
  - `All checks passed!` (exit `0`; `tests/` untouched).
- **Type checker (`zsh -l -c 'mypy src/aek --ignore-missing-imports'`):**
  - `Success: no issues found in 40 source files` (exit `0`).
- **Runtime assertions (`PYTHONPATH=src python3 -c "..."`):**
  - `ENGINEERING_POLICY_SCHEMA.ordered_enums["min_path_for_code"] is PATH_ORDER`
  - `isinstance(DEFAULT_SKILLS, tuple)`
  - `not hasattr(ContextHints(target_files=[]), "base_commit")`

---

# FIN-P3: deferred M2 P3 notes and tests/ Ruff debt (closeout)

**Branch:** `agy/p3-cleanup`, based on merge-base `2bea129` with main `002d7dd`. The only difference between them is in `STATE.md`.
**Brief:** `/tmp/AEK_FIN_P3_TASK.md`.
**Sources (read-only):** `docs/reviews/M2-REREVIEW.md` (P3-A–G) and `docs/reviews/M2SUPP-REVIEW.md` (P3-1–5).
**Closeout lane:** Claude Opus, 2026-12-05. The implementation lane died at about 13:07 JST after five commits and before writing this report. The closeout lane did not write the code. It reviewed the commits, re-ran every gate and wrote this report. It made no code changes.

The earlier P3 cleanup report (M1-REVIEW, commit `80f7da1`) is kept unchanged above this section.

## Commits under review

| Commit | Scope |
| --- | --- |
| `a804421` | fix(P3-A, P3-B): restore the engineering guidance and pack-aware CLI loading |
| `a393755` | fix(P3-D–G, P3-1–3): simplify run validation and guard first handoffs |
| `0637108` | fix(P3-5): serialize cross-run artifact use with upstream writers (and docs for P3-C, P3-4, P3-5) |
| `9f7f418` | test(lint): clear the 21 existing Ruff findings (tests/ only) |
| `01f359a` | fix(P3-5): narrow the declared cross-run input types (for mypy) |

Diff from the merge-base: 24 files, +188/−169. That is within the brief's budget of about 600 lines but over its guideline of 15 files. Most of the extra files are the mechanical Ruff edits in tests/.

## Gate (login zsh, framework Python 3.14.7, `PYTHONPATH=src`)

```text
$ zsh -l -c 'ruff check src/ tests/'
All checks passed!                                    exit 0
$ zsh -l -c 'mypy src/aek'
Success: no issues found in 44 source files           exit 0
$ zsh -l -c 'PYTHONPATH=src python3 -m pytest -q -p no:cacheprovider'
FAILED tests/test_runs_engine.py::test_malformed_run_state_is_rejected_before_pack_validation
1 failed, 190 passed, 1 warning in 162.04s            exit 1
```

**Failure cause (environment, not code):** P3-F declares `rfc3339-validator>=0.1.4` in `pyproject.toml`. The framework interpreter does not have it installed: `import rfc3339_validator` raises `ModuleNotFoundError`. That interpreter's `aek` is an editable install pointing at a different worktree (`aek-phase02`), so its dependencies were never refreshed. Without the package, `FormatChecker` skips `date-time`, which is the exact problem P3-F describes. CI runs `pip install -e ".[dev]"` and would install it.

**Check with the declared dependencies installed:** an isolated venv (`/tmp/aek-finp3-venv`, `--system-site-packages` plus `rfc3339-validator 0.1.4`, Python 3.14.7). The global interpreter was not modified.

```text
$ PYTHONPATH=src /tmp/aek-finp3-venv/bin/python -m pytest -q -p no:cacheprovider
191 passed, 1 warning in 140.98s                      exit 0
```

**Test count:** 190 collected at the merge-base and 191 on the branch. The +1 is `tests/test_m2_supplement.py::test_invalid_output_schema_stops_before_dispatch`, the P3-1 regression test. The other P3 regression assertions were added inside existing tests. Commit `9f7f418` adds and removes no `assert` lines (checked with grep: 0 and 0) and adds no `noqa` or per-file ignores.

### Cross-repo check: the downstream design pack against this branch

The kiokoto-design design pack is the main external consumer of the run engine. Its suite was run against this branch's `src`, from the `kd-real-approval` worktree, using the venv above.

```text
$ PYTHONPATH=<aek-p3-cleanup>/src /tmp/aek-finp3-venv/bin/python -m pytest design-pack/tests -q
FAILED design-pack/tests/test_dd_workflow.py::test_c4_and_change_request_drill_reuses_unaffected_steps_after_fd_accepts
  test_dd_workflow.py:53  assert 'f2-draft-fd' == 'f4-draft-dt'
1 failed, 270 passed                                  exit 1
```

Against AEK main (`002d7dd`) the same suite gives 271/271 passed. A scratch copy of this branch's `src` with only the P3-G guard removed (`src/aek/core/runs.py:699-703`) makes the failing test pass (1 passed). The P3-G change alone causes the regression. The test starts a second FD run (`fd-v2`) in a project where `function-design.json` already exists from the first run. Under P3-G the second run now requires `--agent-done` at its first handoff.

## Triage of all 12 notes (plus P3-6)

| Note | Disposition | Evidence | Closeout verdict |
| --- | --- | --- | --- |
| P3-A: packs selection drops the engineering heading and skills line | fixed | `a804421`. `src/aek/core/config.py:312-330` (`resolve_project_packs(..., engineering_rules=)`) and `src/aek/packs/engineering/config.py:81`. Test: `tests/test_cli_packs.py:28-30` (heading plus `Selected skills` containing `design-review`). | holds |
| P3-B: `approve`/`init` show the raw v1 schema error | fixed | `a804421`. `src/aek/cli.py:90` (`init`, `for_adapters=True`) and `src/aek/cli.py:431` (`approve`, `require_engineering=True`). Test: `tests/test_cli_packs.py:46-51`. | holds |
| P3-C: snapshot shows stale downstream `completed` | fixed (docs, as the note recommends) | `0637108`. `docs/architecture.md:265-271` says only steps before `stop_step` are current. Steps are not reset, so P2-5 reuse is kept. | holds |
| P3-D: `_EngineeringRunHandlers` dict subclass | fixed | `a393755`. The class is deleted (`grep -rn _EngineeringRunHandlers src tests` finds nothing). There is an explicit check at `src/aek/core/runs.py:308-309`, and `handlers=dict(handlers)` in `src/aek/core/packs.py`. | holds |
| P3-E: three copies of the run-state schema | fixed | `a393755`. The in-code `_RUN_STATE_SCHEMA` is deleted. `_validate_run_state` (`src/aek/core/runs.py:423-424`) loads the bundled asset. The parity test `tests/test_runs_engine.py:289-293` now compares the contract with `load_schema("run-state")`. | holds |
| P3-F: `format: date-time` not enforced | fixed (dependency declared) | `a393755`. `pyproject.toml:30` declares `rfc3339-validator>=0.1.4`. Test: `tests/test_runs_engine.py:298-302`. | **holds in code; fails in the local gate interpreter** because the dependency is not installed there (see Gate) |
| P3-G: first handoff accepts pre-existing outputs | fixed (`--agent-done` now required when outputs exist before the first handoff) | `a393755`. `src/aek/core/runs.py:699-703`. Test: `tests/test_cli_run.py:194,204-206`. | **does not hold cleanly.** It breaks the downstream design-pack test above. The note said "consider … when the M3 agent integration lands", and the brief froze v1 behaviour. Needs an owner decision (see Remaining items). |
| P3-1: late schema-ID resolution | fixed | `a393755`. `_preflight` loads and checks every `output_schemas` ID before dispatch (`src/aek/core/runs.py:353-362`). Test: `tests/test_m2_supplement.py:71-80` (the note's `{"type": 7}` repro: exit 1, no output, no state). | holds |
| P3-2: undeclared `referencing` import | fixed | `a393755`. `pyproject.toml:29` declares `referencing>=0.28.4`. | holds |
| P3-3: registry chosen by sniffing the name | fixed | `a393755`. `src/aek/core/schemas.py:76-79` takes an explicit `registry`. `validate_against_schema` passes `Registry()` (`:96-97`). The only other callers (`core/config.py:183,188`, `schema_name="project"`) did not get the empty registry before and still do not, so behaviour is unchanged. | holds |
| P3-4: approval record lacks `role` (§2.4) | moot by design (documented) | `0637108`. `docs/architecture.md:278-283`. The role-bearing §2.4 record is a design-pack artifact: `kiokoto-design design-pack/schemas/test-handoff.schema.json $defs.approval_ref` requires `role, approver_identity, verified_by, artifact_set_sha256, decided_at, decision`. The pack verifier's acceptance also carries `role` (see the real run in `kiokoto-design 2a2954c`). | holds |
| P3-5: cross-run read without the upstream lock | fixed | `0637108` and `01f359a`. `_lock_referenced_runs` (`src/aek/core/runs.py:168-178`) holds each referenced run's lock through dispatch and persistence (`:614`, `:648-652`) and in `record_decision` (`:742`, `:754`). The lock is non-blocking, so a busy upstream gives an error that can be retried. Test: `tests/test_m2_supplement.py:139-142`. Documented at `docs/architecture.md:273-277`. | holds. Note: a busy upstream records the downstream step as `failed` until the next `aek run` retries it. This is documented. |
| P3-6 (M2SUPP-REREVIEW): the regression test plants no legacy receipt | already fixed before this branch | `tests/test_m2_supplement.py:355-356` writes `decision-<digest>.json` with the recorded decision before the verifier is replaced. It was introduced in `22c72d1` (on main). | holds |

## Remaining items (why this is INCOMPLETE)

1. **Gate interpreter missing a declared dependency (owner, one command):**
   `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pip install 'rfc3339-validator>=0.1.4'`
   Then re-run `zsh -l -c 'PYTHONPATH=src python3 -m pytest -q'`. Expected: 191 passed, as in the venv. No code change is needed.
2. **P3-G cross-repo regression (owner decision; not fixed in this lane):** with this branch, kiokoto-design `test_dd_workflow.py::test_c4_and_change_request_drill_reuses_unaffected_steps_after_fd_accepts` fails. Choose one:
   - (a) Keep P3-G. The design pack then needs a follow-up that passes `agent_done` for the re-run FD handoffs. That repo is outside this lane's scope.
   - (b) Revert the 5-line guard at `src/aek/core/runs.py:699-703` and its test changes at `tests/test_cli_run.py:194,204-206`. Record P3-G as deferred again, as M2FIX2 originally decided.

   Merging this branch to AEK main without one of these would break the design pack against AEK main.

**NOT_RUN:** GitHub CI on this branch (nothing was pushed).

FIN-P3-INCOMPLETE 01f359a

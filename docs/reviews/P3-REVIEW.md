# P3 Cleanup — Independent Review (Claude Opus)

## Verdict: **PASS**

- **Reviewed:** `claude/aek-p3-review` @ `80f7da1`. P3 lane commits: `1baff42`, `88e5088`, `9015f12`, `80f7da1`. Base: `87b4ff7` (M1 fix tip).
- **CI gate:** GitHub Actions CI run https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/46360500099 — 6/6 matrix jobs green on the exact reviewed commit 80f7da1 (coordinator-verified 2026-11-30). Final verdict: PASS.
- **Environment:** `zsh -l -c 'eval "$(fnm env)" && ...'`, `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3`, Python `3.14.7`, `PYTHONPATH=src`, run from the worktree root.
- **Summary:** All 7 Remove/Simplify items and both M1-REVIEW P3 findings are closed. No deleted symbol has a surviving caller. There is no behavior change: the full suite gives `95 passed`, and a baseline-vs-HEAD behavioral probe produced byte-identical output. `ruff` and `mypy` are clean. No test was modified or deleted, no adapter file or managed block was touched, and there is no scope creep. I found two non-blocking **P3** issues. Neither is a P3-lane regression and neither meets a FAIL criterion.
- `P3-CLEANUP-REPORT.md` was treated as unverified. I re-ran every number below myself.

## A. Deleted-symbol sweep

Command (per symbol, word-boundary): `grep -rn -w --include='*.py' "<sym>" src tests | grep -v __pycache__`, plus `grep -rn -w "<sym>" --exclude-dir=.git --exclude-dir=__pycache__ --exclude='*.py' .` for non-Python files.

| Symbol | Pre-delete location (`87b4ff7`) | Expected | Actual `*.py` matches (`src/`+`tests/`) | Survivors |
| --- | --- | --- | --- | --- |
| `lookup_workflow_step` | `src/aek/core/workflows.py:50` (sole caller `packs/engineering/workflows.py:13,419`) | 0 | **0** | none |
| `get_workflow_step` | `src/aek/packs/engineering/workflows.py:416` (re-export `packs/engineering/__init__.py:30,74`) | 0 | **0** | none |
| `DEFAULT_WORKFLOWS` | `src/aek/packs/engineering/workflows.py:39` (re-export `__init__.py:25,61`) | 0 | **0** | none |
| `get_engineering_pack` | `src/aek/packs/__init__.py:8` (caller `:15`, `__all__` `:18`) | 0 | **0** | none |
| `POLICY_PATH_ORDER` | `src/aek/packs/engineering/profiles.py:18` (re-export `__init__.py:11,65`, `profiles.py:32`) | 0 | **0** | none |
| `EngineeringPack.name` | `packs/engineering/__init__.py:40` | 0 on `EngineeringPack` | **0** | none |
| `EngineeringPack.workflow_names` | `packs/engineering/__init__.py:41` | 0 | **0** | none |
| `EngineeringPack.builtin_profiles` | `packs/engineering/__init__.py:44` | 0 | **0** | none |
| `EngineeringPack.workflows` | `packs/engineering/__init__.py:45` | 0 on `EngineeringPack` | **0** | none |

- **`.workflows` matches are all `ProjectConfig`:** `packs/engineering/router.py:56,58` (`config.workflows`), `adapters/base.py:120` (`config.workflows`), `tests/test_v1_compat.py:493,505` (`cfg.workflows`, `omitted_cfg.workflows`). None is on an `EngineeringPack` instance. I also grepped `(pack|PACK)\w*\.(name|workflow_names|builtin_profiles|workflows|…)` and got 0 hits.
- **Runtime check:** `dataclasses.fields(get_default_pack())` gives `['default_workflows', 'default_skills']`. `hasattr` for the 4 removed attributes returns `[]`. The 4 removed module-level names are not present on `aek.packs` or `aek.packs.engineering`.
- **`__all__` / re-exports:** I checked `hasattr(module, n)` for every name in `__all__`. Dangling names: `aek.packs.engineering` → `[]`, `aek.packs` → `[]`, `aek.packs.engineering.profiles` → `[]`.
- **`EngineeringWorkflowSpec`:** the import was dropped from `packs/engineering/__init__.py`. It was never in `__all__`, and it has 0 importers outside `packs/engineering/workflows.py`, where it is still defined and used. OK.
- **Non-Python references:** these appear only in point-in-time historical records: `M1-REPORT.md`, `M1-FIX-REPORT.md`, `R1-FIX-REPORT.md`, `HARDENING-REPORT.md`, `docs/reviews/M1-REVIEW.md`, `docs/reviews/HARDENING-RECHECK.md`, and `P3-CLEANUP-REPORT.md`. These describe the code as it was at their own commit, so editing them would falsify history. They are **not** stale living docs. Living docs (`docs/architecture.md`, `docs/INSTALL.md`, `README.md`, ADRs) and `scripts/` have **0** references to any deleted symbol, `ContextHints.base_commit`, or `ignore_paths: list`.
- **`__pycache__`:** no test imports a removed name (0 matches above), and the suite passes. The cache has no influence.

## B. `ContextHints` / `base_commit` move

| Check | Evidence | Status |
| --- | --- | --- |
| `base_commit` gone from `ContextHints` | `src/aek/core/context.py:51-57`; `dataclasses.fields(ContextHints)` → `['target_files', 'max_pointer_files', 'ignore_paths']`; `ContextHints(target_files=[], base_commit="abc")` → `TypeError: ContextHints.__init__() got an unexpected keyword argument 'base_commit'` | PASS |
| `ignore_paths: Sequence[str] = ()`, no suppression | `context.py:57`; `grep -n "type: ignore" src/aek/core/context.py` → no match (rc `1`); mypy clean | PASS |
| Provider accepts `base_commit`, 0-arg still works | `packs/engineering/git_scope.py:212-213`; `inspect.signature` → `(self, base_commit: 'str \| None' = None) -> 'None'`; `GitFilesystemContextProvider().base_commit` → `None`; `tests/test_security_and_packaging.py:133` (0-arg) passes in suite | PASS |
| Provider passes it to `get_git_changed_files` | `git_scope.py:245` `get_git_changed_files(root, base_commit=self.base_commit)` | PASS |
| State round-trip | `packs/engineering/state.py:398-400` builds the provider with `existing["base_commit"] if existing else None`; the `ContextHints(...)` at `state.py:403-408` has no `base_commit=` | PASS |
| `ContextHints(` construction sites | `src/aek/packs/engineering/state.py:403` and `tests/test_security_and_packaging.py:134`. Neither passes `base_commit=` | PASS |
| `hints.<attr>` reads | `git_scope.py:219` (`ignore_paths`), `:222` (`max_pointer_files`), `:241` (`target_files`). No `hints.base_commit` anywhere | PASS |

Every remaining `base_commit` reference in `src/` is legitimate. None is a leftover `ContextHints(base_commit=...)` call:

- `packs/engineering/gates.py:165,270` — `get_git_changed_files(root, base_commit=state.get("base_commit"))` (gate fingerprinting). Legitimate.
- `packs/engineering/git_scope.py:112-133` — `get_git_changed_files` parameter and validation. Legitimate.
- `packs/engineering/git_scope.py:212-213,245` — new provider option. Legitimate (this is the move target).
- `packs/engineering/state.py:139,195` — fingerprint/escalation calls to `get_git_changed_files`. Legitimate.
- `packs/engineering/state.py:399` — provider construction. Legitimate.
- `packs/engineering/state.py:434` — persisted `state["base_commit"]` (v1 task-state schema key). Legitimate.
- `eval/spec.py:57,253-273` and `eval/harness.py:126-134,514,567` — eval fixture pinning. Unrelated and legitimate.

**Behavioral confirmation that callers still work.** I extracted the baseline with `git archive 87b4ff7 src | tar -x -C /tmp/aek-p3-base` (no git state change). Then I ran the same probe script (`/tmp/aek-p3-probe-scripts/parity.py`) with `PYTHONPATH` pointing at the baseline and at HEAD. The probe:

1. runs `aek init` with all 5 adapters and `--profile standard`;
2. runs `aek plan --task t1 --intent bugfix --files app.py`;
3. commits a non-target file `lib.py` mid-task (clean working tree);
4. re-plans `t1`.

Results:
- Both runs exit `0`, and `diff base.json head.json` → **IDENTICAL**.
- The re-plan `context_manifest` is `['AGENTS.md', 'app.py', 'lib.py']` at both commits. `lib.py` is reachable only through `base_commit..HEAD`, so the pass-through works end-to-end.
- Sensitivity check: with an in-memory mutant that forces the provider's `base_commit=None`, the same probe gives `['AGENTS.md', 'app.py']`, so the probe does detect a broken pass-through.

## C. Zero behavior change

| Check | Command | Output | Status |
| --- | --- | --- | --- |
| Full suite | `zsh -l -c 'eval "$(fnm env)" && PYTHONPATH=src python3 -m pytest -q -p no:cacheprovider -rA'` | `95 passed, 1 warning in 78.12s (0:01:18)`, exit `0`; 0 failed, 0 skipped, 0 xfail, 0 error. The warning is the environmental `pytest_asyncio` `DeprecationWarning: 'asyncio.get_event_loop_policy' is deprecated` (also present in M1 review runs) | PASS |
| `test_v1_compat.py` ran | same run, `-rA` | all 6 PASSED: `test_v1_fixture_opens_and_behaves_identically_for_status_and_verify`, `test_fast_plan_json_shape_exit_code_and_lightweight_execution`, `test_standard_verify_json_shape_and_exit_codes`, `test_adapter_sync_preserves_user_files_byte_exact_lf_and_crlf`, `test_base_pack_separation_and_pack_agnostic_primitives`, `test_v1_engineering_managed_blocks_byte_identical_across_all_adapters` | PASS |
| No test modified or deleted | `git diff --name-only 87b4ff7..HEAD -- tests` | *(empty)* | PASS |
| Lint | `zsh -l -c 'ruff check src'` | `All checks passed!` (exit `0`) | PASS |
| Types | `zsh -l -c 'mypy src/aek --ignore-missing-imports'` | `Success: no issues found in 40 source files` (exit `0`) | PASS |
| Adapter / managed block untouched | `git diff --name-only 87b4ff7..HEAD \| grep -iE 'adapter\|assets\|contracts\|AGENTS\|CLAUDE\|templates'` | no match (rc `1`). Changed files: `P3-CLEANUP-REPORT.md` plus 8 files under `src/aek/{core,packs}`. No changes to `src/aek/adapters/`, `src/aek/assets/`, `contracts/`, `docs/`, or `STATE.md` | PASS |
| Rendered adapter output byte-identical | parity probe (§B) | sha256 of `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `.agents/skills.json`, all `.agents/.claude/.github/.aek` `SKILL.md` files, `.aek/project.yaml`, and `.aek/.gitignore` are identical at `87b4ff7` and HEAD | PASS |
| Single tier-order constant | `grep -rnE '"(FAST\|STANDARD\|DEEP)"\s*:\s*[0-9]' src` | only `src/aek/packs/engineering/router.py:12-14` (`PATH_ORDER`) | PASS |
| `PATH_ORDER` identity | `python3 -I -c '... ENGINEERING_POLICY_SCHEMA.ordered_enums["min_path_for_code"] is PATH_ORDER'` | `identity: True {'FAST': 0, 'STANDARD': 1, 'DEEP': 2}`; `aek.packs.engineering.PATH_ORDER is router.PATH_ORDER` → `True` | PASS |
| `PATH_ORDER` sharing is safe | `grep -rnE 'PATH_ORDER\s*\[[^]]*\]\s*=\|PATH_ORDER\.(update\|pop\|clear\|setdefault)' src tests`; `core/policy.py:86-87` | 0 writes; the policy engine only reads `schema.ordered_enums[key]` | PASS |
| No circular import | `python3 -I -c 'import sys; sys.path.insert(0,"src"); import aek.packs.engineering.profiles'`, the same for `.router` and `.state` (each in a fresh interpreter) | `ok profiles` rc `0`; `ok router` rc `0`; `ok state` rc `0`. Graph: `profiles → router → workflows`; `router` does not import `profiles` | PASS |
| `DEFAULT_SKILLS` immutable and working | runtime probe; `packs/engineering/workflows.py:38`; consumers `packs/engineering/config.py:37,62`, `packs/engineering/__init__.py:36` | `tuple`, 5 skills; `pack.default_skills is DEFAULT_SKILLS` → `True`. Both config sinks normalize with `list(...)` (`core/config.py:268-269` load, `:414-415` build), so YAML dump and JSON-Schema `array` validation still receive lists. The probe's `.aek/project.yaml` hash is identical to baseline | PASS |

**Scope review, commit by commit:**
- `1baff42` — `core/context.py`, `git_scope.py`, `state.py`: P3 #1 only.
- `88e5088` — deletes `lookup_workflow_step`, `get_workflow_step`, `DEFAULT_WORKFLOWS`, `get_engineering_pack`, and the 4 `EngineeringPack` fields; freezes `DEFAULT_SKILLS`; drops the now-unused `Mapping`/`field`/`EngineeringWorkflowSpec` imports. P3 #2 plus Remove/Simplify only.
- `9015f12` — the `POLICY_PATH_ORDER` → `PATH_ORDER` consolidation only.
- `80f7da1` — the report only.

No P1 work, no boundary-test tightening, no test edits, and nothing outside the M1-REVIEW P3 and Remove/Simplify list. **No scope creep.**

## Findings (`0 P0`, `0 P1`, `0 P2`, `2 P3`; both non-blocking, neither a P3-lane regression)

**1. P3 (pre-existing coverage gap)** — `src/aek/packs/engineering/git_scope.py:212-213,245`, `src/aek/packs/engineering/state.py:398-400`
- **Evidence:** I ran the full suite with an in-memory mutant that makes `GitFilesystemContextProvider.__init__` discard `base_commit` (`/tmp/aek-p3-probe-scripts/mutant_run.py pytest -q`). Result: `95 passed, 1 warning in 77.90s`. No test guards the `base_commit..HEAD` union into `context_manifest` on re-plan. `tests/test_hardening_regressions.py` Item 1 covers only the `gates.py`/`state.py` `get_git_changed_files(state["base_commit"])` paths. The P3 lane changed exactly this pass-through without a guarding test.
- **Impact:** a future regression of the moved pass-through would ship green. Today's behavior is correct; my parity probe in §B proves it.
- **Fix (follow-up lane; P3 forbade test changes):** add a regression test: `plan --files app.py`, then commit a non-target file mid-task, then re-plan the same task, then assert the committed file is in `context_manifest`.

**2. P3 (report accuracy / residual dead surface, pre-existing)** — `P3-CLEANUP-REPORT.md:45`; `src/aek/packs/__init__.py:8-10`; `src/aek/packs/engineering/__init__.py:32-47`
- **Evidence:** the report labels `get_default_pack`, `EngineeringPack`, `ENGINEERING_PACK`, `default_workflows`, `default_skills`, and `resolve_policy` as "Active". However, `git grep -n -w -E 'get_default_pack|ENGINEERING_PACK|resolve_policy' HEAD -- src tests` shows only their own definitions and `__all__` entries. There are 0 callers at both HEAD and `87b4ff7`. The M1-fix `fbb1f1f` decoupled `core/config.py` from `aek.packs`, and the engineering wrappers in `packs/engineering/config.py:36-37,61-62` use `WORKFLOW_NAMES`/`DEFAULT_SKILLS` directly.
- **Impact:** an unsupported claim in the lane report, and a residual zero-caller descriptor surface. Deleting it was correctly left out of P3 scope, because it is not in M1-REVIEW's Remove/Simplify list.
- **Fix:** correct the report wording to "retained, zero callers, pending M2 pack registry". Delete or replace the descriptor when M2 defines the real pack manifest.

**Observations (not findings):**
- `STATE.md` was not updated by the P3 lane. This matches the M1-fix lane, which also left `STATE.md` to the coordinator at merge. The coordinator should record P3 closure in `STATE.md` when merging.
- The `pytest_asyncio` `DeprecationWarning` is environmental (Python 3.14 plus a plugin) and unrelated to this change.

## ContextHints / `base_commit` move — caller confirmation

All callers still work:
- The only `ContextHints(` sites (`state.py:403`, `tests/test_security_and_packaging.py:134`) pass no `base_commit=`. A stray caller would now raise `TypeError`, and I verified that it does.
- The only provider construction sites are `state.py:398` (with `base_commit` from stored state) and `tests/test_security_and_packaging.py:133` (0-arg, default `None`). Both work.
- `discover` forwards `self.base_commit` to `get_git_changed_files` (`git_scope.py:245`).
- End-to-end, a mid-task-committed non-target file appears in the re-plan `context_manifest` identically at `87b4ff7` and HEAD. The mutant confirms the probe would catch a break.
- The full suite passes 95/95 with no test modified.

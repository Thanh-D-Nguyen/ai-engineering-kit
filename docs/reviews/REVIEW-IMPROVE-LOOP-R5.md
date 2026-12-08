# Improve-loop independent re-review, round 5 (Fix 5)

**Verdict: PASS-WITH-NOTES**

Reviewed the detached HEAD `dd2354d` in `aek-improve-rereview5`. The fix commits are `7be8420` (containment), `13c434f` and `4c8efb9` (isolated Python dependencies), and `dd2354d` (report and STATE). The fix is based on `9a9300b`. The working tree was clean at the start. No source file was modified. All probes and mutants ran under `/private/tmp/aek-r5`. The reviewer is Claude (Opus 5.5). The implementer was Codex.

R4-M1, R4-m1 and R4-n1 are all **CLOSED**. Every alias spelling I could build was refused at every check site, including two macOS path prefixes that R4 did not try (`/.nofollow/`, `/.resolve/1/`) and `/.vol/<dev>/<ino>`. The R4 end-to-end CLI repro now refuses and leaves the checkout clean. Isolated setup and the shim now load the AEK snapshot and the parent's dependencies. Hostile modules placed in the fixture tree, the agent's working directory or the runner's `PYTHONPATH` are not loaded. There is one new low-severity, fail-closed regression (R5-n1: a stale registered worktree blocks every held-out operation), plus test-coverage and operator-trust notes. None of these is blocking.

## Per-finding status

| Finding | Status | Evidence (fixed code) | Probe result |
| --- | --- | --- | --- |
| R4-M1 · Containment bypass through filesystem aliases | **CLOSED** | `_resolve_operator_path` (`src/aek/improve/heldout.py:91–118`) calls `lstat` on every original component, so it sees links before `..` can collapse them. It refuses symlinks and junctions (`:104`), hardlinked regular files (`:106`), and `..` in the missing suffix (`:112`). It resolves the existing prefix strictly (`:114`) and refuses any result that differs from `abspath` (`:116`). Worktree roots are resolved strictly (`:128,132`). The check compares NFC plus casefold components (`:86–88,133,142`) **and** `(st_dev, st_ino)` of every existing ancestor against every root (`:134,145–148`). Every error collapses to `HELDOUT_WITHHELD` (`:150–151`). Call sites still route through `check`: CLI run file (`src/aek/cli.py:594`), fixture spec, manifest, prompts, hidden files, reference solution and Git paths (`src/aek/eval/spec.py:151–154,181,206,250,291,295,374–375`), temp dir, fixture repo and hidden sources (`src/aek/eval/harness.py:602–603,623`), output root and per-trial artifact dirs (`harness.py:633,439`), held-out suites, run file and sidecars (`src/aek/improve/loop.py:345–353`, `heldout.py:177–193`), store walk (`heldout.py:160–173,201`), and quarantine (`loop.py:320` via `ensure_outside_repo`). | `/private/tmp/aek-r5/probes/m1_probe.py`: all 21 hostile spellings were **REFUSED**: firmlink to the repo, its store, a missing suffix under an existing subdirectory, and a second worktree; `/.nofollow/…`; `/.resolve/1/…`; `/.vol/<dev>/<ino>` for the root and for a subdirectory; NFD; NFD under a subdirectory; uppercase; uppercase second worktree; a symlink into the repo; a symlink cancelled by `..`; a missing `..` chain; an existing `..`; a hardlink to a repo file; `chmod 000` lookup errors; `/tmp`; a relative path. Store loads through firmlink, `/.nofollow` and `/.vol` were REFUSED. **E2E CLI** (`m1_e2e.sh`): direct, `/System/Volumes/Data`, `/.nofollow`, `/.resolve/1` and uppercase `--output` spellings all gave `exit=1 :: Error: heldout: held-out evidence is not admissible (details withheld)`. `git status --porcelain --untracked-files=all` in the checkout was empty, and only `.git` and `README` were present. **Legitimate paths** were ACCEPTED: a missing external output, an existing external file, NFC and NFD non-ASCII missing directories, a firmlink-spelled external path, a sibling whose name starts with the repo name, and a `/.nofollow` external path. The CLI with a legitimate external or non-ASCII output gave `exit=0 :: Operator-only eval run recorded.` |
| R4-m1 · `-I` dropped dependencies from the parent's paths | **CLOSED** | `_create_aek_shim_dir` captures the parent's `sys.path` as absolute entries (`harness.py:161`). It writes `eval-entry.py`, which puts the snapshot source first and does `import aek`, then splices in the parent's paths after it (`harness.py:166–171`). Setup (`harness.py:447`) and the POSIX and Windows shims (`harness.py:178,183–187`) run that file under `-I -B`. `-I` ignores the trial's `PYTHONPATH` and working directory. | `/private/tmp/aek-r5/probes/m1dep.sh` used a dependency-free venv with `yaml` missing, and supplied the dependencies only through the parent's `PYTHONPATH`. The fixture commit contained hostile `yaml.py`, `aek/__init__.py` and `sitecustomize.py` at the repo root. The agent wrote a hostile `yaml.py` into its working directory and called `aek --version` with `PYTHONPATH=<cwd>:<hostile dir>`, where the hostile dir also contained an `aek/` package. Result: `eval exit=0` and shim `rc=0 aek 0.1.0`. The trace showed that both setup and the shim imported `yaml` from the parent-path copy and `aek` from `…/aek-eval-inputs-*/src/aek/__init__.py` (the snapshot, not the checkout). Neither hostile `RuntimeError` fired. |
| R4-n1 · Stale comment and undocumented `aek_version` matching | **CLOSED** | The comment now says "including the AEK version" (`src/aek/improve/evidence.py:24`), and `aek_version` is in `HELD_CONSTANT` (`:27`). The runbook says compared runs and noise provenance must share `aek_version` (`docs/self-improvement-loop.md:116`). The code matches: `setup_reasons` (`evidence.py:198–208`) is used by `check_controls` (`src/aek/improve/gates.py:102`) and by evidence sets (`evidence.py:231`). Noise provenance compares `held_constant` (`evidence.py:272`, `loop.py:209`), and so does the setup digest (`loop.py:373`). | Read-only check: the text matches the behavior. R4-n2 (symlink refusals) is also now documented: "reject paths with symlinked components" (`docs/self-improvement-loop.md:132–133`). |

## New findings

### R5-n1 · Low (fail-closed regression vs `9a9300b`, non-blocking) · A stale registered worktree blocks every held-out operation

`operator_paths` now resolves every enumerated worktree with `resolve(strict=True)` (`heldout.py:128`). A worktree whose directory was deleted without `git worktree prune` is still listed by `git worktree list --porcelain` (as `prunable`). Its strict resolve raises, so **every** held-out operation is refused with only the generic message: `aek eval --heldout-repo`, store loads, `evaluate` (the held-out suite becomes `not_run`) and `outcome`. This is common in workspaces where worktree directories are removed by hand.

```text
--- stale (prunable) worktree registered      (prunable count: 1)
exit=1 :: Error: heldout: held-out evidence is not admissible (details withheld)
after prune:
exit=0 :: Operator-only eval run recorded.

operator_paths(repo)(<external>/x) with a prunable worktree:
  9a9300b src: /private/tmp/aek-r5/e2e/ops/x          (accepted)
  dd2354d src: REFUSE heldout: ... (details withheld)
```

This is safe: nothing is exposed, and `git worktree prune` is a workaround. But the operator gets no hint about the cause. Fix direction: keep a lexical NFC plus casefold boundary for roots that do not exist, and skip their identity check. Alternatively, add one runbook line telling operators to run `git worktree prune` first.

### R5-n2 · Note (test coverage) · Several load-bearing guards are not pinned by any test on macOS

I applied each mutant to a `/tmp` copy of `dd2354d` and ran `tests/test_improve_loop.py`, `tests/test_eval_harness.py` and `tests/test_heldout_paths.py` (166 tests) in a login shell:

| Mutant (partial revert) | New 8 tests | 166 focused tests | Security effect, confirmed by probe |
| --- | --- | --- | --- |
| `no_identity` (drop the inode ancestor check) | **3 FAIL** (both firmlink tests, identity test) | pinned | – |
| `no_symlink_lstat` | **1 FAIL** (symlink-cancel test) | pinned | – |
| `filter_shared_dep` (drop dirs that contain `aek/`, the intermediate `13c434f` behavior) | **1 FAIL** | pinned | – |
| `no_deps_at_all` (the R4 regression) | **1 FAIL** | pinned | – |
| `no_nfc`, `no_casefold`, `no_nfc_no_casefold`, `no_lexical_compare` | 8 passed | 166 passed | None on APFS, because identity makes these checks redundant for existing ancestors. The missing-path case test should catch them on case-sensitive Linux (by reading, NOT_VERIFIED). |
| `no_hardlink_nlink` | 8 passed | 166 passed | **Bypass:** a hardlink in an external dir to a repo file is ACCEPTED. |
| `no_dotdot_missing` alone, or `no_abspath_eq` alone | 8 passed | 166 passed | None. Each guard covers the other. |
| `dotdot_and_abspath` (both removed) | 8 passed | 166 passed | **Bypass:** `ext/missing/../../répo/x` is ACCEPTED as-is, and `mkdir -p` would place it inside the checkout. |
| `shim_no_I` | 8 passed | 166 passed | **Injection:** a `sitecustomize.py` on the runner's `PYTHONPATH` executed (`injected=YES`, base `no`). Real dependencies are still protected, because the parent's paths are spliced in ahead of `PYTHONPATH`. |
| `setup_no_I` | 8 passed | 166 passed | Not probed separately. Same class as `shim_no_I`. |
| `deps_before_snapshot` (parent paths ahead of the snapshot) | 8 passed | 166 passed | The test cannot tell the two apart, because its parent `aek` is byte-identical to the snapshot. |

None of the 8 new tests is vacuous. All 8 fail on a clean `9a9300b` export (`8 failed, 25 deselected`, confirmed by me), and each targets the claimed mechanism. The coverage is narrower than the mechanism, however. Suggested follow-up: one hardlink test, one `..`-suffix test, and a shim test with a non-dependency `sitecustomize` on the runner's `PYTHONPATH`.

### R5-n3 · Note (operator trust) · The entry script and the shim are mutable and not digest-checked

`eval-entry.py` sits in the snapshot `bin/` directory (`harness.py:166`). Since this fix, it is executed for **every arm setup** (`harness.py:447`) as well as by the shim. The post-run check covers only `package_digest(package_dir)` (`harness.py:679`), not `bin/`. A same-user trial agent can learn the path from `PATH` and rewrite the entry script, which alters setup for later trials while the package digest still matches. The `aek` shim already had this exposure before the fix, so this extends a known class (R4 B1 note, runbook "same-user processes") rather than creating a new one. Possible hardening: digest `bin/` alongside the package, or keep the setup entry inline.

### R5-n4 · Note (residual, NOT_VERIFIED) · Platform aliases outside the probe set

- Identity is compared against worktree **roots** only. A Linux bind mount of a checkout *subdirectory* at an external path (no root ancestor) would not be caught. This needs privileges, so it falls under operator trust. On macOS, `/.vol/<dev>/<ino-of-subdir>` *is* refused, but only incidentally: `/.vol/<dev>` cannot be `lstat`ed, so the strict resolve fails.
- Dependencies that the parent loads through `.pth` import hooks (editable installs with a meta-path finder) are not reproduced, because only path entries are copied. Not probed.
- Windows 8.3 short names would be refused by the `resolved != abspath` check (fail-closed), by reading only.

## Scope

`git diff --name-only 9a9300b..dd2354d` lists these files: `IMPROVE-LOOP-FIX5-REPORT.md`, `STATE.md`, `docs/self-improvement-loop.md`, `src/aek/eval/harness.py`, `src/aek/improve/evidence.py` (comment only), `src/aek/improve/heldout.py`, `tests/test_eval_harness.py`, and the new `tests/test_heldout_paths.py`. There are no unrelated changes. No existing test or assertion was modified or weakened. The test diff only adds tests.

Behavior removed or changed against `9a9300b`:

- **Windows shim.** The quote/CR/LF guard on `src_root` was dropped. The source path is now embedded in the entry file with `!a` (ASCII repr), so the guard is no longer needed. The shim passes `"%~dp0eval-entry.py"`.
- **`source_root` parameter.** It was removed from `_execute_single_trial`. This is an internal change.
- **Strict root resolution.** This causes R5-n1.

`git diff --check 9a9300b..dd2354d` exits 0. **Confidentiality:** the added lines in STATE, the report, the docs, the tests and the source contain no client name or codename. STATE lines that the diff does not touch were not assessed.

**Skip guards (read, not run on other OSes):**

- `firmlink_repo` skips unless `sys.platform == "darwin"` and the alias `samefile`s the repo.
- The NFD test is `skipif(sys.platform != "darwin")` and also skips if the alias does not exist.
- The symlink test skips on `OSError` or `NotImplementedError` from `symlink_to`.
- The case and unicode, identity, and lookup-error tests are platform-neutral. They use a missing alias, which falls back to the lexical path, or monkeypatched `Path.stat` and `Path.lstat`.
- On Windows, `alias\..` is normalized by Win32, but the loop still `lstat`s `alias` itself, so the symlink test still refuses.
- The dependency test uses `Scripts/python.exe` and `shell=True` for `aek.cmd` on Windows.

None of these should fail on Linux or Windows. That conclusion comes from reading the code, not from running it.

## Gate (run by me, login shell `zsh -l`, this worktree, Python 3.14.7, git 2.54.0 Apple Git-157)

| Command | Result |
| --- | --- |
| `PYTHONPATH=src python3 -m pytest -q` | `360 passed, 1 warning in 266.88s (0:04:26)`, EXIT=0. The warning is the pytest-asyncio `'asyncio.get_event_loop_policy' is deprecated` warning. |
| `ruff check src tests` | `All checks passed!`, EXIT=0 |
| `mypy src/aek` | `Success: no issues found in 60 source files`, EXIT=0 |
| `git diff --check 9a9300b..dd2354d` | exit 0, no output |
| 8 new tests on a clean `9a9300b` export, with the new test files copied in | `8 failed, 25 deselected, 1 warning in 3.26s` (matches the coordinator) |
| Mutation runs | See R5-n2. With a stripped `env -i` PATH, `test_ablation_toggles_disable_single_subsystem_each` fails on the **unmutated** tree too, which is an environment artifact. All mutation results above were re-run in a login shell. |

## NOT_VERIFIED

- Linux and Windows execution of the new tests and skip guards (read only). The exact-commit GitHub Actions matrix.
- Python 3.11. Only 3.14.7 was run.
- Linux bind mounts, Windows junctions, `subst` and 8.3 names, and HFS+ aliases. Only APFS on Darwin 27.2 was probed.
- That `no_nfc`, `no_casefold` and `no_lexical_compare` are caught on a case-sensitive Linux filesystem (by reasoning only).
- Dependencies loaded through `.pth` import hooks or editable-install meta-path finders.
- Time-of-check/time-of-use races between `check()` and the later `mkdir` or read (operator-trust model).
- Live proposer, live paired agent runs, real held-out curation, a model-backed critic, and the design-pack SSH-tag verifier.

AEK-IMPROVE-REREVIEW5-DONE PASS-WITH-NOTES

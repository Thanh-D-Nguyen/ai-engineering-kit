# Fixture Fix Report — Phase-5 `ts-taskboard` Test Failure

- **Branch:** `agy/aek-fixture-fix` (base `main` @ `78f8d24`)
- **Fix commit:** `65ff8db` (`fix(fixtures): resolve node binary in ts-taskboard instead of relying on PATH npm`)
- **Target test:** `tests/test_phase05_fixtures.py::test_fixture_materialization_is_deterministic_and_base_commit_passes_regression_only[materialize_ts_taskboard_fixture-ts-taskboard-dependency-graph-and-scheduling]`

---

## 1. Root Cause & Evidence

### Reproduction

Running pytest in a clean non-interactive login shell (`env -i HOME="$HOME" USER="$USER" LOGNAME="$LOGNAME" /bin/zsh -lc ...`) with framework Python `3.14.7` and `PYTHONPATH=src` reproduced the exact pre-existing failure on `78f8d24`:

- **Targeted run (`-x --tb=long`):** failed at `tests/test_phase05_fixtures.py:58`:
  ```text
  AssertionError: Expected regression PASS on ts-taskboard, got NOT_RUN: GraderCommandOutput(command='npm test', status='NOT_RUN', exit_code=127, stdout='', stderr='/bin/sh: npm: command not found\n')
  assert 'NOT_RUN' == 'PASS'
  ```
- **Full suite before fix (clean login shell):** `1 failed, 181 passed, 1 warning in 95.20s` — only the `ts-taskboard` parametrization failed.
- **Determinism check:** `spec1.base_commit == spec2.base_commit == "0bb89bff7c460ea82087e4604152f2e409c4d8b3"` held identically across materializations and matched the Phase 5 recorded `docs/evals/phase05-ts-taskboard/eval-run.json`. The failure was **not** a commit-hash determinism bug; it occurred during `grade_workspace(wt, spec1.tasks[0], "REAL")` at line 57.

### Root Cause Chain

1. **Unresolved bare `npm` / `node` commands in the fixture manifest:** Unlike `py_ledger`, `brownfield_billing`, and `py_textstats` (which all emit `{python} -m pytest ...`, expanded via `quote_command_arg(sys.executable)` so they do not depend on `PATH`), `tests/fixtures/ts_taskboard/build.py` hardcoded:
   - `"regression_command": "npm test"` (where `package.json` simply defines `"test": "node --test \"tests/*.test.ts\""`)
   - `"acceptance_command": "node --test tests/acceptance.hidden.test.ts"`
2. **Non-interactive login shell vs interactive shell `PATH`:** On this host (and typical macOS/Linux setups using `fnm`, `nvm`, `volta`, `mise`, `asdf`, or `nodenv`), `fnm` is initialized in `~/.zshrc` (`eval "$(fnm env)"`), which is sourced only by interactive shells. A non-interactive login shell (`zsh -l`) sources `~/.zprofile` (putting framework Python 3.14 on `PATH`) but not `~/.zshrc`, so neither `node` nor `npm` is on `PATH` (verified: `which node` and `which npm` both fail in `env -i HOME="$HOME" ... /bin/zsh -lc`).
3. **`npm` cannot run from an absolute path without `node` on `PATH`:** Verified that `~/Library/Application Support/fnm/aliases/default/bin/npm` begins with `#!/usr/bin/env node` and fails with `env: node: No such file or directory` under a minimal `PATH=/usr/bin:/bin`, whereas calling the resolved `node` executable directly (`node --test "tests/*.test.ts"` and `node --test tests/acceptance.hidden.test.ts`) runs cleanly (`rc=0` for regression in ~80ms, `rc=1` for hidden acceptance at `base_commit`) because `hidden_tests/acceptance.test.ts` already invokes `src/cli.ts` via `process.execPath`.
4. **`HOME` isolation in pytest:** `tests/conftest.py::isolate_env_and_git` (`autouse=True`) replaces `os.environ["HOME"]` and `os.environ["USERPROFILE"]` with `tmp_path / "_isolated_home"` during every test. Consequently, locating a user-level Node installation during test execution must also consult the OS user home (`pwd.getpwuid(os.getuid()).pw_dir` on POSIX) rather than relying solely on `$HOME`.

---

## 2. The Fix & Design Decisions

Modified only `tests/fixtures/ts_taskboard/build.py` (`+186/-2`, zero changes to `src/aek/`, `tests/test_phase05_fixtures.py`, or fixture source files):

- Added deterministic Node.js discovery (`_resolve_node_executable`, `_iter_node_candidates`, `_probe_node_version`, `_supports_native_ts`, `_real_user_homes`, `_iter_sorted_version_dirs`):
  - Checks `shutil.which("node")` first, then common Node version managers (`fnm` multishell / default alias / `node-versions`, `nvm`, `volta`, `mise`, `asdf`, `nodenv`) across both `$HOME` and the real OS user home (`pwd.getpwuid` on POSIX; `USERPROFILE`/`HOMEDRIVE+HOMEPATH` on Windows), plus standard system prefixes (`/opt/homebrew/bin`, `/usr/local/bin`, `/usr/bin`, `%ProgramFiles%\nodejs`).
  - Probes each candidate with `node --version` (skipping broken shims) and prefers versions that support unflagged native TypeScript type-stripping (`22.18.0 <= v < 23.0.0` or `v >= 23.6.0`), falling back to the first valid `node` executable and finally literal `"node"` (so `DRY_RUN` materialization never crashes on hosts without Node).
  - Quotes the resolved path with `aek.core.io.quote_command_arg` so paths with spaces (e.g., macOS `~/Library/Application Support/fnm/...`) execute safely under `shell=True` across POSIX and Windows.
- Emitted `regression_command` as `f'{node_cmd} --test "tests/*.test.ts"'` (the exact command in `package.json`'s `"test"` script) and `acceptance_command` as `f"{node_cmd} --test tests/acceptance.hidden.test.ts"`.

### Decision Rationale (`LÝ DO`)

1. **Fixed in `tests/fixtures/ts_taskboard/build.py` instead of `tests/test_phase05_fixtures.py`:** Skipping or weakening the test would turn a real regression check into a skip (`181 passed, 1 skipped`) instead of fixing the fixture generator. Keeping `tests/test_phase05_fixtures.py` untouched preserves full assertion strength.
2. **Fixed in `tests/fixtures/ts_taskboard/build.py` instead of `src/aek/eval/spec.py`:** Keeps the diff strictly inside fixture materialization scope with zero behavioral change to core `aek` subsystems.
3. **Invoking resolved `node --test "tests/*.test.ts"` instead of `npm test`:** Avoids `npm`'s `#!/usr/bin/env node` dependency on `PATH` and avoids POSIX-only `PATH=... npm test` shell prefixes that would break Windows `cmd.exe` CI runners, while executing the exact same test script defined in `package.json`.
4. **Did not touch `tests/fixtures/ts_taskboard/source/`:** Preserves the pinned fixture commit SHA `0bb89bff7c460ea82087e4604152f2e409c4d8b3`.
5. **Preserved symlink path rather than storing `.resolve()` target:** Multi-call shims like Volta (`~/.volta/bin/node -> volta-shim`) inspect `argv[0]` to choose the tool; deduplication uses `.resolve()` as a set key while keeping the candidate path itself.

---

## 3. Verification Results

### 3-Consecutive-Run Proof (Clean Login Shell, `node`/`npm` Absent from `PATH`)

Command:
```bash
env -i HOME="$HOME" USER="$USER" LOGNAME="$LOGNAME" /bin/zsh -lc '
set -e
cd /Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-fixture-fix
which node 2>&1 || echo "node: not on PATH"
which npm 2>&1 || echo "npm: not on PATH"
for i in 1 2 3; do
  PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -x --tb=long \
    "tests/test_phase05_fixtures.py::test_fixture_materialization_is_deterministic_and_base_commit_passes_regression_only[materialize_ts_taskboard_fixture-ts-taskboard-dependency-graph-and-scheduling]"
done
'
```

Observed output:
- `which node` -> `node not found`; `which npm` -> `npm not found`
- Run 1/3: `1 passed, 1 warning in 1.03s`
- Run 2/3: `1 passed, 1 warning in 0.85s`
- Run 3/3: `1 passed, 1 warning in 0.96s`

Also verified in interactive shell (with `fnm` `node` on `PATH`):
- `PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -q tests/test_phase05_fixtures.py` -> `6 passed, 1 warning in 7.19s`

### Full Gate Numbers

| Check | Environment / Command | Result |
|---|---|---|
| Full pytest suite | Clean login shell (`node`/`npm` absent from `PATH`), `PYTHONPATH=src python3.14 -m pytest -q` | **182 passed, 0 failed**, 1 warning in 99.74s |
| `mypy src` | Framework Python 3.14 `mypy src` | **Success: no issues found in 43 source files** |
| `mypy` on modified file | `PYTHONPATH=src mypy tests/fixtures/ts_taskboard/build.py` | **Success: no issues found in 1 source file** |
| `ruff check src` (CI target) | `ruff check src` | **All checks passed!** (0 errors) |
| `ruff check` on modified file | `ruff check tests/fixtures/ts_taskboard/build.py` | **All checks passed!** (0 errors) |
| `ruff check src tests` | `ruff check src tests` | **21 pre-existing errors** (all in untouched `tests/` files — `11 I001`, `5 F401`, `4 FLY002`, `1 PLW1510`; 0 errors in `src/` and 0 errors in `tests/fixtures/ts_taskboard/build.py`; pre-existing on base `78f8d24` and out of scope to modify) |

---

## 4. NOT_VERIFIED

- **Non-macOS platforms (Linux, Windows `cmd.exe`):** Windows (`node.exe`, `USERPROFILE`/`HOMEDRIVE+HOMEPATH`, `APPDATA`/`LOCALAPPDATA`, `ProgramFiles`) and Linux (`XDG_DATA_HOME`, `~/.local/share/fnm`, `~/.nvm`) discovery branches were code-reviewed only and not executed on those OSes.
- **Other Node version managers (`nvm`, `volta`, `mise`, `asdf`, `nodenv`) and older-Node fallback:** Only `fnm` (both PATH-present interactive shell and PATH-absent login shell) was exercised live on this host.
- **Host with no Node.js installed at all:** The fallback-to-`"node"` path for `DRY_RUN` was inspected by code review, not tested on a Node-less host.
- **Live LLM `aek eval` execution on `ts-taskboard`:** Not run (only deterministic fixture materialization, `grade_workspace(..., "REAL")`, and `DRY_RUN` eval tests were executed).

---

FIXTURE-FIX-DONE 65ff8db

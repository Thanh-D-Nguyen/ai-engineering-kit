# Post-Hardening Independent Review (Claude)

- **Overall Verdict:** **FAIL** (`2 P0`, `2 P1`, `3 P2`, `6 P3`) — report only, no code changed.
- **Commit Reviewed:** `main` @ `178dd11` (clean working tree, in sync with `origin/main`).
- **Date:** 2026-11-25
- **Protocol:** `docs/REVIEW-CLAUDE-LEAN.md` output format. Every P0–P2 finding below was reproduced with fresh scratch repos, not inferred from reading code alone.
- **Environment:** macOS (Darwin, arm64), zsh; clean venv with Python 3.14.7 (`pip install -e ".[dev]"`); Homebrew Python 3.11.15 for the minimum-version check; `gh` for CI status.

## Verification Baseline

| Check | Result |
|---|---|
| `pytest -q` (clean 3.14 venv) | **PASS** — `83 passed in 75.58s` |
| `aek --version` on Python 3.11.15 (`pip install .`) | **FAIL** — `SyntaxError` at import (P0-1) |
| GitHub Actions `ci` run `45527494076` on `main` @ `178dd11` | **FAIL** — 4/6 jobs: `ubuntu/macos/windows × 3.11` (SyntaxError), `windows × 3.13` (2 failed, 80 passed, 1 skipped) |
| `ruff check src` (ruff `target-version` 3.11) | **FAIL** — 28 findings incl. 2 `invalid-syntax` (P0-1) |
| `mypy src/aek --ignore-missing-imports` | **FAIL** — 22 errors in 4 files |

`STATE.md` records "Project COMPLETE" and "83/83 pytest", and the R1/R2/Hardening re-checks all report PASS, but every one of those verifications ran on a single macOS host with Python 3.14. CI for the same commit is red.

---

## Findings

### P0 (Release Blockers)

- **P0-1 — `src/aek/core/io.py:167`** — `quoted = f'"{quoted}{"\\" * trailing}"'` puts a backslash inside an f-string expression, which is only legal from Python 3.12 (PEP 701). Repro: `python3.11 -m venv v && v/bin/pip install . && v/bin/aek --version` → `SyntaxError: f-string expression part cannot include a backslash`. CI fails the same way on all three 3.11 jobs. — `aek` cannot be imported on the declared minimum version (`requires-python = ">=3.11"`, 3.11 classifier, CI matrix, README "Python 3.11+"). — Hoist the backslash out of the expression (`backslashes = "\\" * trailing; quoted = f'"{quoted}{backslashes}"'`), add `[tool.ruff] target-version = "py311"`, and run ruff in CI.

- **P0-2 — `src/aek/core/config.py:170` (and the ruff/go/cargo entries), `src/aek/quality/gates.py:123-131`** — `aek init` auto-generates `watch_paths: ["**/*.py", "pyproject.toml"]` for pytest. When `watch_paths` is set, `compute_check_fingerprint` hashes only the matched files and drops `aek:git_diff`/`aek:git_head`, so a changed file outside the globs never invalidates a cached PASS. Repro (rapid profile, auto-detected config): a test reads `tests/expected.txt`; `aek verify` → PASS; `echo 99 > tests/expected.txt`; `python -m pytest` → `1 failed`; `aek verify` → **`pytest: PASS (cached)`, `overall_status: PASS`, exit 0**; `aek status` → `evidence: PASS (stale=False)`. Only `--no-cache` reports FAIL. — This breaks the core fail-closed promise using the default config. ADR 0002 calls `watch_paths` misconfiguration a known risk and relies on the safe fallback being the default, but `aek init` itself writes the unsafe configuration into every adopting repo. Test data, fixtures, `requirements*.txt`, `.json`/`.yaml` config, and `conftest`-loaded resources are all affected. — Stop emitting `watch_paths` from `detect_project_checks` so auto-detected checks use the git-diff fallback. Keep `watch_paths` as an explicit opt-in and document the trade-off, then add the repro above as a regression test.

### P1

- **P1-1 — `src/aek/adapters/base.py:213,236` + `src/aek/core/io.py:135`** — Managed-file merge and removal read user files with `Path.read_text()` (universal newlines, so `\r\n` becomes `\n`) and write them back with `newline="\n"`. Repro on macOS: `printf '# Team rules\r\nUse tabs.\r\n' > AGENTS.md; aek init --profile rapid; aek sync --remove` → the file comes back with LF line endings (`cmp` differs). On Windows this is the CI failure in `test_install_upgrade_idempotency_and_byte_exact_removal`. — This breaks the "preserved verbatim" guarantee in `docs/INSTALL.md` §3 and the byte-exact removal guarantee. Every CRLF user rules file (`AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`) is rewritten, which produces whole-file diffs. — Read and write managed rules files with `newline=""` (or as bytes), detect the dominant line ending, and render the AEK block with that line ending. Add a CRLF round-trip test that runs on every OS.

- **P1-2 — `docs/ORCHESTRATION.md`, `STATE.md`** — The R1, R2 and Hardening gates all closed as PASS while `main` CI was red. Re-checks ran `pytest` only on the coordinator's macOS/3.14 host. R2 already noted (P2) that `ci.yml` had never run on Windows, and that is still effectively unverified. — Platform and minimum-version regressions reach `main` and are reported as complete, which contradicts `AGENTS.md` rules 3 (evidence first) and 5 (cross-platform). — Add a mandatory gate criterion: "GitHub Actions `ci` green on the full OS × Python matrix for the reviewed commit (run URL recorded)". Correct the `STATE.md` status line until CI is green.

### P2

- **P2-1 — `src/aek/quality/runner.py:93`** — `subprocess.run(..., shell=True, timeout=...)` kills only the shell on timeout. Repro: check `echo start && python3 -c "import time;time.sleep(6);open('marker','w').write('x')"` with `timeout_seconds: 2` → `FAIL (Timed out after 2s)` returns at 2.0s, but `marker` appears 6s later. — Orphaned test, build or dev-server processes keep running after AEK has recorded the result. They can mutate the repo after the evidence fingerprint was taken, hold ports or locks for the next run, and pile up across agent retries. — On POSIX, use `start_new_session=True` and `os.killpg(proc.pid, SIGKILL)` on timeout. On Windows, use `CREATE_NEW_PROCESS_GROUP` with `taskkill /T /F /PID`. Add a test that asserts the marker never appears.

- **P2-2 — `src/aek/quality/runner.py:107`** — The "command not found" mapping assumes exit codes 126/127 (plus 9009 on Windows), but `cmd.exe /c <missing>` exits `1`. CI `windows × 3.13` shows `test_p2_pytest_detection_uses_portable_commands_and_127_is_not_run`: `assert 'FAIL' == 'NOT_RUN'`. — On Windows a missing tool is reported as a test FAIL (exit 1) instead of NOT_RUN (exit 2). The result still fails closed, but the diagnosis is wrong. — On Windows, also classify `rc == 1` with stderr matching `is not recognized as an internal or external command` as NOT_RUN, or resolve the executable with `shutil.which` before running.

- **P2-3 — `.github/workflows/ci.yml`, `pyproject.toml`** — CI runs only pytest. There is no ruff or mypy configuration and no static-analysis step, even though the kit's own profiles require `lint` checks. Ruff with a 3.11 target flags P0-1 directly. mypy reports 22 errors, for example `gates.py:585/669`, where the loop variable `upd` is reused for both `SemanticUpdate` and `HumanDecisionUpdate`, and dict value type mismatches in `eval/harness.py:487-489`. — The toolkit does not apply its own quality gates to itself, and P0-1 shipped as a result. — Add `[tool.ruff]` (`target-version = "py311"`) and a `ruff check` step. Add mypy (or pyright) on `src/` and fix or annotate the 22 errors. Rename the second loop variable in `run_verify`.

### P3

- **P3-1 — `src/aek/cli.py` `_cmd_doctor`** — Uncommitted files created by `aek init` (`AGENTS.md`, `.agents/skills.json`) still push the first FAST task to STANDARD. Repro: `init → plan` gives `FAST`; `verify` then gives `route: STANDARD`, `PARTIAL`, exit 2. This was raised in R2 P3 and only documented. — The very first task after adoption hits an unexpected semantic gate. — Have `aek doctor` warn when AEK-managed setup files are uncommitted, or exclude AEK-managed adapter files from scope-count escalation.
- **P3-2 — `src/aek/cli.py:199`** — `standard` lists `lint` in `required_check_kinds`, but with `require_all_policy_kinds_configured: false`, `doctor` reports `[OK] checks` when no lint check exists. — Users believe lint is enforced when it is not. — Emit a `warn` diagnostic for unconfigured required kinds even when they are non-blocking.
- **P3-3 — `src/aek/quality/gates.py:621`** — A semantic gate can be self-attested: `aek verify --record-semantic architecture-and-requirements=PASS --notes reviewed` is enough, and `reviewer` defaults to `"agent"`. — This is acceptable by design (`docs/product.md` excludes an LLM judge), but unlike `aek approve` it is not disclosed. — Add the same honest-limitation note to `verify --help`, `docs/architecture.md`, and the README.
- **P3-4 — `README.md` Quickstart** — The quickstart ends at `aek verify`, which exits 2 on any STANDARD/DEEP route under `standard` until `--record-semantic` is used. The README never mentions it (only the bundled skills do). — The first-run experience looks broken. — Add one line showing `--record-semantic architecture-and-requirements=PASS --evidence-ref <file:line>`.
- **P3-5 — `src/aek/cli.py:108`** — `action = "Overwrote" if args.force and cfg_path.is_file()` is evaluated after the write, so `aek init --force` on a fresh repo prints "Overwrote". — Misleading output. — Capture `existed = cfg_path.is_file()` before writing.
- **P3-6 — Repository root** — There are nine historical report files at the root (`PHASE-01…06-REPORT.md`, `R1-/R2-FIX-REPORT.md`, `HARDENING-REPORT.md`). — Noise for adopters of an open toolkit. — Move them to `docs/reports/` and update links.

---

## Verdict

AEK's engineering core is well built: path containment, secret redaction, atomic writes, schema-validated state and evidence, escalation-only routing, and honest adapter status labels all held up under probing. As of `178dd11`, however, it is not releasable. It does not start on its declared minimum Python version, and its default auto-detected configuration can return a cached PASS while tests fail. That contradicts the central "NOT_RUN/FAIL never passes" contract and has not been caught because no gate checks CI. On the north-star question, the preserved evidence (39 REAL trials, one model) shows no correctness advantage over native agents on well-specified fixtures, at a higher token and wall-clock cost. Whether AEK beats native behavior is therefore still unproven. The next evaluation round should target the situations the harness is designed for: underspecified requirements, regression traps, sensitive-path edits, and multi-file refactors, with ablations. The `codex` and `copilot` adapters remain UNVERIFIED.

## Remove / Simplify

- Auto-generated `watch_paths` in `detect_project_checks` (remove; it is the root cause of P0-2).
- Duplicate schema trees (`contracts/*.schema.json` vs `src/aek/assets/schemas/`). They are currently identical and drift-tested, but one could be generated from the other.
- Root-level historical reports (move, see P3-6).

## Local Environment Note (not a repo defect)

The system `python3` (3.14) has a stale editable `aek` install pointing to `~/orca/workspaces/ai-engineering-kit/aek-phase02`, so `python3 -m pytest` in this checkout fails with 12 collection errors (`ImportError: bundled_skill_text`). Reinstall with `python3 -m pip install -e ".[dev]"` from this checkout, or use a project venv.

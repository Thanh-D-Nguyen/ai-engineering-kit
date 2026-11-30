# Phase 6 Report — AI Engineering Kit (AEK)

- **Branch:** `antigravity/aek-phase06` (based on `main` @ `04db6f5`)
- **Date:** 2026-11-25
- **Scope:** Release preparation — install/upgrade/removal documentation (`docs/INSTALL.md` + `README.md`), packaging (`pyproject.toml`, `LICENSE`, `.gitignore`), third-party notices (`docs/THIRD-PARTY-NOTICES.md`), security hardening + regression tests (`S1`–`S5`), docs consistency sweep, and hands-on clean-checkout verification.

---

## 1. Summary of Changes by File

### Security Hardening (`5e64664`)
- [src/aek/core/state.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/core/state.py): Added `validate_task_id()` (`^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$`, no `..` or separators) enforced inside `task_dir()` and `create_or_update_task_state()`; normalized `target_files` via `resolve_repo_rel()`; added `sha256_repo_file()` rejecting escapes outside `repo_root`.
- [src/aek/core/glob.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/core/glob.py): Added `resolve_repo_rel()` checking NUL bytes and `candidate.relative_to(root)`.
- [src/aek/core/router.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/core/router.py): Normalized `inputs.target_files` via `resolve_repo_rel()` so traversal/external paths fail fast and `a/../sensitive` paths cannot bypass `sensitive_paths`.
- [src/aek/core/context.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/core/context.py): Verified `(root / norm).resolve().is_relative_to(root)` in `GitFilesystemContextProvider._try_add()` before reading/stating files.
- [src/aek/core/schemas.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/core/schemas.py): Validated `schema_name` (`^[a-z0-9-]+$`) in `load_schema()`.
- [src/aek/core/io.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/core/io.py): Added `redact_secrets()` (PEM private key blocks, `Authorization: Bearer/Basic`, GitHub/OpenAI/AWS/Google/Slack tokens, `API_KEY`/`SECRET_KEY`/`PASSWORD`/etc. assignments); updated `atomic_write_text()` to preserve existing POSIX permissions on updates and apply umask-respecting non-executable mode (`0o666 & ~umask`) on new files.
- [src/aek/quality/gates.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/quality/gates.py): Switched `compute_check_fingerprint()` and `compute_scope_fingerprint()` to `sha256_repo_file()`.
- [src/aek/quality/runner.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/quality/runner.py): Applied `redact_secrets()` in `_truncate_output_tail()` before truncating and persisting `output_tail` in `evidence.json`.
- [src/aek/adapters/base.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/adapters/base.py): Validated `skill_name` (`^[a-z0-9][a-z0-9-]{0,63}$`) in `bundled_skill_text()` and guarded `shutil.rmtree()` against symlinks in `apply_staged_skills()` and `remove_staged_skills()`.
- [src/aek/eval/spec.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/eval/spec.py): Validated `task_id` in `_parse_task()` against `_TASK_ID_RE` (no `..`, `/`, `\`, NUL).
- [src/aek/eval/runners.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/eval/runners.py): Replaced `shlex.quote` with `quote_command_arg` in `CommandAgentRunner.run()`; added `_validate_cli_arg_value()` rejecting empty/NUL/leading-`-` values on `model_id` and `reasoning_effort` in `AntigravityRunner` and `ClaudeCodeRunner`.
- [src/aek/eval/grading.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/eval/grading.py): Checked `.resolve().is_relative_to(root)` in `compute_diff_metrics()` and `measure_context_injected_bytes()` before reading files.
- [src/aek/eval/harness.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/eval/harness.py): Validated `base_commit` hex regex in `_verify_base_commit()`, confined `trial_art_dir` inside `artifacts_root`, hardened `_create_aek_shim_dir()` (`0o700` on POSIX, `%` escaping + quote/newline rejection on Windows), and redacted secrets before saving `transcript.txt`, `raw_stdout.txt`, and `raw_stderr.txt`.
- [tests/test_security_and_packaging.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/tests/test_security_and_packaging.py): Added 6 new regression and lifecycle tests (`test_s1_*` through `test_s5_*` + `test_install_upgrade_idempotency_and_byte_exact_removal`).

### Packaging & Third-Party Notices (`336eec7`)
- [LICENSE](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/LICENSE): Added root MIT License.
- [pyproject.toml](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/pyproject.toml): Updated to PEP 639 (`requires = ["setuptools>=77.0"]`, `license = "MIT"`, `license-files = ["LICENSE", "docs/THIRD-PARTY-NOTICES.md"]`), added `keywords` and PyPI `classifiers`; preserved `version = "0.1.0"`, `requires-python = ">=3.11"`, `dependencies` (`PyYAML>=6.0`, `jsonschema>=4.18`), `[project.scripts]` (`aek = "aek.cli:main"`), and `[tool.setuptools.package-data]`.
- [.gitignore](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/.gitignore): Added `build/`, `dist/`, `*.egg-info/`, `.venv/`.
- [docs/THIRD-PARTY-NOTICES.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/docs/THIRD-PARTY-NOTICES.md): Retained full `obra/superpowers` `v7.0.2` MIT attribution/text; added sections for referenced non-vendored standards (Agent Skills Apache-2.0, AGENTS.md MIT) and pip runtime/dev dependencies (`PyYAML`, `jsonschema`, `pytest`).

### Install/Upgrade/Removal Docs & Docs Consistency Sweep (`b21cc30`)
- [docs/INSTALL.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/docs/INSTALL.md): Documented prerequisites, clean-checkout venv `pip install .`, `aek init`/`doctor`/`plan`/`verify`/`status`/`approve` quickstart, upgrade path (`pip install --upgrade` + `aek sync`), idempotency & no-overwrite guarantees, clean removal (`aek sync --remove`, optional `rm -rf .aek`, `pip uninstall -y aek`), honest adapter status table, and security/operational notes.
- [README.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/README.md): Updated stale Phase 0 status, added quickstart, linked `docs/INSTALL.md`, added CLI/profile/skill overview, honest adapter status table, and honest Phase 5 comparative eval summary pointer.
- [docs/architecture.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/docs/architecture.md): Aligned package layout, Mermaid diagram, skill count (`5`), all 5 adapters and honest `VERIFIED`/`UNVERIFIED` status, Eval Harness Phase 4–5 status, `8` CLI commands, and §5 security guarantees with implemented code.
- [docs/product.md](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/docs/product.md): Fixed `aek remove` -> `aek sync --remove`, `7` -> `8` CLI commands (added `approve`), adapter verification status, and labeled §6 as historical Phase 0–1 plan referencing `STATE.md`.
- [src/aek/cli.py](file:///Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06/src/aek/cli.py): Added `approve` to module docstring.

---

## 2. Hands-On Clean-Checkout Verification (Outside Repository)

Executed after commit `b21cc30` in a clean temp directory (`/tmp/aek-phase06-verify.b6mUeM`, cleaned up on exit) using a fresh `git archive HEAD` export and isolated `venv`:

1. **Clean checkout & install (`pip install`):**
   - `git archive HEAD` exported `141` files to `$TMP/checkout`.
   - `python3 -m venv "$TMP/venv" && "$TMP/venv/bin/pip" install "$TMP/checkout"` succeeded with zero errors; installed `aek 0.1.0`, `PyYAML 6.0.4`, `jsonschema 4.26.0` (plus transitive deps).
   - Verified `site-packages/aek/assets` packaged all `3` profiles (`rapid`, `standard`, `regulated`), `4` schemas (`eval-run`, `evidence`, `project`, `task-state`), and `5` skills (`aek-feature`, `aek-bugfix`, `aek-reverse-engineering`, `aek-systematic-debugging`, `aek-verification-before-completion`).
2. **CLI outside repo:**
   - `"$TMP/venv/bin/aek" --version` -> `aek 0.1.0`
   - `"$TMP/venv/bin/aek" --help` listed all 8 commands (`init, sync, doctor, plan, verify, approve, status, eval`).
3. **Target repo init, doctor, plan, verify:**
   - Scratch repo `$TMP/sample-proj` created with `pyproject.toml`, `app.py`, `tests/test_app.py`, pre-existing `AGENTS.md` (`sha256=290dc6d0fa1d46c5237382b6180ee9f96bf5ca1ee0f608da89687a62333ee42f`, `mode=644`), and `.agents/skills.json` (`sha256=2f93ae7e3b64d7af6c062706df1b36dbe121893ef701c9e2e0c24796af33f1fb`, `mode=644`), plus its own `.venv`.
   - `aek init -C "$PROJ" --profile rapid`: `Initialized .../.aek/project.yaml (profile=rapid, checks=1)`, `sync[antigravity]: changed=7 unchanged=0`.
   - `aek doctor -C "$PROJ"`: exited `0`, `AGENTS.md` `990 bytes <= 1500`, `adapter=antigravity status=VERIFIED`.
   - `aek plan -C "$PROJ" --task t1 --intent bugfix --files app.py`: routed `FAST (complexity=low, risk=low)`.
   - `aek verify -C "$PROJ" --task t1`: exited `0`, `overall_status: PASS`, `[det] pytest (test, req=True): PASS (ran)`.
4. **Re-init / re-sync idempotency & conflict refusal:**
   - Re-running `aek init -C "$PROJ"` and `aek sync -C "$PROJ"` left `.aek/project.yaml`, `AGENTS.md`, `.agents/skills.json`, and `.aek/.gitignore` SHA-256 identical (`IDEMPOTENCY_OK=true`).
   - Running `aek init -C "$PROJ" --profile regulated` without `--force` exited `1` (`CONFLICT_RC=1`) without modifying `.aek/project.yaml`.
5. **Upgrade & clean removal:**
   - `pip install --upgrade "$TMP/checkout"` + `aek sync -C "$PROJ"` exited `0` (`UPGRADE_OK=true`, `changed=[] unchanged=7`).
   - `aek sync -C "$PROJ" --remove` removed `.aek/skills` and restored `AGENTS.md` (`sha256=290dc6d0...ee42f`, `mode=644`) and `.agents/skills.json` (`sha256=2f93ae7e...3f1fb`, `mode=644`) **byte-for-byte** (`cmp -s` passed on both).
   - `rm -rf "$PROJ/.aek"` + `pip uninstall -y aek` removed `$TMP/venv/bin/aek` cleanly (`UNINSTALL_OK=true`).

---

## 3. Security Review Findings & Disposition

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| **S1** | P1 | `task_id` in `task_dir()` and `eval/spec.py` lacked path-traversal validation; `_verify_base_commit()` accepted arbitrary git refs | **Fixed** (`validate_task_id`, `_TASK_ID_RE`, `trial_art_dir` containment, hex-only `base_commit`) + `test_s1_*` |
| **S2** | P1 | `target_files`, `ContextProvider`, `sha256_file`, `load_schema`, `bundled_skill_text`, `rmtree` in `adapters/base.py`, and eval grading file reads lacked repo-root/symlink containment | **Fixed** (`resolve_repo_rel`, `sha256_repo_file`, `.is_relative_to(root)`, symlink guards) + `test_s2_*` |
| **S3** | P1 | `CommandAgentRunner` used `shlex.quote` (unsafe on Windows); `AntigravityRunner`/`ClaudeCodeRunner` accepted `-`-prefixed `model_id`/`reasoning_effort`; POSIX eval shim was `o+x` and Windows shim didn't escape `%` | **Fixed** (`quote_command_arg`, `_validate_cli_arg_value`, `0o700` shim, Windows `%` escaping) + `test_s3_*` |
| **S4** | P1 | Deterministic `output_tail` (saved in `evidence.json`) and eval `transcript.txt`/`raw_stdout.txt`/`raw_stderr.txt` did not scrub recognized secret/token patterns | **Fixed** (`redact_secrets()` in `core/io.py`, `quality/runner.py`, `eval/harness.py`) + `test_s4_*` |
| **S5** | P1 | `atomic_write_text()` used `mkstemp` (`0o600`), silently stripping group/world read bits (`0o644` -> `0o600`) on `AGENTS.md` / `.agents/skills.json` updates | **Fixed** (preserve existing `lstat` mode on updates; `0o666 & ~umask` on new files) + `test_s5_*` |
| **L1** | P2/Low | `checks[].command` and `eval --agent-cmd` intentionally execute configured shell commands via `shell=True` | **Known limitation** — documented in `docs/INSTALL.md` §7 (review `.aek/project.yaml` before running `aek verify` in untrusted repos) |
| **L2** | P2/Low | `aek approve` interactive TTY check can be satisfied by an agent with PTY access | **Known limitation** — already documented in `docs/architecture.md` §3.4, `cli.py`, and `docs/INSTALL.md` §7 |

---

## 4. Full Test Suite Verification

Executed after all code, packaging, and documentation commits:

```text
$ zsh -l -c 'export PATH="/Users/thanhnguyen/Library/Application Support/fnm/node-versions/v24.12.0/installation/bin:$PATH" && cd /Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase06 && PYTHONPATH=src python3 -m pytest -q'
68 passed, 1 warning in 57.64s
```

*(62 pre-existing tests + 6 new Phase 6 tests in `tests/test_security_and_packaging.py`; single warning is the pre-existing `pytest_asyncio` Python 3.14 `DeprecationWarning`.)*

---

## 5. Known Limitations

1. **`codex`, `copilot`, and `generic` adapters remain `UNVERIFIED`** in live agent sessions (unchanged from Phase 3).
2. **`checks[].command` and `aek eval --agent-cmd` execute via `shell=True`** by design for cross-platform project check commands; untrusted `.aek/project.yaml` files must be inspected before running `aek verify`.
3. **Interactive TTY `aek approve` limitation** remains as documented: strong non-repudiation requires human-signed Git commits or external CI approvals.
4. **GitHub Actions CI matrix (`.github/workflows/ci.yml`)** has not been executed on GitHub-hosted Linux/Windows runners in this local workspace.
5. **Gate R2** (independent adversarial review by Gemini 4 Carbon) has not yet been executed; triggered separately by the coordinator.

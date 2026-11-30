# R1 Fix Report — ai-engineering-kit (`antigravity/aek-r1-fixes`)

- **Branch:** `antigravity/aek-r1-fixes` (based on `main` @ `6bbf9d1`)
- **Date:** 2026-11-24
- **Specification:** [`docs/reviews/R1-CLAUDE-REVIEW.md`](docs/reviews/R1-CLAUDE-REVIEW.md) (3 P0 + 3 P1 findings only)

---

## 1. Per-Finding Disposition (P0 and P1)

| Finding | Fixed How | Files Changed | Regression Test(s) |
|---|---|---|---|
| **P0-1** Semantic & human entries lacked `inputs_fingerprint` and carried over across code changes (Repro A) | Added `compute_scope_fingerprint()` (`aek:git_head`, `aek:git_diff`, plus active scope file SHA-256 hashes). Added required `inputs_fingerprint` to `semantic` and `human_decisions` items in `contracts/evidence.schema.json` and `src/aek/assets/schemas/evidence.schema.json`. Updated `run_verify()` to reset prior semantic/human entries to `NOT_RUN` (clearing reviewer/approver fields) on fingerprint mismatch, and updated `evaluate_evidence_staleness()` to flag stale semantic/human entries. | `src/aek/quality/gates.py`, `contracts/evidence.schema.json`, `src/aek/assets/schemas/evidence.schema.json` | `tests/test_gates.py::test_p0_1_repro_a_semantic_and_human_invalidated_on_code_change` |
| **P0-2** All `NOT_APPLICABLE` checks on code scope allowed `overall_status: PASS` (Repro C) | Updated `run_verify()` so whenever `touches_code` is true and zero required deterministic checks executed or cached (`PASS`/`FAIL`), AEK emits blocking `NOT_RUN` entries (`no-applicable-kind:<kind>` for each `required_check_kinds` kind not in `not_applicable_kinds`, or `no-deterministic-checks` / `no-applicable-deterministic-checks` fallback). Updated `evaluate_evidence_staleness()` to skip synthetic `no-applicable-*` IDs. | `src/aek/quality/gates.py` | `tests/test_gates.py::test_p0_2_repro_c_all_not_applicable_checks_on_code_cannot_pass` |
| **P0-3** Fallback check fingerprint omitted `git_head` and diff hash when changed files existed (Repro D) | Added `get_git_diff_digest()` in `context.py` (SHA-256 of staged and unstaged raw git diffs excluding `.aek`). Updated `compute_check_fingerprint()` fallback branch (no `watch_paths`) to always include `aek:git_head` and `aek:git_diff` even when `changed_files` / `target_files` are non-empty. | `src/aek/core/context.py`, `src/aek/quality/gates.py` | `tests/test_invalidation.py::test_p0_3_repro_d_fallback_fingerprint_includes_head_and_diff` |
| **P1-1** `policy_overrides` could silently weaken profiles without `check_waiver` (Repro E) | Added `PolicyDowngradeError`, `POLICY_PATH_ORDER`, and `compute_policy_overrides_digest()` in `profiles.py`. Made `resolve_effective_policy()` raise-only (list union, `min_path_for_code` = max, `fast_path_max_files` = min, booleans OR) and reject any downgrade unless waived in `check_waiver`. Added `check_waiver` to `project.schema.json` (+ assets copy) and `policy_overrides_digest` to `evidence.schema.json` (+ assets copy). `load_project_config()` raises `ConfigError` on unwaived downgrades; `run_verify()` records `policy_overrides_digest`; `evaluate_evidence_staleness()` flags digest drift; `aek doctor` warns on active `check_waiver`. | `src/aek/core/profiles.py`, `src/aek/core/config.py`, `src/aek/quality/gates.py`, `src/aek/cli.py`, `contracts/project.schema.json`, `src/aek/assets/schemas/project.schema.json`, `contracts/evidence.schema.json`, `src/aek/assets/schemas/evidence.schema.json` | `tests/test_profiles.py::test_p1_1_repro_e_policy_overrides_reject_downgrade_without_waiver`, `tests/test_profiles.py::test_p1_1_policy_overrides_raise_only_waiver_and_evidence_digest` |
| **P1-2** Human decisions accepted non-interactive flags on `aek verify` with no TTY check or provenance | Removed `--record-decision`, `--decision`, `--rationale`, `--approver` from `aek verify`. Added dedicated `aek approve` subcommand (`_cmd_approve` + `is_interactive_tty()`). Interactive TTY sessions prompt for missing fields + `y/N` confirmation and record `recorded_via: "interactive-tty"`; non-interactive calls record `recorded_via: "non-interactive"` and force `status: "NOT_RUN"` (also enforced in `aggregate_overall_status()`). Added `recorded_via` to `evidence.schema.json` (+ assets copy). Documented honestly in `aek approve --help`, CLI warning, and `docs/architecture.md` that an agent with shell/PTY access can still forge a TTY prompt and true enforcement requires a human-signed commit/signature. Updated `aek-feature/SKILL.md`. | `src/aek/cli.py`, `src/aek/quality/gates.py`, `contracts/evidence.schema.json`, `src/aek/assets/schemas/evidence.schema.json`, `src/aek/assets/skills/aek-feature/SKILL.md`, `docs/architecture.md` | `tests/test_gates.py::test_human_decision_requires_rationale_and_approver`, `tests/test_gates.py::test_p1_2_non_interactive_approve_marked_and_treated_as_not_run`, `tests/test_gates.py::test_p1_2_interactive_approve_requires_confirmation` |
| **P1-3** Antigravity staged skills globally (`~/.aek/skills`) where live `agy` returned `NONE`, while `doctor` reported healthy | Decided ADR-0005 amendment: stage skills into gitignored workspace-local `.aek/skills/` (`SKILLS_ENTRY_PATH = ".aek/skills"`), always ensure `skills/` is in `.aek/.gitignore` via `ensure_aek_gitignore()` while preserving custom lines, and clean `.aek/skills/` on `aek sync --remove`. Added `SKILLS_LIVE_VERIFIED` gate so `doctor_check()` emits `warn` / `UNVERIFIED` whenever unverified; flipped `SKILLS_LIVE_VERIFIED = True` only after the live `agy` tests below passed. | `src/aek/adapters/antigravity.py`, `src/aek/core/config.py`, `docs/adr/0005-antigravity-first-zero-copy-adapters.md`, `docs/architecture.md` | `tests/test_adapters.py::test_agents_block_budget_preserves_user_content_and_is_idempotent`, `tests/test_adapters.py::test_p1_3_doctor_warns_unverified_until_live_verified`, `tests/test_e2e_vertical_slice.py::test_end_to_end_vertical_slice` |

---

## 2. Live `agy` Skill-Load Verification Outcome (`PASS`)

Executed against a fresh temporary Git repository `/tmp/aek-r1-agy-live` (cleaned up afterward) using `PYTHONPATH="$(pwd)/src" python3 -m aek` and headless `agy --mode plan --print-timeout 90s`:

1. **Test 1 — All 3 staged skills (`aek init -C /tmp/aek-r1-agy-live --profile rapid`):**
   - `.aek/.gitignore` contained `tasks/` and `skills/`.
   - `.agents/skills.json` contained `{"entries": [{"path": ".aek/skills", "include_only": ["aek-feature", "aek-bugfix", "aek-reverse-engineering"]}]}`.
   - Prompt: `"Check your Available skills list. Reply with ONLY the exact names of any skills starting with 'aek-' (comma-separated, or NONE if none), followed by a newline and the description of aek-bugfix if present."`
   - Verbatim output:
     ```text
     aek-bugfix, aek-feature, aek-reverse-engineering
     Use this skill when diagnosing and fixing a bug, regression, or failing test in an AEK-managed repository. Enforces root-cause reproduction before edits, minimal scoped fixes, and deterministic verification via aek verify.
     ```
2. **Test 2 — `include_only` selectivity (`skills: ["aek-feature"]` + `aek sync`):**
   - `git -C /tmp/aek-r1-agy-live status --short -uall` showed only `.aek/.gitignore`, `.aek/project.yaml`, `.agents/skills.json`, and `AGENTS.md` (confirming `.aek/skills/` is gitignored).
   - Prompt: `"Check your Available skills list. Reply with ONLY the exact names of any skills starting with 'aek-' (comma-separated, or NONE if none)."`
   - Verbatim output:
     ```text
     aek-feature
     ```

Because both skill discovery from gitignored `.aek/skills/` and `include_only` filtering succeeded in live `agy`, `SKILLS_LIVE_VERIFIED` in `src/aek/adapters/antigravity.py` was set to `True`.

---

## 3. Full Test Output Summary

Executed from `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-r1-fixes` with `PYTHONPATH=src` (note: without `PYTHONPATH=src`, the host environment's editable `.pth` still resolves the earlier `aek-phase02` worktree at `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-phase02/src/aek/__init__.py` rather than this worktree):

```text
$ PYTHONPATH=src python3 -m pytest -q
..........................                                               [100%]
=============================== warnings summary ===============================
tests/test_adapters.py::test_agents_block_budget_preserves_user_content_and_is_idempotent
  /Library/Frameworks/Python.framework/Versions/3.14/lib/python3.14/site-packages/pytest_asyncio/plugin.py:1216: DeprecationWarning: 'asyncio.get_event_loop_policy' is deprecated and slated for removal in Python 3.16
    return asyncio.get_event_loop_policy()

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
26 passed, 1 warning in 19.97s
```

---

## 4. Deliberately Left Open (Out of Scope for R1 Fix Round)

Per `/tmp/AEK_R1_FIX_TASK.md` ("Fix EXACTLY the 3 P0 and 3 P1 findings ... Do NOT fix P2/P3 items in this round and do not add features"), the following items from [`docs/reviews/R1-CLAUDE-REVIEW.md`](docs/reviews/R1-CLAUDE-REVIEW.md) were intentionally left open for Phase 3:

- **P2s:** `aek plan` re-run risk/path preservation (Repro B2 in `core/state.py`), `python -m pytest -q` auto-detection + exit 126/127 -> `NOT_RUN` (`core/config.py`, `quality/runner.py`), `"minLength": 1` -> `"minItems": 1` on array schemas (`task-state.schema.json`, `eval-run.schema.json`), `git ls-files` replacing `_walk_repo_files` (`quality/gates.py`), and Windows `USERPROFILE` / command quoting / 3-OS CI matrix.
- **P3s:** `aek eval` non-implemented exit code (`cli.py`), `runner.py` `cwd` repo-containment check, and `Remove / simplify` items (`PLANNING_PHASES` / `--complete-phase`, `GenericAdapter` unification, and deduplicating `_atomic_write_*` helpers).

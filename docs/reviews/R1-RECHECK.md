# Gate R1 Re-Check — Independent Adversarial Review (Carbon)

- **Branch / Commit Reviewed:** `carbon/aek-r1-recheck` @ `738aa47` (`git diff 6bbf9d1..738aa47`, merging `antigravity/aek-r1-fixes`)
- **Environment:** `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3` (Python 3.14.7, pytest 8.4.2), `PYTHONPATH=src`, scratch fixtures isolated in `/tmp/aek-recheck-*`
- **Original Review:** [`docs/reviews/R1-CLAUDE-REVIEW.md`](R1-CLAUDE-REVIEW.md)
- **Overall Gate Verdict:** **PASS** (6/6 P0 and P1 findings **FIXED**; 0 regressions)

---

## Full Test Suite (Login Shell)

```text
$ zsh -l -c 'PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -v'
platform darwin -- Python 3.14.7, pytest-8.4.2, pluggy-1.6.0
collected 26 items
...
======================== 26 passed, 1 warning in 16.44s ========================
```

---

## Per-Finding Verdicts & Adversarial Evidence

### 1. P0-1 (Repro A) — Semantic & human approvals surviving code changes — **FIXED**

- **Independent Reproduction (`/tmp/aek-recheck-p0-1`):**
  - Setup: `standard` profile, `adapters: [generic]`, check `{id: t, kind: test, command: 'true', applies_to: ['src/**'], required: true}`.
  - Commands:
    ```bash
    PYTHONPATH=src python3 -m aek plan -C /tmp/aek-recheck-p0-1 --task a --files src/a.py --breaking-change
    # edited src/a.py -> "def f(): return 2"
    PYTHONPATH=src python3 -m aek verify -C /tmp/aek-recheck-p0-1 --task a \
      --record-semantic architecture-and-requirements=PASS --notes "reviewed v2" --json
    # interactive PTY (pty.openpty, confirming "y"):
    PYTHONPATH=src python3 -m aek approve -C /tmp/aek-recheck-p0-1 --task a --gate breaking_change \
      --status PASS --decision "approve v2" --rationale "safe break" --approver alice
    ```
  - Initial result: exit `0`, `overall_status: "PASS"`, both `semantic[0]` and `human_decisions[0]` persisted `inputs_fingerprint` keys `['aek:git_diff', 'aek:git_head', 'src/a.py']`.
  - Code rewrite (`src/a.py` -> `'REWRITTEN_DANGEROUS'`):
    - `aek status --task a --json` → `evidence_status: "PARTIAL"`, `evidence_stale: true`, `evidence_stale_reasons`:
      `["check 't' inputs changed: aek:git_diff, src/a.py", "semantic gate 'architecture-and-requirements' inputs changed: aek:git_diff, src/a.py", "human decision 'breaking_change' inputs changed: aek:git_diff, src/a.py"]`.
    - `aek verify --task a --json` → exit `2`, `overall_status: "PARTIAL"`, `semantic[0].status: "NOT_RUN"` (`reviewer: null`), `human_decisions[0].status: "NOT_RUN"` (`approver: null`).
- **Adversarial Bypass Attempts:**
  1. **Bypass A1 (Hand-edit `evidence.json` setting `overall_status="PASS"`, `stale=false`, `recorded_via="interactive-tty"`, and transplanting `deterministic[0].inputs_fingerprint` into `semantic[0]` and `human_decisions[0]`):** Rejected. Deterministic fingerprints carry `aek:command` whereas `compute_scope_fingerprint()` does not; `aek status` reported `PARTIAL (stale=True)` and `aek verify` exited `2`, resetting both gates to `NOT_RUN`.
  2. **Bypass A2 (Hand-edit `evidence.json` `inputs_fingerprint` with dummy string `"not-a-sha256"`):** Rejected fail-closed by `validate_against_schema` (`Error: Schema validation failed for evidence: semantic.0.inputs_fingerprint.src/a.py: 'not-a-sha256' does not match '^[0-9a-f]{64}$'`, exit `1`).
  3. **Bypass A3 (Drop untracked out-of-scope `src/backdoor.py` after clean `PASS`, leaving `src/a.py` and `git diff` untouched):** Rejected. `compute_scope_fingerprint()` unions `get_git_changed_files()` (`git ls-files --others --exclude-standard`); `aek verify` exited `2` (`overall_status: "PARTIAL"`, both gates reset to `NOT_RUN`).
  - *(Trust-boundary note: Recomputing all exact live SHA-256 digests directly into unsigned `.aek/tasks/<a>/evidence.json` on disk would match `scope_fp`, which matches the documented boundary in `docs/architecture.md` §3.4 that local unsigned files cannot stop an actor with repo/shell write access without external human-signed commits.)*

---

### 2. P0-2 (Repro C) — All `NOT_APPLICABLE` checks on code scope returning `PASS` — **FIXED**

- **Independent Reproduction (`/tmp/aek-recheck-p0-2`):**
  - Setup: `standard` profile, check `{id: t, kind: test, command: 'true', applies_to: ['src/**'], required: true}`; created `lib/z.py`.
  - Commands & output:
    ```bash
    PYTHONPATH=src python3 -m aek plan -C /tmp/aek-recheck-p0-2 --task c --files lib/z.py
    PYTHONPATH=src python3 -m aek verify -C /tmp/aek-recheck-p0-2 --task c --json
    # -> rc: 2, overall_status: "NOT_RUN"
    # -> deterministic: [('t', 'NOT_APPLICABLE'), ('no-applicable-kind:lint', 'NOT_RUN'), ('no-applicable-kind:test', 'NOT_RUN')]
    ```
- **Adversarial Bypass Attempt:**
  - **Bypass C1 (Add optional check `{id: opt, kind: custom, command: 'true', required: false}` with no `applies_to` so `opt` executes and `PASS`es on `lib/z.py`):** Blocked. `executed_required` filters strictly on `d["required"] == True`, so AEK still emitted `no-applicable-kind:lint` and `no-applicable-kind:test` (`NOT_RUN`) and returned `overall_status: "PARTIAL"`, exit `2` (`det: [('opt', 'PASS', False), ('t', 'NOT_APPLICABLE', True), ('no-applicable-kind:lint', 'NOT_RUN', True), ('no-applicable-kind:test', 'NOT_RUN', True)]`).
- **Docs-Only Non-Overblocking Verification:**
  - Clean code tree + `docs/guide.md`: `aek plan --task c-doc --files docs/guide.md && aek verify --task c-doc --json` → exit `0`, `overall_status: "PASS"`, `deterministic: [('t', 'NOT_APPLICABLE')]`.

---

### 3. P0-3 (Repro D) — Fallback check cache returning stale `PASS` after breaking commit / diff — **FIXED**

- **Independent Reproduction (`/tmp/aek-recheck-p0-3`):**
  - Setup: `rapid` profile, check `{id: t, kind: test, command: 'grep -q ok src/b.txt && test ! -f src/poison.flag', required: true}` (no `watch_paths`).
  - Baseline: planned `--task d --files src/a.py`, dirtied `src/a.py` (`a = 2`). First `aek verify` → `rc: 0, overall_status: "PASS", cached: false`; second `aek verify` → `rc: 0, cached: true`.
  - **Original Repro D (new commit breaking `src/b.txt` -> `BROKEN_COMMITTED` while `src/a.py` remained dirty with `a = 2`):**
    ```text
    PYTHONPATH=src python3 -m aek verify -C /tmp/aek-recheck-p0-3 --task d --json
    -> rc: 1, overall_status: "FAIL", cached: false
    ```
  - **Uncommitted Variants:**
    1. **Variant D1 (unstaged edit to tracked `src/b.txt` -> `BROKEN_UNSTAGED`, no `git add`/`commit`):** `aek:git_diff` + `changed_files` invalidated cache → `rc: 1, overall_status: "FAIL", cached: false`.
    2. **Variant D2 (untracked `src/poison.flag` created without modifying any tracked file):** `fallback_files` (`git ls-files --others --exclude-standard`) invalidated cache → `rc: 1, overall_status: "FAIL", cached: false`.

---

### 4. P1-1 (Repro E) — `policy_overrides` silently downgrading `regulated` profile — **FIXED**

- **Independent Reproduction (`/tmp/aek-recheck-p1-1`):**
  - `profile: regulated` + Repro E `policy_overrides` (`min_path_for_code: FAST`, empty `required_check_kinds` / `require_semantic_review_on` / `require_human_decision_on`, `require_all_policy_kinds_configured: false`) without `check_waiver`:
    - `aek doctor --json` → exit `1`, `healthy: false`, error:
      `Profile 'regulated' policy_overrides cannot downgrade without a recorded check_waiver: min_path_for_code (STANDARD -> FAST); required_check_kinds (drops ['lint', 'security', 'test']); require_all_policy_kinds_configured (True -> False); require_semantic_review_on (drops ['DEEP', 'FAST', 'STANDARD']); require_human_decision_on (drops ['breaking_change', 'check_waiver', 'irreversible_change', 'security_impact', 'sensitive_path', 'unresolved_requirement'])`.
    - `aek plan --task e --files app.py --security-impact` → exit `1` (`ConfigError`).
- **Adversarial Bypass Attempts:**
  1. **Bypass E1 (Partial waiver — `waived_keys: [min_path_for_code]` while also dropping `required_check_kinds`):** Rejected (`doctor` exit `1`, naming unwaived `required_check_kinds`).
  2. **Bypass E2 (Whitespace-only `decision: "   "`, `rationale: "   "`, `approver: "   "` in `check_waiver`):** Rejected (`_valid_waived_keys()` strips whitespace; `doctor` exit `1`).
- **Valid `check_waiver` + Digest Surface:**
  - With `check_waiver` waiving `['required_check_kinds', 'require_all_policy_kinds_configured']` approved by `sec-lead`:
    - `aek doctor --json` → `healthy: true`, surfaced warning:
      `"Active check_waiver for keys ['required_check_kinds', 'require_all_policy_kinds_configured'] approved by sec-lead (digest=d6c5c48276a99363c6360b0eca0bffddbec8958bb3376414a11cb01bb403361c)."`
    - `aek verify` recorded matching `policy_overrides_digest: "d6c5c48276a99363c6360b0eca0bffddbec8958bb3376414a11cb01bb403361c"` in `evidence.json`.

---

### 5. P1-2 — Self-approval via CLI flags on `aek verify` / non-TTY `aek approve` — **FIXED**

- **Removed `verify` flags:**
  ```text
  $ PYTHONPATH=src python3 -m aek verify -C /tmp/aek-recheck-p0-1 --task a --record-decision breaking_change=PASS
  aek: error: unrecognized arguments: --record-decision breaking_change=PASS   (exit 2)
  ```
- **Non-interactive `aek approve` (including piped `y\n` and `NOT_APPLICABLE` bypass):**
  - `printf 'y\n' | PYTHONPATH=src python3 -m aek approve ... --gate breaking_change --status PASS --decision d --rationale r --approver bot --json` → exit `2`, `overall_status: "PARTIAL"`, `human_decisions[0].status: "NOT_RUN"`, `recorded_via: "non-interactive"`.
  - **Bypass attempt (`printf 'y\n' | ... aek approve --gate breaking_change --status NOT_APPLICABLE`):** Also forced to `status: "NOT_RUN"`, `recorded_via: "non-interactive"`, `overall_status: "PARTIAL"`, exit `2` (and `_effective_gate_status()` independently treats any `recorded_via == "non-interactive"` entry as `NOT_RUN`).
- **Interactive PTY flow (`pty.openpty()`):**
  - Answering `n` at `Confirm recording gate 'breaking_change' as PASS? [y/N]:` → printed `Approval aborted by user; no decision recorded.` and exited `1`.
  - Answering `y` with non-empty `--decision`/`--rationale`/`--approver` → exited `0`, `overall_status: "PASS"`, `human_decisions[0].status: "PASS"`, `recorded_via: "interactive-tty"`.
  - *(Minor P3 note: interactive TTY `--status NOT_APPLICABLE` confirms `[y/N]` without prompting for rationale/approver; non-TTY callers remain blocked.)*

---

### 6. P1-3 — Antigravity skill staging in gitignored `.aek/skills/` & live `agy` check — **FIXED**

- **Workspace-local gitignored staging (`/tmp/aek-recheck-p1-3-agy`):**
  - `PYTHONPATH=src python3 -m aek init -C /tmp/aek-recheck-p1-3-agy --profile rapid` wrote `tasks/` and `skills/` into `.aek/.gitignore`, staged `.aek/skills/{aek-feature,aek-bugfix,aek-reverse-engineering}/SKILL.md`, and wrote `{"entries": [{"path": ".aek/skills", "include_only": ["aek-feature", "aek-bugfix", "aek-reverse-engineering"]}]}` to `.agents/skills.json`.
  - `git status --short -uall` showed only `?? .aek/.gitignore`, `?? .aek/project.yaml`, `?? .agents/skills.json`, `?? AGENTS.md` (zero staged skill files tracked by Git).
- **Independent Live `agy` Verification (`agy --mode plan --print-timeout 90s -p ...`):**
  1. **All 3 skills + `aek-reverse-engineering` description:**
     ```bash
     agy --mode plan --print-timeout 90s -p "Check your Available skills list. Reply with ONLY the exact names of any skills starting with 'aek-' (comma-separated, sorted alphabetically, or NONE if none), followed by a newline and the exact description of aek-reverse-engineering if present."
     ```
     Verbatim output:
     ```text
     aek-bugfix, aek-feature, aek-reverse-engineering
     Use this skill when mapping, understanding, or documenting an unfamiliar or legacy codebase in an AEK-managed repository. Enforces read-only evidence-backed analysis grounded in verified file paths and symbols before proposing changes.
     ```
  2. **`include_only` selectivity (`skills: ["aek-bugfix"]` + `aek sync`, while all 3 skill folders remained in `.aek/skills/`):**
     ```bash
     agy --mode plan --print-timeout 90s -p "Check your Available skills list. Reply with ONLY the exact names of any skills starting with 'aek-' (comma-separated, or NONE if none)."
     ```
     Verbatim output:
     ```text
     aek-bugfix
     ```
- **`UNVERIFIED` / `warn` fallback check:** Confirmed in `src/aek/adapters/antigravity.py:129-152, 364-379, 421-430` (and `test_p1_3_doctor_warns_unverified_until_live_verified`) that if `SKILLS_LIVE_VERIFIED` were `False`, `capabilities()` returns `verification_status="UNVERIFIED"` / `skills="partial"` and `doctor_check()` emits `warn` diagnostics (`"... skills UNVERIFIED in agy"`).

---

## Item 7 Judgement — Non-Login SSH `24/26` vs. Login Shell `26/26`

Reproduced both exact failures with Python 3.14 + `PYTHONPATH=src` under a restricted non-login `PATH="/usr/bin:/bin:/usr/sbin:/sbin"`. **Judgement: Neither failure weakens any P0 or P1 guarantee — both fail closed — though they have two distinct environmental causes:**

1. **`test_end_to_end_vertical_slice` (`assert 1 == 0`):** Solely the already-known, deferred P2 issue (`src/aek/core/config.py:133`). Auto-detected bare `pytest -q` executes under `/bin/sh`, fails with exit `127` (`/bin/sh: pytest: command not found`) when `pytest` is off `PATH` (or resolves to Xcode Python), and fail-closed gates report `overall_status: "FAIL"`.
2. **`test_p0_2_repro_c_all_not_applicable_checks_on_code_cannot_pass` (`tests/test_gates.py:338`, `assert 'NOT_RUN' == 'PASS'`):** This test already uses `sys.executable`, and its P0-2 code-scope assertions (`lines 323-329`) **pass**. The failure occurs only on the trailing *docs-only* sub-assertion due to **test-helper Git hook leakage on this host**:
   - Host `~/.gitconfig` sets `core.hookspath=/Users/thanhnguyen/.codex/git-hooks`.
   - When `_init_git(tmp_path)` runs `git commit`, `~/.codex/git-hooks/pre-commit` runs `lefthook -h` (which succeeds cleanly via `/opt/homebrew/bin/lefthook` in a login shell). When `/opt/homebrew/bin` is absent from `PATH` in non-login SSH, the hook falls through to `elif swift package plugin lefthook` (`/usr/bin/swift`), which creates untracked `.build/.buildSystem_debug` and `.build/CACHEDIR.TAG` inside `tmp_path`:
     ```text
     LOGIN_PATH     changed_files: ['README.md']                                        -> doc_ev: PASS
     NON_LOGIN_PATH changed_files: ['.build/.buildSystem_debug', '.build/CACHEDIR.TAG', 'README.md'] -> doc_ev: NOT_RUN
     ```
   - Seeing untracked `.build/*` files (`not is_non_code_path(...) == True`), AEK's P0-2 logic set `touches_code = True` and **failed closed (`NOT_RUN`)**, refusing to grant a docs-only `PASS` in a polluted working tree. Isolating test `git commit` calls from host global hooks (`--no-verify` or `GIT_CONFIG_GLOBAL=/dev/null`, alongside P2's `HOME`/`USERPROFILE` test-isolation item) is test hygiene only; the P0-2 runtime guarantee itself is strengthened, not weakened.

---

## Final Gate R1 Re-Check Verdict: **PASS**

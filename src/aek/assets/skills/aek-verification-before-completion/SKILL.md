---
name: aek-verification-before-completion
description: >-
  Use ONLY immediately before claiming any AEK engineering task, bugfix, feature,
  or codebase analysis is complete. Enforces fresh post-edit deterministic checks,
  non-forged semantic/human gates, and exact command-output reporting.
license: MIT
metadata:
  aek_kind: discipline
  aek_workflows: feature,bugfix,reverse-engineering
  aek_version: "0.1.0"
  adapted_from: "obra/superpowers v7.0.2 (MIT)"
---

# AEK Verification Before Completion Discipline

## Purpose
Ensure zero unsupported completion claims by requiring fresh, post-edit, fail-closed quality-gate evidence before reporting success.

## Activation Criteria
- Activate ONLY at the verification/validation stage immediately prior to declaring any task complete (`verify` / `validate` phase across `feature`, `bugfix`, or `reverse-engineering`).
- Do **not** inject or read this skill during initial planning unless verifying completion readiness.

## Required Context
- `.aek/tasks/<task-id>/state.json` and `.aek/tasks/<task-id>/evidence.json` (if present).
- Exact list of files modified or artifacts produced during the task.

## Verification-Before-Completion Gate Protocol
1. **Fresh Execution After Final Edit:**
   - Run `aek verify --task <task-id>` after the **last** edit to code, tests, config, or docs. Never rely on pre-edit test runs or memory.
   - Run `aek status --task <task-id>` if unsure whether live SHA-256 `inputs_fingerprint` digests are stale.
2. **Fail-Closed Interpretation:**
   - `overall_status == "PASS"` (exit code `0`) is the **only** passing state.
   - `FAIL` (exit `1`), `PARTIAL` (exit `2`), and `NOT_RUN` (exit `2`, including missing tools exiting `126`/`127` or unconfigured required checks) NEVER count as completion.
3. **Semantic & Human Gate Integrity:**
   - When semantic review is required by the active profile/path, record it via `aek verify --record-semantic <id>=PASS --evidence-ref <path:line> --notes "<summary>"` citing directly observed files/lines.
   - When human decisions are triggered (`sensitive_path`, `security_impact`, `breaking_change`, `irreversible_change`, etc.), a human must confirm interactively via `aek approve --gate <id>`; non-interactive calls remain `NOT_RUN`.
4. **Honest Reporting:**
   - Report only exact commands executed after the final edit, observed exit codes, counts, and any `UNVERIFIED` or `NOT_RUN` items with their exact reasons.

## Outputs & Verification
- Fresh schema-valid `.aek/tasks/<task-id>/evidence.json` with `overall_status == "PASS"` and `stale == false` (or explicit failure/gap report if blocked).

## Dependencies & Limitations
- Requires `.aek/project.yaml` configured with applicable checks; if checks are missing or tools are absent (`NOT_RUN`), report the blocker instead of claiming success.

---
*Adaptation Notice: Adapted into AEK's deterministic Quality Harness from `obra/superpowers` (`verification-before-completion`, v7.0.2, MIT License — https://github.com/obra/superpowers). See `docs/THIRD-PARTY-NOTICES.md` for full license text.*

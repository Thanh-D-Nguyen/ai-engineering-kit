# ADR-0004: Deterministic-First Quality Gates and Non-Forgeable Evidence Receipts

- **Status:** Accepted
- **Date:** 2026-11-24

## Context
Prompt-only methodology frameworks (e.g., pure skill packs) rely on LLM compliance to verify work, leading to skipped tests, silent partial checks, and fabricated completion claims. `BRIEF.md` mandates three distinct verification categories and strict state semantics where `NOT_RUN` is never treated as success.

## Decision
1. **Ordered Three-Category Model:**
   - **Deterministic:** Real subprocess execution of checks declared in `.aek/project.yaml`, capturing exact command, exit code, duration, bounded output tail (≤4 KB), and SHA-256 `inputs_fingerprint`.
   - **Semantic:** Structured review criteria required by path + profile, recorded explicitly with evidence references (`file:line` / summary).
   - **Human Decisions:** Automatically created in `NOT_RUN` state when risk/profile triggers fire (`sensitive_path`, `security_impact`, `breaking_change`, `irreversible_change`, `unresolved_requirement`, `check_waiver`); resolved only by explicit human decision recording (`decision`, `rationale`, `approver`, timestamp).
2. **Strict 5-State Vocabulary:** Every gate and `overall_status` uses only `PASS | FAIL | PARTIAL | NOT_RUN | NOT_APPLICABLE` (validated by `contracts/evidence.schema.json`).
3. **Fail-Closed Aggregation:** `overall_status == PASS` (and CLI exit code `0`) occurs **only** when every required check across all active categories is `PASS` or `NOT_APPLICABLE`, zero checks are `FAIL`/`PARTIAL`/`NOT_RUN`, and `stale == false`.

## Consequences
- Machine-readable audit trail (`.aek/tasks/<id>/evidence.json`) supports both local developer trust and regulated-profile compliance.
- Eliminates silent "tests skipped → PASS" bugs.
- Requires projects to declare real check commands in `.aek/project.yaml` (auto-detected with confirmation during `aek init`); repos with zero declared checks cannot falsely claim deterministic test coverage.

## Alternatives Rejected
- **LLM-as-a-Judge as primary gate:** Non-deterministic, slow, expensive, and can hallucinate pass verdicts when tests fail.
- **Boolean pass/fail only:** Collapses `NOT_RUN`, `PARTIAL`, and `NOT_APPLICABLE` into misleading pass/fail states.

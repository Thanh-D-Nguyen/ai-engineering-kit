# ORCHESTRATION — who does what

Owner's constraints (2026-11-24): Gemini capacity in Antigravity (`agy`) is
currently plentiful — spend it freely. Claude quota is scarce — spend it
only where an independent, adversarial eye changes the outcome, and make
every Claude session token-lean (see `REVIEW-CLAUDE-LEAN.md`).

| Role | Agent / model | Used for |
|---|---|---|
| Primary architect | agy · Gemini 4 Neon (xhigh) | Phase 0 research, Phase 1 architecture & contracts, eval-harness design |
| Primary implementation | agy · Orchestrator (Neon) | Phase 2 vertical slice, workflows, skills |
| Maintenance & execution | agy · Gemini 4 Hydrogen (high) | Tests, docs, templates, small well-specified fixes |
| Independent reviewer | Claude Opus 5.5 Thinking (via Claude Code) | Adversarial architecture/implementation audit — **gates only** |
| Coordinator | Muse (owner's personal agent) | Dispatch, verify deliverables, trigger gates, report to owner |

Do not churn models per small task. Switch only at meaningful milestones,
especially when an independent viewpoint is the point.

## Claude review gates (the ONLY planned Claude spend)

- **Gate R1 — after the Phase 2 vertical slice works end-to-end.**
  Input: the lean review packet (see `REVIEW-CLAUDE-LEAN.md`). Claude audits
  independently, without reading the implementing agent's self-assessment
  first.
- **Gate R2 — pre-release independent audit** (Phase 6): same protocol,
  wider diff.
- No other Claude sessions without the coordinator's explicit decision.
  Architecture self-review inside Phase 1 is done by Neon itself.

## Token discipline for Claude gates

- Claude receives a **packet**, not the repo: architecture summary, contracts,
  the diff/file list since the last gate, test & eval outputs, and the
  specific questions to answer. Target ≤ ~15k tokens of input context
  beyond Claude's own targeted file reads.
- Claude reads files on demand, in priority order, and stops when the
  verdict is supportable — breadth is not the goal, sharpness is.
- Output is terse and structured: findings P0–P3 with file evidence, impact,
  and the minimal correction. No essays, no restating the architecture.
- One Claude session per gate, single pass, fixes applied by agy
  (Hydrogen/Orchestrator), Claude re-checks only the fix diff if needed.

## Flow

Phase 0+1 (Neon) → Phase 2 slice (Orchestrator) → **Gate R1 (Claude)** →
fixes (agy) → Phase 3–5 (agy) → Phase 6 → **Gate R2 (Claude)** → release.

The coordinator verifies each phase's deliverables against `BRIEF.md`
acceptance criteria before dispatching the next phase.

## Mandatory CI Gate Criterion

A review gate may only PASS when GitHub Actions `ci` is green on the full OS × Python matrix for the exact reviewed commit; the run URL must be recorded in the verdict file.

## Amendment 2026-11-24 (owner decision, 22:28 JST)

Claude quota is nearly exhausted. From now on ALL review gates (R1 re-check
and R2) are performed by **Gemini 4 Carbon** via Antigravity instead of
Claude Opus, unless the owner says otherwise. To compensate for same-family
review, Carbon reviews are adversarial and repro-driven: the packet must
include the original findings and reproduction steps, and the reviewer must
re-execute the repros/tests rather than only reading the diff. The
coordinator independently re-runs the test suite and spot-checks P0 code
paths as a second verification layer. `docs/REVIEW-CLAUDE-LEAN.md` remains
the packet/output protocol (read "Claude" there as "the independent
reviewer").

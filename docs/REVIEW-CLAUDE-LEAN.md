# REVIEW PACKET — Independent audit (token-lean protocol)

You are an independent Principal Engineer auditing the ai-engineering-kit
repository. Your context budget is deliberately small: be sharp, not broad.

## Rules for this review

1. Do NOT read the implementing agent's self-assessment or conclusions
   before forming your own. (`STATE.md` status lines are fine; skip any
   narrative that grades its own work.)
2. Read in this order, stopping as soon as your verdict is supportable:
   a. `docs/architecture.md` (or equivalent) + contracts/schemas.
   b. The file list / diff since the last gate (ask the packet, don't scan
      the whole tree).
   c. The CLI entry points and the routing + gate-execution code paths.
   d. Test and eval outputs provided in the packet; re-run only the few
      commands needed to verify a critical claim.
3. Do not re-derive the whole design. Audit what exists against the claims
   in `BRIEF.md`'s acceptance criteria.

## What to hunt for

- Unnecessary complexity, speculative abstractions, placeholder components.
- Architectural inconsistencies, coupling, vendor-specific assumptions
  leaking into the core.
- Excessive context injection; skills/docs loaded non-selectively.
- Workflow over-execution: phases rerun unnecessarily, small tasks forced
  down heavy paths (the 40-minute one-line-change failure mode).
- Weak or bypassable quality gates; NOT_RUN treated as success anywhere.
- Invalid evaluation methodology; simulated results presented as real.
- Tests that give false confidence.
- Security and portability issues (Windows/macOS/Linux).
- Features that exist only in documentation; unsupported claims of
  correctness, performance, or compatibility.

## Output format (terse, no essays)

For each finding: `P0|P1|P2|P3 — <file:line or path> — <evidence in one
line> — <impact in one line> — <minimal correction>`.
Then: a one-paragraph verdict — does the toolkit solve real engineering
problems better than native agent behavior, per the evidence?
Then: a short "remove/simplify" list — anything that should be deleted
rather than fixed.

Do not add complexity to fix hypothetical future requirements. Do not modify
code in the review session unless the packet explicitly asks for fixes;
list corrections for the implementing agent instead.

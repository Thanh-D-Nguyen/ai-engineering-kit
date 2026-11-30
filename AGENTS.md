# AGENTS.md — ai-engineering-kit

Applies to every agent (Antigravity, Claude Code, Codex, Copilot) in this repo.

1. Read `BRIEF.md` and `STATE.md` before doing anything. Update `STATE.md`
   in the same commit as any milestone change.
2. Small, coherent commits on your working branch. Never push to unknown or
   unrelated remotes. Never commit credentials or proprietary material.
3. Evidence first: never claim a test, integration, or benchmark succeeded
   unless you ran it and recorded the output. Use the verification states
   PASS / FAIL / PARTIAL / NOT_RUN / NOT_APPLICABLE — NOT_RUN is never success.
4. Minimal necessary change. No speculative abstractions, no placeholder
   components, no directory scaffolding without a working flow behind it.
5. Deterministic checks before LLM judgment. Prefer Python, Markdown, YAML,
   JSON Schema, Git — cross-platform (Windows/macOS/Linux).
6. Protect existing project files: detect conflicts, never silently overwrite
   user configuration.
7. Roles and review gates are defined in `docs/ORCHESTRATION.md`. Claude
   review time is scarce: do not request it outside the defined gates, and
   prepare review inputs exactly as `docs/REVIEW-CLAUDE-LEAN.md` specifies.

# ADR-0003: Progressive Context Disclosure via Agent Skills and Filesystem + Git Default Provider

- **Status:** Accepted
- **Date:** 2026-11-24

## Context
Context engineering research (Anthropic, Manus) and verified Antigravity runtime limits (24 KB per rule file, 20k-token aggregate rules budget) demonstrate that front-loading instructions, specs, or MCP tool schemas degrades agent accuracy ("context rot") and wastes tokens.

## Decision
1. **Adopt Agent Skills (`agentskills.io`, Apache-2.0)** as AEK's canonical skill format (`SKILL.md` with standard YAML frontmatter `name`, `description`, optional `license`/`metadata`). Only skill names and descriptions appear at session start; bodies load strictly on activation.
2. **Adopt `AGENTS.md` (AAIF, MIT)** with a strict **≤1,500-byte** AEK managed section (`<!-- aek:begin -->` … `<!-- aek:end -->`) that provides only orientation, active profile, and verification guardrails.
3. **Filesystem + Git Default Context Provider:** `aek plan` discovers candidate files via `git status`, `git diff`, explicit `--files`, sibling tests, and top-level manifests, outputting a bounded list of **file pointers** (`path`, `reason`, `size_bytes`, default ≤12) — never auto-inlining file contents.
4. **Extension Point Only for External Providers:** Define a minimal 1-method Python `Protocol` (`ContextProvider`) called directly against `GitFilesystemContextProvider` — no provider registry, no dynamic plugin loader, and **zero** MCP servers, vector databases, or embeddings in MVP.

## Consequences
- Minimal always-on context footprint (<400 tokens) preserves KV-cache stability and model attention.
- Zero external infrastructure needed to adopt AEK on any Git repository.
- Skills are natively portable across Antigravity, Claude Code, Codex CLI, and GitHub Copilot.

## Alternatives Rejected
- **Always-on rule injection of workflows/checklists:** Directly causes context rot and breaches Antigravity's aggregate rules budget on larger repos.
- **Mandatory MCP server for AEK tools:** Injects tool schemas into every session even on trivial tasks and adds daemon/process failure modes.
- **Bundled Tree-sitter/vector index in MVP:** High binary/build complexity across platforms without proven MVP benefit over Git + filesystem pointers.

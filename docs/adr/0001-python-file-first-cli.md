# ADR-0001: Local Python 3.11+ File-First CLI Architecture

- **Status:** Accepted
- **Date:** 2026-11-24

## Context
AEK must work cross-platform (Windows, macOS, Linux), adopt cleanly into existing repos across any tech stack, and avoid becoming a heavyweight runtime, daemon, or workflow DSL. Phase 0 research showed dual-runtime toolkits (Node + Python) increase adoption friction, and custom agent runtimes compete with rather than improve existing agents.

## Decision
Implement AEK as a single installable **Python 3.11+ CLI (`aek`)** backed strictly by plain files (`YAML`, `JSON`, `Markdown`, `JSON Schema`, `Git`):
- Minimal dependencies: Python stdlib (`argparse`, `hashlib`, `pathlib`, `subprocess`, `json`) + `PyYAML` + `jsonschema`.
- Synchronous local execution only: no background daemon, no database, no message broker, no custom agent runtime, and no workflow DSL.
- Conceptual separation of Engineering Harness (`core/`), Quality Harness (`quality/`), Agent Adapters (`adapters/`), and Eval Harness (`eval/`) as clean modules inside one package.

## Consequences
- Sub-50ms CLI startup suitable for interactive use and optional agent lifecycle hooks.
- Every state artifact is Git-friendly, human-inspectable, and schema-validated.
- Post-MVP needs (e.g., external issue trackers or MCP context) must plug in via explicit optional boundaries without introducing core runtime dependencies.

## Alternatives Rejected
- **TypeScript/Node CLI:** Adds Node version friction in Python/Go/Rust/systems repos and conflicts with `BRIEF.md`/`AGENTS.md` preference for Python.
- **Standalone agent runtime (SWE-agent / OpenHands model):** Violates AEK's core mission to improve *existing* agents (Antigravity, Claude Code, Codex, Copilot).
- **SQLite state store:** Unnecessary complexity and merge friction compared to per-task JSON files.

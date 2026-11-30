# ADR-0005: Canonical Config Projection and Antigravity-First Zero-Copy Adapters

- **Status:** Accepted
- **Date:** 2026-11-24

## Context
Phase 0 research confirmed that while Antigravity, Claude Code, Codex CLI, and GitHub Copilot all support `AGENTS.md` (or equivalent) and `SKILL.md`, their discovery paths and hook JSON schemas diverge incompatibly (e.g., Antigravity `.agents/hooks.json` uses top-level named hook keys and camelCase protojson payloads, unlike Claude Code's nested `"hooks"` schema). Furthermore, `BRIEF.md` requires adopting AEK without copying the whole toolkit into target repos, preserving existing user configs, and verifying Antigravity first by real usage.

## Decision
1. **Single Canonical Source:** Target repos store vendor-independent config in `.aek/project.yaml`. Native agent configs are generated projections produced by `aek sync`.
2. **Antigravity Primary Adapter (`antigravity`):**
   - Injects only a delimited ≤1.5 KB managed block into `AGENTS.md` (`<!-- aek:begin -->` … `<!-- aek:end -->`), preserving all user text outside markers and failing cleanly on malformed markers.
   - Stages AEK's 3 bundled workflow skills into a stable home-relative directory (`~/.aek/skills/`) and merges one AEK entry (`{"path": "~/.aek/skills", "include_only": [...]}`) into `.agents/skills.json` — leveraging Antigravity's verified home-relative `skills.json` resolution so **zero toolkit files are copied into the target repo** and configs stay portable across macOS/Linux/Windows.
   - **Defer `.agents/hooks.json` out of MVP:** A synchronous `Stop` hook fires on every conversation turn (including non-AEK Q&A) and risks coupling vendor hook payloads to the core CLI. Hooks will be added only if Phase 4 A/B evals demonstrate agents skip `aek verify` without one, isolated strictly inside `adapters/antigravity.py`.
3. **Generic Fallback (`generic`):** Manages only the delimited `AGENTS.md` block and reports skills/hooks as `unsupported`.
4. **Honest Verification Tagging:** Every adapter declares an explicit `CapabilityMatrix` and `verification_status` (`VERIFIED` | `UNVERIFIED`). Claude Code, Codex, and Copilot adapters are excluded from `project.schema.json` v1.0 until implemented in Phase 3+ and remain explicitly `UNVERIFIED` until tested in real sessions.
5. **Clean Removal:** `aek sync --remove` removes only AEK-managed blocks/entries without touching user content.

## Consequences
- Zero-copy, VCS-portable Antigravity adoption verified directly against Antigravity's documented customization contracts.
- Prevents cross-agent hook schema corruption.
- Trade-off: Team members using `.agents/skills.json` with `"~/.aek/skills"` must run `aek sync` once on their machine (or have `aek` installed) so `~/.aek/skills` exists; `aek doctor` explicitly checks and diagnoses missing `~/.aek/skills`.

## Alternatives Rejected
- **Copying AEK skill directories into target repos by default:** Violates the zero-copy adoption criterion and creates upgrade drift across repos.
- **Hardcoding absolute Python virtualenv paths in `.agents/skills.json`:** Breaks portability across developer machines and OSes.
- **Shipping unverified Claude/Codex/Copilot hook generators in Phase 2:** Violates the *never claim an unverified integration* rule.

## Amendment (Gate R1 — 2026-11-24): Workspace-Local Gitignored Skill Staging

### Context
Live `agy` CLI verification during Phase 2 (`PHASE-02-REPORT.md`) and Gate R1 (`docs/reviews/R1-CLAUDE-REVIEW.md`) proved that Antigravity enforces workspace containment on `.agents/skills.json`: external paths (`~/.aek/skills`, `/Users/.../.aek/skills`, and symlinks outside the workspace root) returned `NONE` in `Available skills`, whereas workspace-relative paths loaded cleanly with `include_only`. Furthermore, sharing one global `~/.aek/skills` directory across repositories caused version skew when repos pinned different AEK versions.

### Decision
1. **Stage skills into gitignored workspace-local `.aek/skills/`:** `AntigravityAdapter` stages the selected workflow skills into `<repo>/.aek/skills/<name>/SKILL.md` and writes `{"path": ".aek/skills", "include_only": [...]}` into `.agents/skills.json`.
2. **Always gitignore `skills/`:** `ensure_aek_gitignore()` always ensures `skills/` is listed in `.aek/.gitignore` (even when `commit_evidence: true`) so staged skills remain uncommitted and zero toolkit files enter VCS.
3. **Honest `doctor` & capability status:** `AntigravityAdapter.capabilities()` and `aek doctor` report skills as `warn` / `UNVERIFIED` until a live `agy` load check passes against `.aek/skills/`.

### Consequences
- Workspace-relative `.agents/skills.json` paths are portable across OSes, isolated per repository (eliminating multi-repo version skew), and keep VCS clean via `.aek/.gitignore`.
- `aek sync --remove` removes both the `.aek/skills` entry from `.agents/skills.json` and the staged `.aek/skills/` directory.
- **Live `agy` verification (2026-11-24):** Verified in an isolated git repo with `agy --mode plan --print-timeout 90s`:
  - With all 3 bundled skills (`include_only: ["aek-feature", "aek-bugfix", "aek-reverse-engineering"]`), `agy` listed `aek-bugfix, aek-feature, aek-reverse-engineering` and read the `aek-bugfix` description from gitignored `.aek/skills/aek-bugfix/SKILL.md`.
  - With `skills: ["aek-feature"]`, `agy` listed only `aek-feature`.

# Phase 0 Research — AI Engineering Kit (AEK)

> Evidence baseline verified on **2026-11-24** against official GitHub repositories, releases, licenses, specifications, and local Antigravity builtin customization documentation. Every decision below separates what AEK should **Adopt**, **Adapt**, **Integrate**, or **Reject**.

---

## 1. Decision Summary Matrix

| Subject | Version / Snapshot (2026-11) | License | Decision | Primary Value / Risk for AEK |
|---|---|---|---|---|
| **Agent Skills** (`agentskills/agentskills`) | Spec `docs/specification.mdx` | Apache-2.0 | **ADOPT** | Universal progressive-disclosure skill format (`SKILL.md`) across Antigravity, Claude Code, Codex, Copilot. |
| **AGENTS.md** (`agentsmd/agents.md`) | AAIF / Linux Foundation | MIT | **ADOPT** | Vendor-neutral baseline rule surface; must be managed via conflict-safe sections, never clobbered. |
| **Model Context Protocol** (`modelcontextprotocol`) | Spec `2026-07-28` | MIT → Apache-2.0 (docs CC-BY-4.0) | **INTEGRATE (optional)** | Standard external tool/context extension point. **Not** required in MVP; MCP tool schemas bloat context. |
| **GitHub Spec Kit** (`github/spec-kit`) | `v1.4.4` (2026-11-23) | MIT | **ADAPT (narrowly)** | Good constitution/preset/local-override concepts; **reject** 17-primitive catalog/bundle/overlay sprawl and heavy default SDD ceremony. |
| **OpenSpec** (`Fission-AI/OpenSpec`) | `v2.1.1` (2026-11-19) | MIT | **ADAPT** | Strong brownfield pattern: isolated per-task change folders + delta specs vs. living specs. Lacks deterministic gates & evals. |
| **BMAD Method** (`bmad-code-org/BMAD-METHOD`) | `v6.12.4` / `v7` alpha (2026-11) | MIT | **ADAPT (narrowly) / REJECT personas** | Right-sized loop validation (even BMAD abandoned mandatory waterfall in v6/v7). **Reject** heavy multi-persona theater & dual Node+Python runtime. |
| **Superpowers** (`obra/superpowers`) | `v7.0.2` (2026-11-03) | MIT | **ADAPT** | Strong composable discipline skills (`verification-before-completion`, `systematic-debugging`) and cross-agent plugin packaging. Lacks deterministic gates, governance profiles, invalidation, and A/B evals. |
| **Aider** (`Aider-AI/aider`) | Active (2026-05) | Apache-2.0 | **ADAPT concepts / REJECT runtime** | Git-centric safety and lean structural context. AEK is not a coding agent runtime; do not require Tree-sitter in MVP. |
| **SWE-agent / OpenHands** | Active (2026-11) | MIT | **ADAPT eval isolation / REJECT runtime** | Useful isolated-sandbox evaluation ideas; AEK sits *above* existing coding agents, never replaces them. |
| **Cline / Roo Code** | Active | Apache-2.0 | **ADAPT mode separation / REJECT IDE lock-in** | Read-only analysis vs. mutating execution separation is valuable; per-action click-approval UI does not generalize. |

---

## 2. Detailed Framework & Standard Analysis

### 2.1 Open Standards

#### Agent Skills (`agentskills/agentskills`)
- **Source:** [github.com/agentskills/agentskills](https://github.com/agentskills/agentskills), [agentskills.io](https://agentskills.io) (Apache-2.0).
- **Problem solved:** Portable packaging of procedural agent knowledge without flooding system prompts.
- **Architectural approach:** Directory per skill (`<skill-name>/SKILL.md` + optional `scripts/`, `references/`, `assets/`). Required YAML frontmatter: `name` (≤64 chars, lowercase hyphenated, matches directory) and `description` (≤1024 chars, states what and when). Optional fields: `license`, `compatibility`, `metadata` (string map), `allowed-tools` (experimental). Three-stage progressive disclosure: (1) startup catalog (`name` + `description`, ~50–100 tokens/skill), (2) full `SKILL.md` on activation, (3) on-demand `references/` and `scripts/`.
- **Strengths:** Natively supported by Antigravity, Claude Code, Codex CLI, and GitHub Copilot. Directly enforces AEK's Context Engineering principle.
- **Limitations:** Activation relies on model judgment over `description`; no built-in deterministic verification or profile-aware gating.
- **Decision:** **ADOPT** as AEK's canonical skill format. Add AEK-specific structured metadata only inside the spec-compliant `metadata:` map or a separate canonical registry so every AEK skill remains 100% valid vanilla Agent Skills.
- **Measurable value:** Zero vendor lock-in for skills; ~10x–30x lower startup context overhead compared to eager rule injection.

#### AGENTS.md (`agentsmd/agents.md`)
- **Source:** [github.com/agentsmd/agents.md](https://github.com/agentsmd/agents.md), [agents.md](https://agents.md) (MIT; stewarded by Linux Foundation's Agentic AI Foundation / AAIF).
- **Problem solved:** Fragmented per-tool project instruction files (`.cursorrules`, `CLAUDE.md`, `GEMINI.md`, etc.).
- **Architectural approach:** Plain Markdown placed at repo root or nested directories, discovered hierarchically by agents. No mandatory frontmatter or tooling.
- **Strengths:** Universally understood across Antigravity, Codex CLI, GitHub Copilot, and fallback for Claude Code; zero runtime dependencies.
- **Limitations:** Always-on when in active directory ancestry — bloats context if overloaded. Advisory only (no deterministic enforcement).
- **Decision:** **ADOPT** as the portable always-on entry point, kept strictly concise (pointer to `.aek/` + routing discipline + non-negotiable guardrails) and updated only via clearly delimited managed markers to preserve existing user content.
- **Measurable value:** Immediate cross-agent interoperability with near-zero context tax (target ≤1–2 KB for the AEK managed block, well below Antigravity's 24 KB/file and 20k-token aggregate rule budgets).

#### Model Context Protocol (`modelcontextprotocol/modelcontextprotocol`)
- **Source:** [github.com/modelcontextprotocol/modelcontextprotocol](https://github.com/modelcontextprotocol/modelcontextprotocol), [modelcontextprotocol.io](https://modelcontextprotocol.io) (Spec `2026-07-28`; transitioning MIT → Apache-2.0, docs CC-BY-4.0).
- **Problem solved:** Standardized Host–Client–Server JSON-RPC interface exposing external **Resources**, **Tools**, and **Prompts** over Stdio or Streamable HTTP (legacy HTTP+SSE deprecated/unsupported in Antigravity).
- **Strengths:** Clean protocol boundary for external systems (issue trackers, code graphs, KBs).
- **Limitations:** Every attached MCP server injects its tool schemas into the system prompt at startup (confirmed in Antigravity `mcp_config.json` docs), directly competing for context budget and attention. Adds runtime process/network operational complexity.
- **Decision:** **INTEGRATE as an optional Context Provider extension point only — NOT required in MVP.** Filesystem + Git cover 100% of MVP context discovery without extra daemons or tool-schema bloat.
- **Measurable value:** Avoids mandatory infrastructure and preserves context budget for actual code and diffs.

---

### 2.2 AI Engineering & Spec-Driven Frameworks

#### GitHub Spec Kit (`github/spec-kit`)
- **Source:** [github.com/github/spec-kit](https://github.com/github/spec-kit) (`v1.4.4`, 2026-11-23, MIT, Python 3.11+ / `uv`).
- **Problem solved:** Replaces ad-hoc "vibe coding" with structured specification-driven workflows, project constitutions, and reusable process templates.
- **Architectural approach:** CLI (`specify`) scaffolding `.specify/` (`constitution.md`, templates) and `specs/<feature>/` (`spec.md`, `plan.md`, `research.md`, `data-model.md`, `tasks.md`). By v1.4, expanded into a 17-primitive platform: Core SDD, bundled extensions (bug fixing, idea assessment), presets (org/regulatory standards), project-local overrides, workflows, workflow overlays, custom workflow steps, bundles, and public/private/air-gapped catalogs.
- **Strengths:** Strong project-constitution concept; clean layering idea (presets + project-local overrides); Python CLI portability; MIT license.
- **Limitations:** Classic **framework sprawl** (17 overlapping extension concepts); heavy multi-artifact ceremony (`constitution` → `specify` → `clarify` → `plan` → `analyze` → `tasks` → `implement`) criticized by Thoughtworks/Scott Logic for imposing up to 5–9x time overhead on small or exploratory changes; no deterministic artifact-hash invalidation engine; no built-in quality-gate evidence schema (`PASS`/`FAIL`/`PARTIAL`/`NOT_RUN`/`NOT_APPLICABLE`); no comparative A/B eval harness proving gains over bare agents.
- **Decision:** **ADAPT (narrowly).** Borrow layered precedence (defaults → profile → project overrides) and concise project invariants; **reject** catalog/bundle/overlay sprawl and mandatory full-spec pipelines for small changes.
- **Measurable value:** Keeps AEK's core small while preventing the 40-minute one-line-change failure mode.

#### OpenSpec (`Fission-AI/OpenSpec`)
- **Source:** [github.com/Fission-AI/OpenSpec](https://github.com/Fission-AI/OpenSpec) (`v2.1.1`, 2026-11-19, MIT, TypeScript/Node).
- **Problem solved:** Lightweight spec-driven workflow tailored for **brownfield** codebases and concurrent feature work without monolithic PRDs.
- **Architectural approach:** Separates living system specs (`openspec/specs/<domain>/spec.md`) from isolated ephemeral change folders (`openspec/changes/<change-name>/` with `proposal.md`, delta `specs/`, `design.md`, `tasks.md`), archived back into living specs on completion. Distributed as Agent Skills / slash commands across 30+ agents.
- **Strengths:** Brownfield-first; isolated per-task workspace prevents spec collisions across concurrent branches/agents; fluid, low-ceremony artifacts.
- **Limitations:** Node/npm dependency; still assumes every change warrants a proposal/spec/design/tasks sequence (lacks a true zero-ceremony FAST PATH for 1-file fixes); no risk-based governance profiles; no deterministic quality-gate runner or evidence receipts; no A/B eval harness.
- **Decision:** **ADAPT.** Adopt isolated per-task state directories (`.aek/tasks/<task-id>/`) for STANDARD/DEEP tasks and delta-focused change summaries; **reject** requiring spec artifacts for FAST PATH tasks and reject Node runtime dependency.
- **Measurable value:** Enables brownfield adoption, concurrent worktree safety, and clean resumability without polluting the target repo.

#### BMAD Method (`bmad-code-org/BMAD-METHOD`)
- **Source:** [github.com/bmad-code-org/BMAD-METHOD](https://github.com/bmad-code-org/BMAD-METHOD) (`v6.12.4` stable / `v7` preview alpha, 2026-11, MIT, Node + Python/`uv`).
- **Problem solved:** Full-lifecycle agile AI-driven development covering product discovery, architecture, UX, dev, QA, and legacy onboarding.
- **Architectural approach:** Historically heavyweight multi-persona agile simulation (PO, BA, Architect, Dev, QA). Crucially, v6/v7 pivoted to modular Agent Skills (`skills/core-tools`, `skills/method`, `skills/toolsmith` with `bmad-eval`) and an explicit right-sized delivery loop (`Clarify → Plan → Build & verify → Learn & adjust`) allowing small changes to go straight to build.
- **Strengths:** Validates the industry convergence toward right-sized workflows and Agent Skills distribution; recognizes brownfield ("existing codebase") discovery as a first-class need.
- **Limitations:** Heavy persona proliferation and large skill bundles; dual Node + Python toolchain (`npx skills` + `uv`); governance is entangled with role personas rather than declarative project profiles; limited deterministic verification/invalidation engine.
- **Decision:** **ADAPT (narrowly) / REJECT multi-persona theater.** Keep right-sized entry points and brownfield reverse-engineering as an MVP workflow; **reject** persona role-play and dual-runtime installation.
- **Measurable value:** Cuts prompt bloat and cognitive overhead while preserving brownfield engineering rigor.

#### Superpowers (`obra/superpowers`)
- **Source:** [github.com/obra/superpowers](https://github.com/obra/superpowers) (`v7.0.2`, 2026-11-03, MIT, 15 skills).
- **Problem solved:** Enforces disciplined software engineering habits (brainstorming, planning, worktrees, strict TDD, systematic debugging, verification before completion) across ~16 coding agents.
- **Architectural approach:** Pure file-based `SKILL.md` suite (15 skills) plus thin native plugin manifests (`.antigravity-plugin/plugin.json`, `.claude-plugin`, `.codex-plugin`, etc.) and a `SessionStart` hook injecting `using-superpowers` bootstrap guidance.
- **Strengths:** Exceptionally high signal-to-noise behavioral skills (especially `systematic-debugging` and `verification-before-completion`); clean cross-agent plugin packaging; permissive MIT license.
- **Limitations:** Purely advisory/behavioral enforcement (relies on LLM obedience rather than deterministic checks emitting machine-readable evidence); opinionated one-size-fits-all process (mandatory brainstorming/plan/strict-TDD triggers can over-process simple fixes or clash with regulated/enterprise gates); no project profiles separating governance from workflows; no change-impact / dependency invalidation; no controlled A/B eval harness proving net improvement.
- **Decision:** **ADAPT.** Draw directly on its behavioral discipline (evidence before completion claims, root-cause-first debugging) and thin native-adapter packaging, while adding the deterministic Quality Harness, risk-based routing, governance profiles, and Eval Harness that Superpowers lacks. (If any skill text is ever reused directly, comply with MIT attribution; MVP writes lean, AEK-native skills tailored to our contracts.)
- **Measurable value:** Combines proven behavioral discipline with verifiable deterministic gates and right-sized execution.

---

### 2.3 Existing AI Coding Harnesses

- **Aider** ([Aider-AI/aider](https://github.com/Aider-AI/aider), Apache-2.0): Terminal Python agent using Tree-sitter + PageRank repo maps and tight Git commits. **ADAPT** Git-grounded diff/impact awareness and compact structural context; **REJECT** building an agent runtime or requiring Tree-sitter compilation in MVP (filesystem + Git suffice).
- **SWE-agent** ([SWE-agent/SWE-agent](https://github.com/SWE-agent/SWE-agent), MIT) & **OpenHands** ([OpenHands/OpenHands](https://github.com/OpenHands/OpenHands), MIT): Autonomous runtimes with restricted Agent-Computer Interfaces (windowed file viewers) or Dockerized CodeAct loops. **REJECT as runtimes** (AEK equips existing agents, never replaces them); **ADAPT** isolated Git-snapshot fixtures and clean transcript-vs-outcome separation for the Phase 4 Eval Harness.
- **Cline / Roo Code** (Apache-2.0): IDE extensions introducing Plan/Act separation and read-only Architect vs. mutating Code modes. **ADAPT** clear separation between read-only discovery/reverse-engineering phases and mutating implementation phases; **REJECT** IDE coupling and manual per-tool approval fatigue.

---

### 2.4 Context Engineering, SDD Critiques, and Evaluation Methodology

1. **Context Engineering & Progressive Disclosure**
   - *Anthropic — "Effective context engineering for AI agents"* ([anthropic.com/engineering/effective-context-engineering-for-ai-agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)): Context is a finite attention budget subject to **context rot**. Optimal performance comes from the *smallest set of high-signal tokens*, just-in-time retrieval via file paths/identifiers, structured persistent notes, and isolating noisy sub-tasks.
   - *Manus — "Context Engineering for AI Agents"* ([manus.im](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus)): Keep prompt prefixes stable (KV-cache friendly), treat external workspace state as structured memory, and avoid mutating mid-context history.
   - *Antigravity Runtime Budgets* (verified in builtin `agy-customizations/docs/rules.md`): Each rule file (`AGENTS.md`/`GEMINI.md`) is hard-capped at **24,000 bytes**; aggregate always-on rules share a **20,000-token** budget before over-budget rules are demoted to file pointers; skills load only `name` + `description` at startup.
   - **Implication for AEK:** Never dump docs, specs, or full skill bodies into always-on rules. Keep the managed `AGENTS.md` block tiny (≤1.5 KB), emit concise file-pointer context manifests per task, and rely on `SKILL.md` progressive disclosure.

2. **Spec-Driven Development Critique & Harness Engineering**
   - *Thoughtworks / Birgitta Boeckeler — "Understanding Spec-Driven-Development"* ([martinfowler.com/articles/exploring-gen-ai/](https://martinfowler.com/articles/exploring-gen-ai/)): Distinguishes *spec-first*, *spec-anchored*, and *spec-as-source*, and warns of the **overhead trap** (heavy upfront SDD inflating small tasks 5–9x and creating spec-drift fatigue). Emphasizes **Harness Engineering**: a spec only states intent; deterministic automated tests, linters, type checks, and fitness functions prove the outcome.
   - **Implication for AEK:** Match process weight strictly to task complexity + risk (FAST / STANDARD / DEEP) and pair lightweight artifacts with deterministic verification gates.

3. **Evaluation-Driven Development & Agent Benchmarking**
   - *Anthropic — "Demystifying evals for AI agents"* ([anthropic.com/engineering/demystifying-evals-for-ai-agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)) & *SWE-bench* ([github.com/SWE-bench/SWE-bench](https://github.com/SWE-bench/SWE-bench), MIT):
     - Harness design alone shifted Terminal-Bench accuracy by up to **29.9%** with the exact same underlying model — proving harness quality is empirically measurable and that A/B comparisons *must* hold model, version, reasoning setting, tools, repo snapshot, and budget constant.
     - Always separate **Transcript** (agent claims) from **Outcome** (actual filesystem/Git/test state).
     - Prefer deterministic code graders first, calibrated LLM graders second, and human spot-checks to catch drift.
     - Distinguish **Capability evals** (hard tasks for hill-climbing) from **Regression evals** (near-100% guardrails) and run repeated trials (`pass@k` / `pass^k`) to control stochastic variance.
   - **Implication for AEK:** Eval Harness must run paired A/B trials (bare native agent vs. same agent + AEK) on pinned Git snapshots, grade outcomes deterministically, log full cost/time/token/intervention telemetry, and prohibit claiming improvement without comparative data.

---

## 3. Agent Customization Mechanisms (Adapter Landscape)

Verified against primary documentation: Antigravity builtin `agy-customizations` docs (local, authoritative), Anthropic Claude Code docs (`code.claude.com`), OpenAI Codex CLI docs (`developers.openai.com`), and GitHub Copilot docs (`docs.github.com`).

| Capability | Antigravity (Primary — **VERIFIED DOCS**) | Claude Code | OpenAI Codex CLI | GitHub Copilot |
|---|---|---|---|---|
| **Always-on Project Rules** | `AGENTS.md`, `GEMINI.md` (hierarchical up to repo root; 24 KB/file, 20k-token aggregate) | `CLAUDE.md` (root always-on; subdir on-demand), `.claude/rules/*.md` (path-scoped) | `AGENTS.md` (hierarchical + `~/.codex/AGENTS.md`) | `.github/copilot-instructions.md`, `.github/instructions/*.instructions.md`, `AGENTS.md` |
| **Agent Skills (`SKILL.md`)** | `.agents/skills/<name>/SKILL.md` + `.agents/skills.json` (`entries`/`inherits`/`include_only`/`exclude`) | `.claude/skills/<name>/SKILL.md` (auto or `/name`) | `.agents/skills/<name>/SKILL.md` (`$name` or auto) | `.github/skills/<name>/SKILL.md` |
| **Plugin Packaging** | `.agents/plugins/<name>/plugin.json` or `.antigravity-plugin/plugin.json` (`hooks.json` MUST be at plugin root) | `.claude-plugin/plugin.json` | `.codex-plugin/` (emerging) | `.github/agents/*.agent.md` (custom personas, not full plugins) |
| **Lifecycle Hooks** | `.agents/hooks.json` (`SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`, `Stop`); camelCase JSON stdin/stdout; top-level map keyed by hook name | `.claude/settings.json` (`SessionStart`, `SessionEnd`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop`); nested `hooks` schema; exit-code / JSON control | `.codex/config.toml` / `hooks.json` (feature-flagged) | `.github/hooks/*.json` |
| **MCP Config** | `~/.gemini/config/mcp_config.json` or plugin `mcp_config.json` (Stdio, Streamable HTTP) | `.mcp.json` / settings | `config.toml` MCP entries | Repo/IDE MCP config |
| **External Skill Ref Without Copy** | **Native** via `.agents/skills.json` (`entries` + `include_only`/`exclude`) | Plugin install or symlink/copy | Symlink / global `~/.codex/skills` | Repo `.github/skills/` |

### Critical Interoperability Findings
1. **Universal Convergence:** All four agents converge on **`AGENTS.md`** (or direct equivalent) and **`SKILL.md` (Agent Skills)**. Antigravity and Codex CLI even share `.agents/skills/`!
2. **Sharp Divergence on Hooks:** Hook JSON schemas are **incompatible** across agents (e.g., Antigravity requires top-level named hook keys with flat `SessionStart` arrays and camelCase protojson payloads, whereas Claude Code nests under `"hooks": { "SessionStart": [{ "matcher": ..., "hooks": [...] }] }`). Adapters must never copy hook JSON blindly across agents.
3. **Antigravity Zero-Copy Superpower:** `.agents/skills.json` natively supports pointing at an installed/shared AEK skills directory with `include_only` / `exclude` filters — letting a project adopt AEK skills cleanly without copying the toolkit into Git! (For portability across team machines where AEK is installed in a Python venv, `aek sync` can also write/refresh only the selected thin skill files or maintain `.agents/skills.json` cleanly — evaluated in ADR-0005.)

---

## 4. Synthesis: Ecosystem Gaps That Justify AEK

No existing open-source toolkit combines the four capabilities required by AEK's North Star:
1. **Risk-Adaptive Execution + Incremental Invalidation:** Existing SDD tools either impose heavyweight upfront ceremony (Spec Kit, legacy BMAD) or require spec artifacts for every task (OpenSpec), and none track input/artifact content hashes to avoid rerunning unaffected verification phases after localized edits.
2. **Deterministic-First Quality Harness with Explicit Evidence States:** Behavioral skill packs (Superpowers) rely on LLM compliance rather than a deterministic runner that executes configured checks, prevents `NOT_RUN` from passing as `PASS`, and emits machine-readable evidence receipts.
3. **Profile-Driven Governance Decoupled from Workflows:** None cleanly separate risk/governance policy (`rapid` vs. `standard` vs. `regulated`) from workflow definitions without duplicating workflows or spawning multi-persona bureaucracy.
4. **Built-in Controlled A/B Eval Harness:** No mainstream AI engineering kit ships a reproducible A/B harness that proves (or disproves) whether the kit beats the same bare native agent on correctness, regressions, time, and token cost.

# Product Definition — AI Engineering Kit (AEK)

> Grounded in `BRIEF.md` and Phase 0 research (`docs/research.md`). Defines product boundaries, explicit non-goals, falsifiable success criteria, and a tight MVP scope.

---

## 1. Product Purpose & Positioning

**AI Engineering Kit (AEK)** is an open, reusable, agent-agnostic engineering toolkit that makes existing AI coding agents execute real software engineering tasks **more reliably, efficiently, and consistently than the same bare agent** — and verifies that claim empirically.

AEK consists of **three conceptually separate systems** sharing one lightweight, file-first substrate (Python CLI + YAML/JSON configs + JSON Schemas + portable Markdown skills):

| System | Core Question | Primary Mechanism |
|---|---|---|
| **Engineering Harness** | *How should the agent execute this task?* | Risk-adaptive routing (`FAST`/`STANDARD`/`DEEP`), selective skill & context disclosure, resumable task state, hash-based change-impact invalidation. |
| **Quality Harness** | *Is the resulting change actually correct?* | Deterministic-first verification gates (tests, lint, typecheck, schema, security), structured semantic review criteria, explicit human decision gates, machine-readable evidence reports (`PASS`/`FAIL`/`PARTIAL`/`NOT_RUN`/`NOT_APPLICABLE`). |
| **Eval Harness** | *Does AEK measurably beat the bare native agent?* | Controlled A/B benchmark runner on pinned Git fixtures comparing bare agent vs. agent + AEK under identical model, version, tools, and budgets. |

---

## 2. Target Users & Adoption Principles

1. **Solo / Rapid Builders (`rapid` profile):** Need minimal friction, fast-path bugfixes/features, and zero process bloat on small edits, while retaining automatic verification before declaring completion.
2. **Engineering Teams (`standard` profile):** Need consistent workflows across heterogeneous stacks/repos, brownfield onboarding, safe adoption alongside existing `AGENTS.md`/`CLAUDE.md`/CI configs, and resumable multi-step tasks.
3. **High-Assurance / Regulated Teams (`regulated` profile):** Need stricter deterministic gates, mandatory human sign-off on security/schema/business-rule changes, and auditable machine-readable evidence receipts — configured purely via profile policy without duplicating workflows.

**Non-negotiable adoption guarantees:**
- **Zero-copy adoption:** Target repos hold only thin canonical config (`.aek/project.yaml`), ephemeral/resumable task state (`.aek/state/` or gitignored local state as configured), and minimal generated agent adapter projections — never a copy of the AEK codebase or unused skills.
- **Conflict-safe ownership:** `aek init` and `aek sync` detect existing user files (`AGENTS.md`, `.agents/skills.json`, `CLAUDE.md`, etc.), preserve all user content via delimited managed blocks or clean merge/abort policies, and never silently overwrite user configuration.
- **Reversible lifecycle:** Install, upgrade (`aek sync`), and clean removal (`aek sync --remove` plus optional `rm -rf .aek` and `pip uninstall aek`) leave the user's pre-existing repo configuration intact.

---

## 3. Product Boundaries & Explicit Non-Goals

AEK is **NOT**:
1. **Not an AI coding agent or runtime.** AEK does not host an LLM loop, tool-execution runtime, or chat UI. It equips existing agents (Antigravity first; Claude Code, Codex CLI, GitHub Copilot, generic `AGENTS.md` next).
2. **Not a distributed workflow engine or BPMN orchestrator.** No background daemons, job queues, message brokers, or multi-node schedulers. Everything executes synchronously via a local Python CLI and plain files in Git.
3. **Not a complex workflow DSL.** Workflows are small declarative definitions + portable `SKILL.md` procedures — never a Turing-complete scripting language.
4. **Not a mandatory RAG / vector database / MCP server stack.** Filesystem + Git are the default context providers. External knowledge bases, MCP servers, code graphs, and semantic retrieval are documented extension points only — never prerequisites.
5. **Not a rigid SDLC or persona-theater framework.** No mandatory multi-page PRDs for small fixes, no simulated Scrum ceremonies, and no multi-persona role-play bloat.
6. **Not a web dashboard or SaaS platform (in MVP).** CLI output + structured JSON/Markdown artifacts only.
7. **Not an unverified integration catalog.** Adapters and capabilities not exercised in real runs are explicitly tagged `UNVERIFIED` or `UNSUPPORTED` — never marketed as working.

---

## 4. Success Criteria (North Star & Falsifiable Thresholds)

AEK succeeds **only** if comparative evaluation proves it beats native agent behavior. File count, skill count, and unit-test count are not measures of success.

### 4.1 Comparative Engineering Outcomes (Eval Harness — Phase 4+)
Measured in paired A/B runs (same model, version, reasoning effort, toolset, repo snapshot, and budget; ≥3 repeated trials per task where stochasticity matters):
- **Task Completion & Correctness:** AEK-equipped agent achieves higher or equal deterministic acceptance pass rate than bare native agent, with measurably higher **first-pass success** on multi-file/brownfield tasks.
- **Regression Rate:** Lower or equal regressions on existing test suites.
- **Fast-Path Efficiency Guardrail:** On localized, low-risk tasks (`FAST` path), AEK adds **≤15% wall-clock/token overhead** relative to the bare agent (eliminating the 40-minute one-line-change failure mode).
- **Zero Unsupported Claims:** `0` instances where a task is marked verified while a required gate is `FAIL`, `PARTIAL`, or `NOT_RUN`.
- **Context Efficiency:** Startup always-on instruction footprint injected by AEK into agent rules is **≤1.5 KB (~400 tokens)**; skill bodies load exclusively on demand via progressive disclosure.
- **Incremental Resumability:** Modifying a localized file after a completed phase invalidates only affected downstream checks/phases; unaffected phases are **not** rerun.

### 4.2 Operational & Adoption Criteria (MVP Exit Gate)
Mapped directly from `BRIEF.md`:
1. A project adopts AEK (`aek init` + `aek sync`) without copying the toolkit; pre-existing configs (`AGENTS.md`, hooks, etc.) are preserved without silent overwrite.
2. Switching profiles (`rapid` ↔ `standard` ↔ `regulated`) changes governance, required gates, and approval policies without duplicating workflow definitions.
3. Small localized tasks route to `FAST` (Inspect → Modify → Verify); high-risk or uncertain tasks escalate to `STANDARD` or `DEEP` with stronger gates.
4. ≥3 workflows operate end-to-end: `feature`, `bugfix`, `reverse-engineering`.
5. Skills follow Agent Skills (`SKILL.md`) and load selectively (progressive disclosure verified).
6. Quality gates emit schema-valid, machine-readable JSON evidence reports recording exact commands, exit codes, timestamps, artifact hashes, and states (`PASS`/`FAIL`/`PARTIAL`/`NOT_RUN`/`NOT_APPLICABLE`); `NOT_RUN` never passes.
7. Task execution resumes from persisted state and invalidates only evidence whose tracked inputs changed.
8. Antigravity adapter is **verified by actual usage** in real sessions; other adapters (generic `AGENTS.md`, Claude Code, Codex, Copilot) declare explicit capability matrices and verified/unverified status.
9. Eval Harness executes reproducible paired A/B comparisons on isolated Git fixtures and outputs comparative metrics without fabricated numbers.
10. Adoption, install, upgrade, and clean removal are documented and demonstrated across **≥3 materially different project fixtures** (e.g., Python library/CLI, TypeScript/JS web/API project, brownfield/legacy mixed repo).

---

## 5. Tight MVP Scope & Investment Allocation

Investment follows `BRIEF.md` priorities strictly:
- **25% Adaptive & Incremental Execution** (routing, escalation, task state, hash-based invalidation)
- **25% Context Engineering** (minimal managed rules, progressive `SKILL.md` disclosure, Filesystem+Git context selection)
- **25% Evaluation & Quality Gates** (deterministic-first gate runner, evidence receipts, controlled A/B eval harness)
- **15% Skills & Workflows** (`feature`, `bugfix`, `reverse-engineering` + lean core skills)
- **10% Agent Adapters & Tooling** (Antigravity verified first, generic `AGENTS.md` baseline, clean adapter interface)

### In-Scope (MVP: Phases 2–5) vs. Deferred (Post-MVP)

| Area | In-Scope (MVP) | Deferred (Post-MVP) |
|---|---|---|
| **CLI (`aek`)** | Python 3.11+ cross-platform CLI: `init`, `doctor`, `sync`, `plan`, `verify`, `approve`, `status`, `eval` (8 focused commands; `plan` handles task classification, routing, context/skill selection, and resume/invalidation). | Plugin marketplace, package registry, interactive TUI, web dashboard, daemon mode. |
| **Execution Engine** | 3 adaptive paths (`FAST`, `STANDARD`, `DEEP`); independent complexity & governance scoring; mid-task escalation; resumable task state JSON; SHA-256 input/artifact hashing for selective evidence invalidation. | Distributed execution, parallel DAG workflow engine, custom DSL compiler. |
| **Workflows** | 3 core workflows: `feature`, `bugfix`, `reverse-engineering`. | `greenfield`, `refactor`, `system-design`, `legacy-migration`, `docs`, `security-audit`, `incident`. |
| **Skills** | Portable Agent Skills (`SKILL.md`) for the 3 MVP workflows + core cross-cutting discipline (e.g., verification-before-completion, root-cause debugging). Selected on-demand via task routing + progressive disclosure. | Large skill library, automated skill generator/marketplace, third-party catalog sync. |
| **Project Profiles** | 3 built-in declarative profiles (`rapid`, `standard`, `regulated`) + project-level overrides in `.aek/project.yaml`. (`enterprise` and `legacy` expressible immediately via profile overrides; dedicated presets deferred unless proven necessary.) | Org-wide remote policy server, signed compliance attestations. |
| **Stack Extensions** | Stack-agnostic core; stack commands (test, lint, typecheck, build) declared declaratively in `.aek/project.yaml` (with light auto-detection during `aek init` for Python/Node/Go/Rust). | Deep per-framework extension packages and AST analyzers. |
| **Context Providers** | Filesystem + Git (changed files, diff stat, targeted repo structure, path-based hints). Clean Python protocol interface for future providers. | Vector DB, embeddings, MCP context servers, Tree-sitter code graphs, Jira/Linear/Confluence connectors. |
| **Agent Adapters** | **Antigravity** and **Claude Code** (`VERIFIED` in live sessions), plus **Codex**, **Copilot**, and **generic `AGENTS.md`** (`UNVERIFIED` until live-tested in those CLIs). | Antigravity `.agents/hooks.json` stop-hook (deferred until evals prove net benefit over turn-latency friction); unverified IDE extensions and Cursor/Windsurf/Cline adapters. |
| **Quality Harness** | Deterministic command runner + semantic checklist contract + human decision gate contract → schema-validated evidence JSON + concise Markdown summary. | LLM-as-a-judge automated code reviewer in core verify loop, CI SaaS integration. |
| **Eval Harness** | Reproducible CLI runner (`aek eval`) executing bare-agent vs. agent+AEK trials on isolated Git fixtures, grading deterministically, recording pass/regression/time/tokens/interventions/unsupported-claims, supporting ablations. | Hosted leaderboard, automated benchmark scraping. |

---

## 6. Founding Phased Delivery Plan (Historical Reference — See `STATE.md` for Live Status)

- **Phase 0 (this session):** `docs/research.md`, `docs/product.md`.
- **Phase 1 (this session):** `docs/architecture.md`, minimal MVP schemas in `contracts/`, concise ADRs in `docs/adr/`, architecture overengineering self-review, and `PHASE-01-REPORT.md`. **Stop here.**
- **Phase 2 (next session):** Working vertical slice (`aek init` → Antigravity adapter → `aek plan` routing + skill/context selection → `aek verify` → evidence report → `aek status` resume/invalidation) verified end-to-end in Antigravity, followed by **Gate R1 (Claude independent review)**.
- **Phase 3–5 (subsequent):** Remaining MVP workflows (`feature`, `bugfix`, `reverse-engineering`), controlled Eval Harness (`aek eval`), validation across ≥3 materially different fixtures, **Gate R2**, and release.

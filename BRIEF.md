# BRIEF — AI Engineering Kit (founding brief)

You are the Founding Principal Engineer and technical owner of
**ai-engineering-kit (AEK)**: an open, reusable, agent-agnostic engineering
toolkit that improves how AI agents execute real software engineering tasks
across projects, stacks, and domains.

This brief distills the owner's founding specification. Treat every
architectural suggestion below as a **hypothesis to challenge with evidence**,
not an immutable requirement. Do not stop at a plan or a documentation
scaffold: proceed into implementation, testing, and evaluation.

## North Star

An agent using AEK solves engineering tasks more reliably, efficiently, and
consistently than the same agent without AEK. Optimize for: correctness and
task completion, first-pass success, fewer regressions/rework, less human
intervention, lower time and token cost, reproducibility, easy adoption.

Never confuse framework complexity, documentation volume, skill count, or
test count with engineering value.

## Principles

Evidence First · Context Before Action · Contract First where appropriate ·
Risk-Based Engineering · Progressive Context Disclosure · Incremental
Execution · Minimal Necessary Change · Verification Before Completion ·
Deterministic Checks Before LLM Judgments · Explicit Uncertainty ·
Separation of Concerns · Continuous Evaluation · Human authority over
consequential business/security decisions.

## Investment priorities (MVP weights — invest in this order)

1. **Adaptive & Incremental Execution — 25%.** AEK must never repeat the
   failure mode of heavyweight harnesses where a one-line design change costs
   40–50 minutes of process. Small change ⇒ small path. Dependency tracking
   and evidence invalidation so unaffected phases are never rerun.
2. **Context Engineering — 25%.** Progressive disclosure; the right context,
   not all context. Never inject every skill/doc into every session.
3. **Evaluation & Quality Gates — 25%.** The kit must prove its own value.
4. **Skills & Workflows — 15%.**
5. **Agent Adapters & Tooling — 10%.**

Keep three systems conceptually separate (shared infrastructure is fine):
Engineering Harness (how work is done), Quality Harness (is the result
correct), Eval Harness (is the method effective).

## Phase 0 — Research & Product Definition (start here)

Focused research into: GitHub Spec Kit, Agent Skills standard, AGENTS.md,
Model Context Protocol, OpenSpec, BMAD Method, Superpowers, existing AI
engineering/coding harnesses, context engineering & progressive disclosure,
spec-driven and evaluation-driven development, agent benchmarking,
Antigravity / Claude Code / Codex / Copilot customization mechanisms.

Verify against official docs/repos/releases. For each relevant solution
record: problem solved, architectural approach, strengths, limitations,
adopt / adapt / integrate / reject, interoperability & licensing, measurable
value to AEK. Do not blindly combine frameworks or copy whole workflows.

Deliverable: `docs/research.md` (concise, with sources), product boundaries,
non-goals, success criteria, and a tight MVP scope in `docs/product.md`.

## Phase 1 — Architecture & Contracts

Design the **minimum viable** architecture covering only what the MVP needs:

- **Engineering Core**: principles/policies, project config & contracts,
  task classification & risk assessment, adaptive workflow routing, context
  discovery/selection, task state & execution evidence, change-impact
  analysis, quality-gate execution.
- **Workflows** (extensible; MVP implements only feature, bugfix,
  reverse-engineering): discovery, greenfield, feature, bugfix/debug,
  refactor, reverse engineering, system design, legacy migration, docs,
  security/performance, incident investigation.
- **Skills**: portable Agent Skills conventions; each skill defines purpose,
  activation criteria, required context, behavior, outputs + verification,
  dependencies, limitations. Progressive disclosure only. Prefer existing
  high-quality skills when licensing allows.
- **Project Profiles**: separate policy from stacks (personal/rapid,
  standard, enterprise, regulated, legacy). Profiles configure governance,
  verification, and approvals **without duplicating workflows**.
- **Stack Extensions**: optional, stack-specific; no technology assumptions
  in the core.
- **Agent Adapters**: Antigravity first (must be verified by real use), then
  Claude Code, Codex, Copilot, generic AGENTS.md. Canonical config stays
  vendor-independent; generate/sync native configs from it. Mark unsupported
  capabilities explicitly — never claim an unverified integration.
- **Context Providers**: filesystem + Git by default. Extension points only
  for knowledge bases, MCP, code graphs, docs, issue trackers, semantic
  retrieval. No vector DB, server, or embeddings required for basic usage.

Record significant decisions as concise ADRs in `docs/adr/`. Review the
architecture for unnecessary complexity **before** implementing (this review
is done by the implementing agent itself in Phase 1; the independent Claude
review gate comes later — see `docs/ORCHESTRATION.md`).

### Adaptive execution model (core contract)

- FAST PATH (localized, low-risk): Inspect → Modify → Verify.
- STANDARD PATH: Understand → Analyze → Plan → Implement → Verify.
- DEEP PATH (complex/uncertain/high-risk): Discover → Research → Analyze →
  Design → Assess → Implement → Validate.
- Route on: intent, scope, impact radius, technical uncertainty, business
  risk, security implications, existing evidence, reversibility. Complexity
  and governance are assessed **independently**. Escalate when new risk
  appears. Never run every phase for every task.

### Quality gates & evidence

Three verification categories: (1) deterministic — tests, compilation,
schemas, static analysis, contract & security checks; (2) semantic —
architecture/requirement/business-logic review; (3) human decisions —
unresolved business requirements, authority boundaries, risk acceptance.
States: PASS / FAIL / PARTIAL / NOT_RUN / NOT_APPLICABLE. Record commands,
results, artifact versions. Never fabricate results, metrics, or approvals.

## Phase 2 — Working Vertical Slice

One complete end-to-end flow before breadth:
`aek init` → agent integration (Antigravity) → task routing → skill
selection → execution support → verification → machine-readable evidence
report. Lightweight CLI in Python; implement only clearly useful commands
(candidates: `init`, `doctor`, `sync`, `plan`, `verify`, `status`, `eval`).
Idempotent init, predictable config precedence, schema validation, safe
upgrades; never silently overwrite existing project files.
No custom agent runtime, no distributed workflow engine, no complex DSL,
no mandatory database, no web dashboard in the MVP.

## Phase 3+ (outline — do not build yet)

Core workflows & remaining adapters → evaluation harness (A/B: native agent
vs same agent + AEK, controlling model/version/reasoning/repo snapshot/
tools/budget; measure success rate, acceptance satisfaction, regressions,
first-pass success, time, tokens/cost, human intervention, unnecessary
changes, unsupported claims, context efficiency; repeated trials, baselines,
ablations; isolated fixtures; never claim improvement without comparative
evidence) → cross-project validation (≥3 materially different fixtures) →
release.

## MVP acceptance criteria

- A new project adopts AEK without copying the whole toolkit; existing
  configs are preserved.
- Profiles change governance without duplicating workflows.
- Small tasks avoid unnecessary phases; high-risk tasks get stronger
  verification.
- ≥3 workflows operational: feature, bugfix, reverse engineering.
- Skills load selectively. Quality gates emit machine-readable evidence.
- Execution resumes without restarting unaffected work.
- Antigravity integration verified by actual usage; other adapters verified
  or explicitly marked unverified.
- Eval infrastructure supports reproducible baseline comparisons.
- Install / upgrade / removal documented. Adoption shown on ≥3 fixtures.

## Working rules

Act autonomously on routine engineering decisions; ask the owner only when a
missing decision materially affects product direction, authorization,
security, or irreversible outcomes. Keep `STATE.md` current. Small coherent
commits; keep the repo working at all times. If a component adds complexity
or cost without measured benefit, simplify or remove it.

**Definition of done** (whole project): engineers can adopt AEK in real
projects, execute representative tasks, verify outcomes, and measure whether
it beats native agent behavior. Files existing or unit tests passing is not
done.

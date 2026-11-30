# ADR-0006: Controlled Paired A/B Evaluation Harness Design

- **Status:** Accepted
- **Date:** 2026-11-24

## Context
Anthropic's agent evaluation research ("Demystifying evals for AI agents") demonstrated that harness changes alone can swing coding-agent accuracy by nearly 30% on the exact same model, while underspecified tasks or conflating agent claims with actual outcomes produce invalid benchmarks. AEK's North Star prohibits claiming improvement without controlled comparative evidence.

## Decision
Design the Phase 4 Eval Harness (`aek eval`, contracted in `contracts/eval-run.schema.json`) around strict experimental controls:
1. **Paired Isolation:** Every benchmark task pins a fixture repository and exact `base_commit` SHA. Each trial runs in a fresh isolated `git worktree` / clone comparing:
   - `native`: bare agent with zero AEK artifacts.
   - `aek`: identical repo initialized with `aek init && aek sync`.
   - `ablation:<component>`: single-component removal (`no-routing`, `no-skills`, `no-gates`) to verify each subsystem's marginal value.
2. **Held-Constant Controls:** Model ID, agent version, reasoning effort, tool permissions, prompt, timeout, and budget limit are fixed and recorded per run.
3. **Transcript vs. Outcome Separation:** Acceptance and regression status are graded deterministically against hidden acceptance tests and existing repo tests in the final workspace state — never from agent stdout claims. `unsupported_claims` counts discrepancies where the agent declared completion while deterministic graders failed or required gates remained `NOT_RUN`.
4. **Anti-Fabrication Controls:** Missing telemetry (e.g., if an agent CLI does not expose token counts) is stored as `null`, never guessed. `run_mode` distinguishes `REAL` from `DRY_RUN`; dry runs cannot be reported as comparative evidence. Repeated trials (`trials_per_arm >= 3` recommended) measure variance and `first_pass_success`.

## Consequences
- Provides falsifiable evidence of whether AEK improves correctness, regressions, and efficiency — including proving fast-path tasks stay within ≤15% overhead.
- Keeps `eval/` cleanly decoupled from runtime `core/` so evaluation machinery adds zero runtime overhead to normal engineering usage.
- Trade-off: Real A/B trials take wall-clock time and model quota; starting with a tight suite of ≥3 materially different fixtures (Python CLI/lib, TypeScript/JS app, brownfield legacy repo) balances statistical signal against cost.

## Alternatives Rejected
- **Single-arm "AEK passed N tasks" benchmarks:** Cannot prove AEK beats the bare native agent.
- **LLM-only grading without hidden deterministic tests:** Prone to grader bias and false confidence.
- **Simulated/mocked agent outputs in comparative reports:** Violates *Evidence First* and *never fabricate results*.

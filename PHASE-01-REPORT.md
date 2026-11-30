# Phase 0 + Phase 1 Report — AI Engineering Kit (AEK)

- **Branch:** `antigravity/aek-phase01`
- **Date:** 2026-11-24
- **Scope:** Phase 0 (Research & Product Definition) and Phase 1 (Minimum Viable Architecture, Contracts, ADRs, Overengineering Self-Review). **Phase 2 implementation intentionally not started.**

---

## 1. Deliverables Produced

| Deliverable | Purpose | Verification |
|---|---|---|
| [`docs/research.md`](docs/research.md) | Primary-source research (verified 2026-11-24 via GitHub repos/releases/licenses, official docs, and local Antigravity builtin customization docs) with explicit Adopt / Adapt / Integrate / Reject decisions. | Verified repo URLs, release tags, SPDX/LICENSE texts, and Antigravity rule/skill/hook specs. |
| [`docs/product.md`](docs/product.md) | Product positioning, target users, explicit non-goals, falsifiable North Star metrics, tight MVP scope, and acceptance traceability. | Aligned with `BRIEF.md` investment weights (25/25/25/15/10) and Phase 1 self-review cuts. |
| [`docs/architecture.md`](docs/architecture.md) | Minimum viable architecture across Engineering Harness, Quality Harness, Agent Adapters, and Phase 4 Eval Harness; 7-command CLI; zero-copy adoption. | Audited for vendor leakage, spec/schema contradictions, and speculative abstractions. |
| [`contracts/project.schema.json`](contracts/project.schema.json) | JSON Schema Draft 2020-12 contract for `.aek/project.yaml` (profiles, policy overrides, checks, sensitive paths, adapters). | `PASS` — Draft 2020-12 meta-schema check + positive smoke test via Python `jsonschema`. |
| [`contracts/task-state.schema.json`](contracts/task-state.schema.json) | Draft 2020-12 contract for `.aek/tasks/<id>/state.json` (independent complexity/governance routing, escalation log, file-pointer context manifest, SHA-256 phase fingerprints). | `PASS` — Draft 2020-12 meta-schema check + positive smoke test via Python `jsonschema`. |
| [`contracts/evidence.schema.json`](contracts/evidence.schema.json) | Draft 2020-12 contract for `.aek/tasks/<id>/evidence.json` (deterministic/semantic/human gates, 5-state vocabulary, fail-closed verdict). | `PASS` — Draft 2020-12 meta-schema check + positive & negative (`deterministic PARTIAL` rejected) smoke tests. |
| [`contracts/eval-run.schema.json`](contracts/eval-run.schema.json) | Draft 2020-12 contract for Phase 4 controlled paired A/B evaluation runs (`REAL` vs `DRY_RUN`, fixed controls, transcript vs outcome separation). | `PASS` — Draft 2020-12 meta-schema check + positive smoke test via Python `jsonschema`. |
| [`docs/adr/`](docs/adr/) | 6 concise ADRs (`0001`–`0006`) recording CLI/file-first substrate, adaptive routing + SHA-256 invalidation, progressive disclosure, deterministic-first gates, Antigravity zero-copy adapter, and controlled A/B evals. | Cross-checked against `docs/architecture.md` and `contracts/`. |
| [`STATE.md`](STATE.md) | Updated factually at each milestone commit. | Matches git commit history. |

---

## 2. Key Architectural Decisions

1. **Local Python 3.11+ File-First CLI (`ADR-0001`):** Single installable `aek` package (`argparse`, `PyYAML`, `jsonschema`), 7 focused commands (`init`, `sync`, `doctor`, `plan`, `verify`, `status`, `eval`), plain Git-friendly files, zero daemons/databases/workflow DSLs.
2. **Independent Complexity × Governance Routing + SHA-256 Invalidation (`ADR-0002`):** Complexity and governance risk are computed deterministically on independent axes so small low-risk edits take `FAST` (`inspect → modify → verify`), small high-risk edits escalate governance/approvals automatically, and hash-tracked `inputs_fingerprint` maps prevent rerunning unaffected phases or checks after localized edits.
3. **Progressive Disclosure & Zero-Copy Standards (`ADR-0003`, `ADR-0005`):**
   - Adopts **Agent Skills (`SKILL.md`, Apache-2.0)** and **`AGENTS.md` (AAIF, MIT)** — the two standards universally supported across Antigravity, Claude Code, Codex CLI, and GitHub Copilot.
   - Caps AEK's delimited `AGENTS.md` block at **≤1.5 KB** (<7% of Antigravity's verified 24 KB/file cap and <2% of its 20k-token aggregate rules budget).
   - Uses Antigravity's verified home-relative `.agents/skills.json` resolution (`"path": "~/.aek/skills"` + `include_only`) so target repos **never copy the toolkit** and configs stay portable across macOS, Linux, and Windows.
   - Filesystem + Git is the sole MVP context provider (emitting bounded file pointers only, never inlining code); MCP/vector DBs remain optional post-MVP extension points.
4. **Fail-Closed Deterministic-First Quality Harness (`ADR-0004`):** Three ordered categories (deterministic → semantic → human decisions), strict 5-state vocabulary (`PASS | FAIL | PARTIAL | NOT_RUN | NOT_APPLICABLE`), and `overall_status == PASS` (exit `0`) strictly impossible if any required gate is `FAIL`, `PARTIAL`, `NOT_RUN`, or stale.
5. **Controlled Paired A/B Eval Harness (`ADR-0006`):** Isolated Git worktrees comparing `native` vs. `aek` (plus single-component `ablation:*` arms) under identical model/version/reasoning/tools/timeout/turn controls, grading outcomes deterministically against hidden tests and separating `REAL` from `DRY_RUN`.

---

## 3. Overengineering Self-Review: What Was Cut and Why

Before committing Phase 1, the initial draft of `docs/architecture.md`, `contracts/*.schema.json`, and `docs/adr/` was audited against `BRIEF.md` anti-bloat rules and `docs/REVIEW-CLAUDE-LEAN.md` criteria. The following items were **cut or tightened**:

1. **Cut `.agents/hooks.json` Stop Hook and `--antigravity-stop-hook` CLI flag from MVP:**
   - *Why:* Putting `--antigravity-stop-hook` on `aek status` leaked an Antigravity-specific flag directly into the vendor-independent core CLI. Worse, a synchronous `Stop` hook executes a subprocess on *every* conversation turn (including non-AEK questions), adding latency and cross-platform quoting hazards before we have any empirical evidence that agents ignore `aek verify` without a hook. Deferred until Phase 4 A/B evals prove net benefit (and if ever added, isolated strictly inside `adapters/antigravity.py`).
2. **Cut unimplemented adapter enums (`claude-code`, `codex`, `copilot`) and single-value `skills_manifest_mode` from `contracts/project.schema.json` v1.0:**
   - *Why:* Accepting `"copilot"` or `"claude-code"` in v1.0 schema before those adapters exist violates the rule against features existing only in docs. `skills_manifest_mode: { enum: ["home-reference"] }` was a single-value enum — classic speculative config for a rejected second mode. Both removed; Phase 3 adds new verified adapters additively.
3. **Cut 6 speculative config knobs from `contracts/project.schema.json`:**
   - Removed `project.summary`, `project.stack_hints` (unused informational YAML noise), `skills.local_dirs` (premature multi-dir skill loader), `context.always_include_hints` (redundant with `--files` + manifest detection), `task_storage.dir` (fixed `.aek/tasks/` convention avoids path-resolution bugs), and `require_reverse_engineering_on_untested_area` (impossible to determine reliably across arbitrary languages without stack-specific coverage parsers leaking into core).
4. **Resolved profile vs. check-requirement contradiction (`required_check_kinds` vs. `checks[].required`):**
   - *Why:* The initial draft left undefined which rule won if a project marked a check `required: false` while `regulated` listed its kind as required, and risked breaking untyped repos (e.g., Bash) under `standard` if no `typecheck` tool existed. Replaced with one deterministic rule (`effective_required = check.required OR kind in policy.required_check_kinds`) plus `require_all_policy_kinds_configured` (strict only in `regulated`) and `not_applicable_kinds` escape hatch.
5. **Cut per-task DAG graph & duplicate state from `contracts/task-state.schema.json`:**
   - Removed `phases[].upstream_phases` (phase dependencies are fixed by the 3 paths in code; persisting per-task DAG edges invited workflow-engine bloat), `phases[].artifact_paths` (speculative), `route.workflow` (duplicated top-level `intent`), and `estimated_file_count` (duplicated `target_files`).
6. **Cut redundant `summary` counts and tightened gate states in `contracts/evidence.schema.json`:**
   - Removed persisted `summary` counters (eliminating count-vs-array desync bugs; CLI computes display totals live from the 3 arrays). Tightened `deterministic[].status` and `human_decisions[].status` to `binary_gate_state` (`PASS | FAIL | NOT_RUN | NOT_APPLICABLE`), prohibiting meaningless `PARTIAL` states on shell commands or binary human approvals.
7. **Cut redundant 4th skill (`aek-verify`) and prohibited a Context Provider registry:**
   - Reduced MVP bundled skills from 4 to **3** (`aek-feature`, `aek-bugfix`, `aek-reverse-engineering`) since "run `aek verify`" is already enforced via the concise `AGENTS.md` block and deterministic CLI — saving ~80 startup catalog tokens per session. Kept `ContextProvider` as a 1-method Python `Protocol` called directly against `GitFilesystemContextProvider` with no provider registry or stub providers.
8. **Cut bespoke schemas for Skills, Workflows, Profiles, and Eval Tasks:**
   - Kept **only 4 schemas** in `contracts/` corresponding to actual persisted files. Skills reuse the open Agent Skills specification directly; profiles reuse `$defs/governance_policy` inside `project.schema.json`; workflows and adapters are lean declarative Python/asset structures.

---

## 4. Verification Status & Readiness for Phase 2

| Check | Status | Evidence |
|---|---|---|
| Research verified against primary sources | `PASS` | GitHub API repo/release/license queries + official docs + local `agy-customizations` docs (2026-11-24). |
| All 4 JSON Schemas Draft 2020-12 valid + smoke-tested | `PASS` | Python `jsonschema.Draft202012Validator.check_schema` + positive/negative payload validation passed for all 4 files. |
| Cross-document consistency (no stale refs from cuts) | `PASS` | `grep` confirmed zero stale references to cut fields/hooks across `docs/` and `contracts/`. |
| Phase 2 implementation | `NOT_RUN` (by design) | Explicitly out of scope for this session; ready for coordinator verification and Phase 2 vertical-slice dispatch. |

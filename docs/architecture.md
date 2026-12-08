# Minimum Viable Architecture — AI Engineering Kit (AEK)

> Minimum viable architecture for MVP (Phases 2–5), refined after Phase 1 overengineering self-review. Grounded in `BRIEF.md`, `docs/research.md`, and `docs/product.md`. Every component maps directly to an MVP acceptance criterion; deferred capabilities exist only as narrow extension boundaries, never as speculative abstractions.

---

## 1. Architectural Overview

AEK is a **local, file-first Python 3.11+ toolkit** that equips existing AI coding agents without replacing their runtime. It separates three systems cleanly inside one lightweight package:

```mermaid
flowchart TB
    subgraph TargetRepo["Target Repository (User-Owned)"]
        ProjCfg[".aek/project.yaml\n(canonical config)"]
        TaskState[".aek/tasks/<id>/state.json\n(routing + phase fingerprints)"]
        Evidence[".aek/tasks/<id>/evidence.json\n(quality gate receipt)"]
        AgentsMd["AGENTS.md\n(delimited AEK block <=1.5 KB)"]
        AgyCfg[".agents/skills.json\n(zero-copy skill pointer)"]
    end

    subgraph AEK["aek CLI (Installed Python Package — Zero-Copy into Target Repo)"]
        subgraph Eng["1. Engineering Harness"]
            Cfg["Config & Profile Loader\n(precedence + schema check)"]
            Router["Adaptive Router\n(complexity x governance)"]
            Ctx["Context Provider\n(Filesystem + Git default)"]
            Inv["State & Hash Invalidator\n(SHA-256 input tracking)"]
            Skills["Bundled Skills\n(5 Agent Skills SKILL.md)"]
        end
        subgraph Qual["2. Quality Harness"]
            Det["Deterministic Check Runner"]
            Gate["Gate Aggregator\n(det + semantic + human)"]
        end
        subgraph Adp["3. Agent Adapters"]
            Agy["Antigravity Adapter (VERIFIED)"]
            Claude["Claude Code Adapter (VERIFIED)"]
            OtherAdp["Codex / Copilot / Generic\n(UNVERIFIED)"]
        end
        subgraph Eval["4. Eval Harness (Decoupled)"]
            Runner["Paired A/B Fixture Runner\n(native vs. AEK)"]
        end
    end

    ProjCfg --> Cfg
    Cfg --> Router
    Ctx --> Router
    Router --> TaskState
    Inv <--> TaskState
    Skills -. "staged to .aek/skills (gitignored)" .-> AgyCfg
    Agy --> AgentsMd
    Agy --> AgyCfg
    Claude --> TargetRepo
    OtherAdp --> AgentsMd
    ProjCfg --> Det
    TaskState --> Gate
    Det --> Gate
    Gate --> Evidence
    Runner -. "isolated git worktrees" .-> TargetRepo
```

### Design Invariants
1. **Vendor-independent core:** `core/`, `quality/`, `eval/`, and core CLI flags never reference Antigravity, Claude Code, Codex, or Copilot paths, schemas, or flags.
2. **Zero-copy adoption:** Target repositories never copy AEK source code or skill bodies. Only `.aek/project.yaml`, thin adapter projections, and task state live in the target repo.
3. **Conflict-safe file ownership:** AEK never silently overwrites user files. Text files use delimited markers (`<!-- aek:begin -->` / `<!-- aek:end -->`); JSON files merge only AEK-owned entries and abort on syntax errors or malformed markers.
4. **Deterministic before LLM:** Routing, hash invalidation, schema validation, and deterministic quality checks execute locally in Python without LLM calls.
5. **No hidden state or background daemons:** Every decision, fingerprint, command result, and verdict lives in schema-validated JSON on disk.

---

## 2. Package Layout

```text
src/aek/
├── cli.py                  # argparse CLI: init, sync, doctor, plan, verify, approve, status, eval
├── core/
│   ├── config.py           # Canonical config loading, 3-layer precedence, JSON Schema validation
│   ├── context.py          # 1-method ContextProvider Protocol + GitFilesystemContextProvider
│   ├── glob.py             # POSIX path normalization, containment, and glob matching
│   ├── io.py               # Atomic file writes, secret redaction, cross-platform quoting
│   ├── profiles.py         # Built-in declarative profiles (rapid, standard, regulated)
│   ├── router.py           # Independent complexity & governance classifier -> FAST/STANDARD/DEEP
│   ├── schemas.py          # Bundled Draft 2020-12 JSON Schema loader & validator
│   ├── state.py            # Task state persistence + SHA-256 input-fingerprint invalidation
│   └── workflows.py        # Executable workflow specs (feature, bugfix, reverse-engineering)
├── quality/
│   ├── runner.py           # Cross-platform subprocess runner for deterministic checks
│   └── gates.py            # Gate aggregation (deterministic + semantic + human) -> evidence.json
├── adapters/
│   ├── base.py             # Adapter Protocol + CapabilityMatrix + conflict-safe ManagedFile utils
│   ├── antigravity.py      # Primary adapter (AGENTS.md block + .agents/skills.json + .aek/skills/)
│   ├── claude_code.py      # Claude Code adapter (CLAUDE.md + .claude/skills/)
│   ├── codex.py            # Codex CLI adapter (AGENTS.md + .agents/skills/)
│   ├── copilot.py          # GitHub Copilot adapter (.github/copilot-instructions.md + .github/skills/)
│   └── generic.py          # Minimal AGENTS.md-only fallback adapter
├── eval/                   # Strictly decoupled from runtime core (lazy-imported on 'aek eval' only)
│   ├── spec.py             # Fixture manifests, task specs, arm validation, controls
│   ├── runners.py          # Uniform AgentRunner protocol (Antigravity, Claude Code, Custom)
│   ├── grading.py          # Deterministic acceptance/regression grading & diff churn
│   ├── harness.py          # Isolated Git worktree A/B trial executor & ablations
│   ├── report.py           # Paired comparative metrics & Markdown report renderer
│   └── validate.py         # Schema validation helpers for eval-run.json
└── assets/
    ├── schemas/            # Packaged copies of contracts/*.schema.json
    ├── profiles/           # rapid.yaml, standard.yaml, regulated.yaml
    └── skills/             # 5 portable Agent Skills: aek-feature, aek-bugfix, aek-reverse-engineering,
                            # aek-systematic-debugging, aek-verification-before-completion
```

**Runtime dependencies (minimal):** Python ≥ 3.11 stdlib (`argparse`, `hashlib`, `json`, `pathlib`, `subprocess`, `fnmatch`), `PyYAML`, and `jsonschema`. No web frameworks, databases, vector stores, or Node.js runtime.

---

## 3. Core Subsystems

### 3.1 Canonical Configuration, Profiles, and Precedence

A project declares all AEK settings in `.aek/project.yaml` (validated by [`contracts/project.schema.json`](../contracts/project.schema.json)). Task state always lives at the fixed convention `.aek/tasks/<task-id>/`.

**Precedence (lowest → highest):**
1. **Built-in Profile** (`rapid` | `standard` | `regulated`) — sets governance policy (`min_path_for_code`, `fast_path_max_files`, `required_check_kinds`, `require_all_policy_kinds_configured`, `require_semantic_review_on`, `require_human_decision_on`, `commit_evidence`).
2. **Project Config (`.aek/project.yaml`)** — selects profile, declares stack-specific deterministic checks (`test`, `lint`, `typecheck`, `build`, `schema`, `security`, `custom`), lists `sensitive_paths`, enables workflows/skills, selects adapters, and specifies optional `policy_overrides` (enabling `enterprise` or `legacy` governance rules without duplicating workflows or proliferating preset files).
3. **CLI Task Flags** (`aek plan --path deep`, etc.) — per-task escalation only. Flags **may raise** rigor (e.g., `FAST → STANDARD`) and **never silently downgrade** a profile's mandatory governance floor without an explicit recorded human decision (`check_waiver`).

**Unambiguous Check-Requirement Resolution Rule:**
- Every configured check in `checks[]` has effective `required = check.required OR (check.kind in effective_policy.required_check_kinds)`. Profiles can elevate a check to required and never silently downgrade a project-required check.
- If a profile has `require_all_policy_kinds_configured == true` (`regulated`), every `kind` in `required_check_kinds` MUST have at least one matching entry in `checks[]` unless explicitly listed in `not_applicable_kinds` (e.g., `["typecheck"]` for untyped Bash repos). Missing required kinds emit a blocking `NOT_RUN` entry (`missing-kind:<kind>`) during `aek verify` so regulated repos cannot bypass gates by leaving `checks[]` empty.
- Under `rapid` and `standard`, `require_all_policy_kinds_configured == false`; `aek doctor` warns if `checks[]` is empty, and `aek verify` reports `NOT_RUN` (`no-deterministic-checks`) on code changes if zero checks exist rather than fabricating a `PASS`.

**Profile Comparison (Policy Only — Zero Workflow Duplication):**

| Policy Dimension | `rapid` | `standard` (default) | `regulated` |
|---|---|---|---|
| `min_path_for_code` | `FAST` | `FAST` | `STANDARD` (`FAST` restricted to non-code/docs) |
| `fast_path_max_files` | `3` | `2` | `1` (non-code only) |
| `required_check_kinds` | `["test"]` | `["test", "lint"]` | `["test", "lint", "security"]` |
| `require_all_policy_kinds_configured` | `false` | `false` | `true` |
| `require_semantic_review_on` | `["DEEP"]` | `["STANDARD", "DEEP"]` | `["FAST", "STANDARD", "DEEP"]` |
| `require_human_decision_on` | `["irreversible_change"]` | `["sensitive_path", "security_impact", "breaking_change", "irreversible_change"]` | All triggers (`sensitive_path`, `security_impact`, `breaking_change`, `irreversible_change`, `unresolved_requirement`, `check_waiver`) |
| `commit_evidence` | `false` | `false` | `true` |

### 3.2 Adaptive Execution Engine & Change-Impact Invalidation

See [`docs/adr/0002-adaptive-routing-and-hash-invalidation.md`](adr/0002-adaptive-routing-and-hash-invalidation.md).

#### A. Independent Complexity & Governance Routing
`aek plan` classifies every task on **two independent axes**:

1. **Complexity (`low` | `medium` | `high`)**:
   - `low`: ≤`fast_path_max_files` target files, localized single-module scope, `technical_uncertainty == low`, `cross_boundary == false`.
   - `medium`: exceeds `fast_path_max_files` up to 8 files OR `cross_boundary == true` OR `technical_uncertainty == medium` OR `intent == reverse-engineering`.
   - `high`: >8 files OR `technical_uncertainty == high` OR cross-cutting architectural/data-model redesign.
2. **Governance Risk (`low` | `medium` | `high`)**:
   - `low`: No `sensitive_paths` matched, `security_impact == false`, `breaking_change == false`, `irreversible_change == false`.
   - `medium`: `breaking_change == true` (reversible contract/interface shift) without security or irreversible blast radius.
   - `high`: Any `sensitive_paths` matched OR `security_impact == true` OR `irreversible_change == true`.

**Path Selection Rules (Fixed Phase Sequences in Code — No Per-Task DAG DSL):**
- **`FAST`** (`inspect → modify → verify`): `complexity == low` AND `risk == low` AND permitted by `min_path_for_code` (or non-code/docs change). Zero spec/plan ceremony.
- **`STANDARD`** (`understand → analyze → plan → implement → verify`): `complexity == medium` OR `risk == medium` (neither `high`), OR raised by `min_path_for_code == STANDARD`.
- **`DEEP`** (`discover → research → analyze → design → assess → implement → validate`): `complexity == high` OR `risk == high`.

**Mid-Task Escalation:**
During `aek status` or `aek verify`, AEK unions working-tree changes (`git diff --name-only HEAD`, `--cached`, and untracked non-ignored files) with committed mid-task changes (`git diff --name-only <base_commit>..HEAD` whenever `state.json` records a `base_commit` distinct from `HEAD`, excluding `.aek/` internal paths) and evaluates that union against the planned scope in `state.json`. If actual modified files match a `sensitive_paths` glob, trigger `min_path_for_code`, or exceed `fast_path_max_files` / `8` files, AEK appends an escalation record (`FAST → STANDARD` or `STANDARD → DEEP`, or `sensitive_path_touched` on `DEEP`) in `state.json`, adds newly required phases/gates, and **preserves already-valid prior phase evidence**.

#### B. Hash-Based Incremental Invalidation (No Unnecessary Reruns)
Every completed phase in `state.json` and every executed deterministic check in `evidence.json` records `inputs_fingerprint`: a deterministic map `{ "<posix-relative-path-or-key>": "<sha256>" }` of its exact input dependencies (plus `command_sha256` for deterministic checks).

Phase dependency topology is fixed and simple in `core/state.py` (no per-task DAG graph persisted in JSON):
- Upstream discovery/planning phases (`inspect`, `understand`, `discover`, `research`, `analyze`, `plan`, `design`, `assess`) fingerprint their inspected target files + task intent/config. Editing an already-planned implementation file during `implement`/`modify` invalidates ONLY `verify`/`validate` checks — never `understand` or `plan`, unless diff expansion triggers escalation or modifies a file outside the planned scope.
- Deterministic checks fingerprint files matching their `watch_paths` when explicitly configured (falling back safely to all discovered changed files — working-tree changes unioned with `<base_commit>..HEAD` — plus `aek:git_head`, `aek:git_diff`, and the check command string when `watch_paths` is omitted). Auto-detected checks omit `watch_paths` so they always use the safe git-diff fallback; `watch_paths` is an explicit project opt-in with an important trade-off: a cached `PASS` is invalidated **only** by files matching `watch_paths` (unmatched fixtures, test data, or config files will not invalidate the cache).

On `aek status` or `aek verify`:
1. Recompute SHA-256 digests locally via Python `hashlib` (always live — never trusting a cached `stale: false` bit on disk).
2. Unchanged `inputs_fingerprint` → **valid (reused without rerunning)**.
3. Changed/deleted/newly matching input → **stale** with explicit `invalidation_reason` naming the changed paths; ONLY stale checks/phases rerun.

### 3.3 Context Engineering & Progressive Disclosure

See [`docs/adr/0003-progressive-disclosure-and-git-fs-context.md`](adr/0003-progressive-disclosure-and-git-fs-context.md).

1. **Always-On Budget Cap:** The AEK managed block injected into `AGENTS.md` is strictly capped at **≤1,500 bytes** (~350–400 tokens, <7% of Antigravity's 24 KB per-file cap and <2% of its 20k-token aggregate rules budget). It contains only: active profile, CLI workflow reminder (`aek plan` / `aek verify`), and the non-negotiable verification rule.
2. **Selective Skill Loading (Agent Skills Standard):**
   - AEK ships **5 focused skills** conforming strictly to `agentskills.io` `SKILL.md` frontmatter (`name`, `description`, `license`, `metadata`): 3 workflow skills (`aek-feature`, `aek-bugfix`, `aek-reverse-engineering`) and 2 Superpowers-adapted discipline skills (`aek-systematic-debugging`, `aek-verification-before-completion`, MIT-attributed in `docs/THIRD-PARTY-NOTICES.md`).
   - `aek plan` selects only the workflow/discipline skills relevant to the task's intent and path in `state.json`. Native agent progressive disclosure ensures unused skill bodies never enter context.
3. **Context Provider (`Filesystem + Git` Default):**
   - `core/context.py` defines a minimal 1-method Python `Protocol` (`ContextProvider.discover(repo_root, hints) -> list[ContextPointer]`) and calls `GitFilesystemContextProvider` directly — **no provider registry, no dynamic plugin loader, and zero stub providers in MVP**.
   - `GitFilesystemContextProvider` inspects `git status`, `git diff --name-only`, explicit `--files`, sibling test paths, and top-level manifests (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`), returning a bounded list of **file pointers only** (`path`, `reason`, `size_bytes`, default max 12) — never inlining source files.

### 3.4 Quality Harness & Evidence Contract

See [`docs/adr/0004-deterministic-first-quality-gates-and-evidence.md`](adr/0004-deterministic-first-quality-gates-and-evidence.md) and [`contracts/evidence.schema.json`](../contracts/evidence.schema.json).

`aek verify` evaluates three categories in strict order:
1. **Deterministic (`deterministic[]`):** Executes configured checks whose `applies_to` globs match changed files (always applies when `applies_to` is omitted). Reuses valid cached `PASS` results when live `inputs_fingerprint` matches unless `--no-cache` is passed. Allowed states: `PASS | FAIL | NOT_RUN | NOT_APPLICABLE` (deterministic checks cannot be `PARTIAL`). Captures `command`, `exit_code`, `duration_ms`, bounded `output_tail` (≤4 KB), and `inputs_fingerprint`.
2. **Semantic (`semantic[]`):** Structured review criteria activated when the active path is in `require_semantic_review_on`. Allowed states: `PASS | FAIL | PARTIAL | NOT_RUN | NOT_APPLICABLE`. Recorded explicitly via `aek verify --record-semantic` with concrete evidence references (`file:line` or review summary).
3. **Human Decisions (`human_decisions[]`):** Generated automatically in `NOT_RUN` state whenever risk/profile triggers in `require_human_decision_on` fire. Allowed states: `PASS | FAIL | NOT_RUN | NOT_APPLICABLE`. Resolved ONLY via `aek approve` in an interactive TTY capturing `decision`, `rationale`, `approver`, `recorded_via`, `inputs_fingerprint`, and UTC timestamp (non-interactive recordings are marked `recorded_via: non-interactive` and treated as `NOT_RUN`; note that an agent with shell/PTY access can still forge an interactive prompt, so real enforcement requires a human-signed Git commit or external cryptographic signature).

**Strict Overall Verdict Calculation (Single Source of Truth — No Cached Summary Counts):**
- `FAIL`: ≥1 required item across any category has state `FAIL`.
- `PARTIAL`: 0 required `FAIL`, ≥1 item `PASS`, and (≥1 required item is `NOT_RUN`/`PARTIAL` OR any live fingerprint is stale).
- `NOT_RUN`: 0 items executed / all required items `NOT_RUN`.
- `PASS`: **All** required items across all categories are `PASS` or `NOT_APPLICABLE`, zero items are `FAIL`/`PARTIAL`/`NOT_RUN`, and live staleness is `false`.
- **CLI Exit Code:** `0` **only** when `overall_status == "PASS"`; `1` on `FAIL`; `2` on `PARTIAL` or `NOT_RUN`.

### 3.5 Agent Adapters (Antigravity First, Zero-Copy)

See [`docs/adr/0005-antigravity-first-zero-copy-adapters.md`](adr/0005-antigravity-first-zero-copy-adapters.md).

Every adapter implements one narrow interface in `adapters/base.py`:
- `plan_sync(project_cfg, repo_root) -> list[PlannedFileOp]` (dry-run & conflict check)
- `apply_sync(project_cfg, repo_root) -> SyncReport` (atomic, conflict-safe write)
- `remove_sync(repo_root) -> SyncReport` (clean removal of AEK-managed blocks/entries only)
- `doctor_check(project_cfg, repo_root) -> list[Diagnostic]` (drift, stale links, budget cap)
- `capabilities() -> CapabilityMatrix` (`supported | partial | unsupported` + `verification_status: VERIFIED | UNVERIFIED`)

| Adapter | Verification Status | Managed Artifacts in Target Repo | Zero-Copy / Conflict-Safe Mechanism |
|---|---|---|---|
| **`antigravity`** | **`VERIFIED` (live `agy` sessions)** | `AGENTS.md` (delimited block ≤1.5 KB) + `.agents/skills.json` (single AEK entry merged cleanly) + gitignored `.aek/skills/` | `aek sync` stages bundled skills into gitignored workspace-local `.aek/skills/` and points `.agents/skills.json` at `".aek/skills"` with `include_only` (workspace-relative, version-pinned per repo). **No `.agents/hooks.json` in MVP**. |
| **`claude-code`** | **`VERIFIED` (live `claude -p` session)** | `CLAUDE.md` (delimited block ≤1.5 KB) + `.claude/skills/<name>/SKILL.md` | Marked with `<!-- aek:managed-skill -->`; refuses to overwrite colliding user-owned skills. |
| **`codex`** | **`UNVERIFIED`** | `AGENTS.md` (delimited block ≤1.5 KB) + `.agents/skills/<name>/SKILL.md` | Marked with `<!-- aek:managed-skill -->`; prior live `codex exec` attempt failed (`model_not_found`). |
| **`copilot`** | **`UNVERIFIED`** | `.github/copilot-instructions.md` (delimited block ≤1.5 KB) + `.github/skills/<name>/SKILL.md` | Marked with `<!-- aek:managed-skill -->`; Copilot CLI unavailable in verification environment. |
| **`generic`** | **`UNVERIFIED` (rules-only fallback)** | `AGENTS.md` (delimited block ≤1.5 KB) | Skills and hooks marked `unsupported` in capability matrix; zero extra repo files. |

### 3.6 Eval Harness (Implemented in Phases 4–5)

See [`docs/adr/0006-controlled-ab-eval-harness.md`](adr/0006-controlled-ab-eval-harness.md) and [`contracts/eval-run.schema.json`](../contracts/eval-run.schema.json).

`aek eval` runs controlled paired A/B comparisons strictly decoupled from runtime core:
1. **Fixture Isolation:** For each `(task, arm, trial)`, creates a fresh temporary checkout of the pinned `base_commit` from a shallow, isolated fixture snapshot. REAL runs default to requiring a local pinned offline Docker image. The agent can write the trial checkout. Graders get separate read-only container runs. Explicitly authorized trusted-host runs are recorded separately.
   - `native`: bare repo, zero AEK files/skills/rules.
   - `aek`: identical repo initialized with `aek init && aek sync`.
   - `ablation:<name>`: identical repo toggling off one subsystem (`no-routing`, `no-skills`, `no-gates`) to test marginal value.
2. **Held-Constant Controls:** Agent name/version, model ID, reasoning effort, tool permissions, prompt, `timeout_seconds`, and `max_turns` / budget limit stay identical across arms and are recorded in `eval-run.json`.
3. **Transcript vs. Outcome Separation:** Final repo state is graded deterministically via hidden acceptance tests + pre-existing regression tests — never from agent self-reports. Missing token/cost telemetry is recorded as `null`, never estimated. `run_mode` strictly distinguishes `REAL` from `DRY_RUN`.
4. **Comparative Reporting:** Aggregates paired metrics across repeated trials (`trials_per_arm >= 3` recommended): `acceptance_status`, `regression_status`, `first_pass_success`, `unsupported_claims`, `wall_clock_seconds`, token/cost metrics, `human_interventions`, diff churn, and `context_injected_bytes`.

---

## 4. Minimal CLI Command Surface

8 focused commands — zero vendor-specific flags in the core CLI:

| Command | System | Responsibility |
|---|---|---|
| `aek init` | Core | Idempotently create `.aek/project.yaml` (light auto-detection for common Python/Node/Go/Rust test/lint commands); refuses to overwrite existing config unless `--force`. |
| `aek sync` | Adapters | Project canonical config into enabled adapters (delimited `AGENTS.md` block, gitignored `.aek/skills/` refresh, `.agents/skills.json` merge); supports `--dry-run` and `--remove`. |
| `aek doctor` | Core / Adapters | Validate `.aek/project.yaml` schema, check adapter drift/conflicts, enforce `AGENTS.md` managed-block budget (≤1.5 KB), verify `.aek/skills/` staging, print adapter verification status. |
| `aek plan` | Engineering Harness | Classify task (complexity × governance), route to `FAST`/`STANDARD`/`DEEP`, select workflow skill & bounded file-pointer context manifest, create or resume `.aek/tasks/<id>/state.json`. |
| `aek verify` | Quality Harness | Execute deterministic checks (reusing valid cached fingerprints), record semantic reviews (`--record-semantic`), write `.aek/tasks/<id>/evidence.json`, exit `0` only on `PASS`. |
| `aek approve` | Quality Harness | Record human decisions in an interactive TTY (`recorded_via: interactive-tty`; non-interactive calls remain `NOT_RUN`). Honest limit: shell/PTY access can still forge prompts without a human commit/signature. |
| `aek status` | Core | Display active task state, detect diff-based scope escalations, recompute live SHA-256 fingerprints to show `valid` vs. `stale` phases/checks. |
| `aek eval` | Eval Harness (Phase 4) | Run paired A/B trials (`native` vs. `aek` / ablations) on isolated Git fixtures and emit schema-valid comparative reports. |

---

## 5. Security, Portability & Lifecycle Guarantees

- **Cross-platform (Windows / macOS / Linux):** `pathlib.Path`, explicit UTF-8 I/O, POSIX-normalized relative paths in JSON artifacts, cross-platform `subprocess` invocation, workspace-relative `.aek/skills/` paths.
- **Conflict-safe & reversible:** Malformed `<!-- aek:begin -->`/`<!-- aek:end -->` markers or invalid user JSON fail fast without mutation; `aek sync --remove` cleanly removes only AEK-managed blocks and entries.
- **No fabricated verification:** Real subprocess exit codes only; explicit human decision recording; `NOT_RUN` never passes.
- **No secret leakage & permission hygiene:** `output_tail` is capped at 4 KB and scrubbed via `redact_secrets()` before persisting `evidence.json` (and eval transcripts/stdout/stderr); environment variables are never serialized into `evidence.json`; `.aek/tasks/` defaults to gitignored unless `commit_evidence: true`; `atomic_write_text` preserves existing file permissions on POSIX updates; temporary eval shims use owner-only `0o700` permissions.
- **Path containment & option-injection guards:** `task_id` values are regex-validated (`^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$`, no `..` or separators), `target_files`, `cwd`, `hidden_acceptance_files`, and symlinks are checked against `repo_root`, and eval runner flags reject leading `-` option injection.

---

### Pack run snapshots and approvals

When a run stops at `stop_step`, only earlier completed steps are current.
The stopped step describes the current handoff, decision, or failure. Later
records may retain an earlier `completed` status so a resume can recheck and
reuse unchanged work. A `running` snapshot may also remain after a process
exits unexpectedly. A subsequent `aek run` rechecks the saved snapshot.

Run writer locks are scoped to each run ID. A step using a declared cross-run
reference holds the referenced run's lock while checking the approval, consuming
the artifact, and saving its result. Lock acquisition is non-blocking, so a
busy run returns an error and can be retried. Moving or editing artifacts
outside these run commands still requires coordination. Packs are trusted local
code selected through project config and execute with the caller's permissions.

Base run-state stores a generic decision and the verifier's acceptance.
Design workflows assign the role per workflow and carry the role-bearing
approval record in their design artifacts. The test-from-design handoff accepts
the design record with `role`, `approver_identity`, `verified_by`,
`artifact_set_sha256`, `decided_at`, and `decision`.

## 6. Contracts Index

Only the 4 schemas required by persisted MVP files exist in `contracts/` (JSON Schema Draft 2020-12):
1. [`contracts/project.schema.json`](../contracts/project.schema.json) — `.aek/project.yaml` canonical config & governance policy overrides.
2. [`contracts/task-state.schema.json`](../contracts/task-state.schema.json) — `.aek/tasks/<id>/state.json` routing, escalation, file-pointer context manifest, and hash-tracked phase state.
3. [`contracts/evidence.schema.json`](../contracts/evidence.schema.json) — `.aek/tasks/<id>/evidence.json` deterministic/semantic/human gate results and strict overall verdict.
4. [`contracts/eval-run.schema.json`](../contracts/eval-run.schema.json) — Phase 4 paired A/B evaluation run results & experimental controls.

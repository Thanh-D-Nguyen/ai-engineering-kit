# ai-engineering-kit (AEK)

A lightweight, file-first, agent-agnostic engineering and quality harness that helps AI coding agents execute software engineering tasks with risk-adaptive routing, progressive context disclosure, fail-closed verification, and controlled A/B evaluation.

AEK is not a prompt pack, not an agent runtime, and not a rigid SDLC framework. It separates three systems cleanly inside one Python CLI:

| System | Question it answers | Primary mechanism |
|---|---|---|
| **Engineering Harness** | *How should the agent execute this task?* | Risk-adaptive routing (`FAST` / `STANDARD` / `DEEP`), selective `SKILL.md` disclosure, file-pointer context (`Git + FS`), SHA-256 phase invalidation. |
| **Quality Harness** | *Is the produced result correct?* | Deterministic subprocess checks, semantic review records, interactive human approval gates, fail-closed `evidence.json` (`NOT_RUN` never passes). |
| **Eval Harness** | *Does the method beat bare native agents?* | Isolated `git worktree` paired A/B comparisons (`native` vs. `aek` / ablations) with hidden deterministic graders. |

---

## Quickstart

Install from a clean checkout inside a Python 3.11+ virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install .
```

Adopt AEK in any repository without copying the toolkit or overwriting existing rules:

```bash
cd /path/to/your-repo
aek init --profile standard        # creates .aek/project.yaml and syncs enabled adapters
aek doctor                         # validates config, budgets (<=1.5 KB), and adapter status
# Commit the tracked AEK setup files (.aek/project.yaml, .aek/.gitignore, AGENTS.md, .agents/skills.json)
# before starting tasks so uncommitted init files do not count toward FAST-path scope limits.
aek plan --task fix-1 --intent bugfix --files src/app.py
# ... implement fix and tests ...
aek verify --task fix-1            # runs checks, writes .aek/tasks/fix-1/evidence.json
```

See **[docs/INSTALL.md](docs/INSTALL.md)** for full install, upgrade (`pip install --upgrade` + `aek sync`), conflict-safety, and clean removal (`aek sync --remove` + `pip uninstall aek`) instructions.

---

## CLI Commands & Profiles

- **Commands (`8`):** `init`, `sync`, `doctor`, `plan`, `verify`, `approve`, `status`, `eval` (`python -m aek --help` or `aek --help`).
- **Built-in Profiles (`3`):** `rapid` (lightweight `FAST` path up to 3 files), `standard` (default; `test` + `lint`, semantic review on `STANDARD`/`DEEP`), `regulated` (no `FAST` path for code, required `test`/`lint`/`security`, semantic + human gates, `commit_evidence: true`).
- **Workflows (`3`) & Skills (`5`):** `feature`, `bugfix`, `reverse-engineering` workflow skills plus `aek-systematic-debugging` and `aek-verification-before-completion` (adapted from `obra/superpowers` `v7.0.2`, MIT; see [docs/THIRD-PARTY-NOTICES.md](docs/THIRD-PARTY-NOTICES.md)).

---

## Adapter Verification Status

| Adapter | Status | Notes |
|---|---|---|
| `antigravity` | **VERIFIED** | Live-verified in `agy` (`AGENTS.md` <=1.5 KB block + `.agents/skills.json` + gitignored `.aek/skills/`). |
| `claude-code` | **VERIFIED** | Live-verified in `claude -p` (`CLAUDE.md` + `.claude/skills/`). |
| `codex` | **UNVERIFIED** | Implemented (`AGENTS.md` + `.agents/skills/`); prior live `codex exec` failed (`model_not_found`). |
| `copilot` | **UNVERIFIED** | Implemented (`.github/copilot-instructions.md` + `.github/skills/`); Copilot CLI unavailable here. |
| `generic` | **UNVERIFIED** | Rules-only `AGENTS.md` fallback (`skills="unsupported"`); not live-tested against a generic agent. |

---

## Comparative Evaluation Evidence

Phase 5 executed `39` live `REAL` paired A/B trials (`antigravity`, `gemini-4-hydrogen-high`, `rapid` profile, `trials_per_arm = 3`) across 4 fixtures (`py-ledger`, `ts-taskboard`, `brownfield-billing`, `py-textstats`), preserved and schema-validated under `docs/evals/phase05-*/` (see [PHASE-05-REPORT.md](PHASE-05-REPORT.md)).

Summary of observed results (without overclaiming):
- Both `native` (`11/11` completed sessions, excluding 1 `agy` startup error) and `aek` (`12/12` sessions) passed acceptance and regression suites — AEK did **not** show a correctness advantage on those well-specified prompts with `gemini-4-hydrogen-high`.
- AEK produced schema-valid `evidence.json` receipts on all `12/12` `aek` trials with `0` unsupported claims and non-destructive brownfield adoption, while `FAST`-path streamlining reduced 3-trial `py-textstats` wall-clock delta from `+26.38%` to `-11.09%`.

---

## Documentation

- [docs/INSTALL.md](docs/INSTALL.md) — install, quickstart, upgrade, and clean removal guide.
- [STATE.md](STATE.md) — current project phase, test counts, adapter status, and deliverables checklist.
- [BRIEF.md](BRIEF.md) — founding brief, principles, and MVP acceptance criteria.
- [docs/product.md](docs/product.md) — product boundaries, non-goals, and success criteria.
- [docs/architecture.md](docs/architecture.md) — minimum viable architecture and subsystem contracts.
- [docs/THIRD-PARTY-NOTICES.md](docs/THIRD-PARTY-NOTICES.md) — third-party MIT attributions and dependency notices.
- [docs/ORCHESTRATION.md](docs/ORCHESTRATION.md) — agent roles and independent review gates (`R1`, `R2`).
- [docs/REVIEW-CLAUDE-LEAN.md](docs/REVIEW-CLAUDE-LEAN.md) — token-lean independent review protocol.

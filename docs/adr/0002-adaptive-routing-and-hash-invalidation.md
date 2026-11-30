# ADR-0002: Independent Complexity × Governance Routing and SHA-256 Evidence Invalidation

- **Status:** Accepted
- **Date:** 2026-11-24

## Context
Heavyweight SDD frameworks suffer from the "overhead trap" (a localized one-line fix incurring 40–50 minutes of upfront planning) and rerun unaffected phases/checks after minor downstream edits. Meanwhile, naive size-only routing under-verifies small but high-risk edits (e.g., a 1-line auth or migration change).

## Decision
1. **Two Independent Axes:** `aek plan` evaluates **Complexity** (`low` | `medium` | `high` from file count, module boundaries, uncertainty) and **Governance Risk** (`low` | `medium` | `high` from active profile, `sensitive_paths` globs, security/breaking/irreversibility signals) independently.
2. **Three Adaptive Paths:**
   - `FAST` (`inspect → modify → verify`) when both axes are `low` and permitted by profile.
   - `STANDARD` (`understand → analyze → plan → implement → verify`) when either axis is `medium` (neither `high`).
   - `DEEP` (`discover → research → analyze → design → assess → implement → validate`) when either axis is `high`.
   Governance independently overlays required deterministic/semantic/human gates without duplicating workflows.
3. **Mid-Task Escalation:** `aek status` / `aek verify` inspect `git diff --name-only`; exceeding `FAST` scope or touching a `sensitive_path` escalates the task path while keeping valid prior phase evidence.
4. **Content-Hash Invalidation:** Completed phases (`state.json`) and deterministic checks (`evidence.json`) record `inputs_fingerprint` (sorted map of relative path / command key → SHA-256 hex digest). On resume, only items whose input hashes changed (or whose declared upstream phase became stale) are marked `stale` and rerun.

## Consequences
- Small, low-risk edits take the `FAST` path with near-zero ceremony.
- Small, high-risk edits get elevated governance and human gates automatically.
- Resuming after localized edits never reruns unaffected upstream phases or unaffected checks.
- File glob misconfiguration in `watch_paths` could under-invalidate a check; default fallback hashes all changed Git files + check command so staleness defaults safe.

## Alternatives Rejected
- **LLM-classified routing:** Non-deterministic, adds latency/token cost before work starts, and violates *Deterministic Checks Before LLM Judgments*.
- **Timestamp (`mtime`) invalidation:** Fragile across Git branch switches, checkouts, and cross-platform filesystems.
- **Full build-system DAG (Bazel/Make style):** Massive overkill for MVP task resumption.

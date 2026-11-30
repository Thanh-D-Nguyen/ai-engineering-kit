---
name: aek-bugfix
description: >-
  Use this skill when diagnosing and fixing a bug, regression, or failing test
  in an AEK-managed repository. Enforces root-cause reproduction before edits,
  minimal scoped fixes, and deterministic verification via aek verify.
license: MIT
metadata:
  aek_workflow: bugfix
  aek_version: "0.1.0"
---

# AEK Bugfix Workflow

## Purpose
Isolate the root cause of a defect with a failing reproduction, apply the minimal safe fix, and prove resolution with deterministic checks.

## Activation Criteria
- Intent is `bugfix` (crash, incorrect behavior, regression, test failure, or edge-case defect).
- Activate when `aek plan --intent bugfix` selects `aek-bugfix`.

## Required Context
- `.aek/tasks/<task-id>/state.json` (`route.path`, `context_manifest.pointers`).
- Failing command output, stack trace, or reproduction steps.
- Target files and sibling tests identified in `context_manifest`.

## Path-Adaptive Behavior
Follow `aek-systematic-debugging` discipline throughout diagnosis:
1. **FAST (`inspect -> modify -> verify`):**
   - Inspect the exact fault line and nearest test, apply the smallest root-cause fix plus regression test, and run `aek verify --task <task-id>` once after the final edit (which runs configured checks directly; skip `aek status --complete-phase` bookkeeping, redundant pre-verify test runs, and post-verify `aek status`).
2. **STANDARD (`understand -> analyze -> plan -> implement -> verify`):**
   - Reproduce consistently first; trace data/control flow to isolate root cause vs. callers and record phase evidence via `aek status --complete-phase <phase> --evidence <ref>`.
   - Check whether the bug affects other call sites or sensitive paths (if scope grows, let `aek status` escalate cleanly).
   - Implement the fix plus regression test.
3. **DEEP (`discover -> research -> analyze -> design -> assess -> implement -> validate`):**
   - For security, data-integrity, or cross-boundary regressions, document blast radius, backward compatibility, and rollback impact before modifying code.

## Outputs & Verification Before Completion
- Minimal fix plus at least one regression test covering the original failure mode.
- On `FAST` tasks, a single passing `aek verify --task <task-id>` after the final edit (`overall_status == "PASS"`, exit code `0`) suffices; on `STANDARD`/`DEEP` or multi-gate tasks, load `aek-verification-before-completion` before claiming completion.
- Report exact commands run and observed results; never treat `NOT_RUN` as success.

## Dependencies & Limitations
- Requires `aek` CLI and a reproducible failure or clear invariant violation.
- If reproduction depends on external services unavailable locally, record the gap explicitly rather than guessing.

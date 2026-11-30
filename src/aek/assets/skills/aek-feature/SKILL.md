---
name: aek-feature
description: >-
  Use this skill when implementing a new feature or behavioral enhancement in a
  repository managed by AEK. Guides adaptive path execution (FAST, STANDARD,
  or DEEP), minimal necessary changes, and deterministic verification before
  completion.
license: MIT
metadata:
  aek_workflow: feature
  aek_version: "0.1.0"
---

# AEK Feature Workflow

## Purpose
Deliver a requested feature or enhancement with path weight proportional to complexity and governance risk, ending in verified machine-readable evidence.

## Activation Criteria
- Intent is `feature` (new capability, endpoint, CLI option, UI flow, or behavior change).
- Activate when `aek plan --intent feature` selects `aek-feature`.

## Required Context
- `.aek/tasks/<task-id>/state.json` (route path, `context_manifest` pointers, active phases).
- `.aek/project.yaml` (active profile, `sensitive_paths`, configured `checks`).
- Read only the files listed in `context_manifest.pointers` and their direct neighbors before widening scope.

## Path-Adaptive Behavior
1. **FAST (`inspect -> modify -> verify`):**
   - Inspect target files and nearest tests, make the minimal necessary change plus tests without touching unrelated modules, and run `aek verify --task <task-id>` once after the final edit (which runs configured checks directly; skip `aek status --complete-phase` bookkeeping, redundant pre-verify test runs, and post-verify `aek status`).
2. **STANDARD (`understand -> analyze -> plan -> implement -> verify`):**
   - Understand existing interfaces and test coverage; record completion via `aek status --complete-phase <phase> --evidence <ref>`.
   - Analyze edge cases, contracts, and impacted callers before writing code.
   - Implement incrementally alongside tests.
3. **DEEP (`discover -> research -> analyze -> design -> assess -> implement -> validate`):**
   - Map cross-module impact, security boundaries, and breaking-change risks before coding.
   - Surface unresolved business requirements or sensitive-path risks early for human decision recording.

## Outputs & Verification Before Completion
- Modified source and test files strictly scoped to the task.
- On `FAST` tasks, a single passing `aek verify --task <task-id>` after the final edit (`overall_status == "PASS"`, exit code `0`) suffices; on `STANDARD`/`DEEP` or multi-gate tasks, load `aek-verification-before-completion` before claiming completion.
- If semantic review is required, record it explicitly via `aek verify --record-semantic` with real `file:line` references; if human decisions are required, have a human record them interactively via `aek approve --gate <id>` with rationale and approver.
- Never claim completion unless `aek verify` exits `0` with `overall_status == "PASS"`.

## Dependencies & Limitations
- Requires `aek` CLI and `.aek/project.yaml` in the repository.
- Cannot verify requirements not covered by configured checks without explicit semantic review.

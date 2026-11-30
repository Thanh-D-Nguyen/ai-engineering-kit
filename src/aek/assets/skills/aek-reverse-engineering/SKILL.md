---
name: aek-reverse-engineering
description: >-
  Use this skill when mapping, understanding, or documenting an unfamiliar or
  legacy codebase in an AEK-managed repository. Enforces read-only evidence-backed
  analysis grounded in verified file paths and symbols before proposing changes.
license: MIT
metadata:
  aek_workflow: reverse-engineering
  aek_version: "0.1.0"
---

# AEK Reverse-Engineering Workflow

## Purpose
Build an accurate, evidence-backed architectural and behavioral map of existing code without modifying behavior prematurely or guessing unverified internals.

## Activation Criteria
- Intent is `reverse-engineering` (onboarding to legacy code, tracing undocumented flows, auditing module boundaries, or preparing a change impact map).
- Activate when `aek plan --intent reverse-engineering` selects `aek-reverse-engineering`.

## Required Context
- `.aek/tasks/<task-id>/state.json` (`STANDARD` or `DEEP` route and `context_manifest` pointers).
- Top-level build/package manifests, entry points, and configuration files.

## Path-Adaptive Behavior
1. **STANDARD (`understand -> analyze -> plan -> implement -> verify`):**
   - Identify entry points, data models, external boundaries, and test coverage from manifests and source files (read-only during `understand`/`analyze`; record citations via `aek status --complete-phase <phase> --evidence <path:line>`).
   - Record only symbols, paths, and behaviors directly observed in files read.
   - Summarize findings or write requested documentation artifacts.
2. **DEEP (`discover -> research -> analyze -> design -> assess -> implement -> validate`):**
   - Map cross-module dependencies, persistence/network boundaries, implicit invariants, and security-sensitive paths (use `aek-systematic-debugging` if tracing subtle anomalies).
   - Separate verified observations from hypotheses and flag untested or high-risk areas for human review.

## Outputs & Verification Before Completion
- Evidence-backed architecture/behavior summary citing exact `path:line` references.
- Load `aek-verification-before-completion` before claiming completion: if files or documentation were modified, run `aek verify --task <task-id>` and record semantic review evidence (`--record-semantic`) confirming claims match observed source code.
- Never claim behavior of files not directly inspected.

## Dependencies & Limitations
- Requires `aek` CLI and repository read access.
- Dynamic runtime behavior (reflection, external config, prod data) must be marked as inferred unless verified by tests or execution logs.

---
name: aek-systematic-debugging
description: >-
  Use ONLY when diagnosing a bug, regression, failing check, or unexpected
  runtime behavior in an AEK-managed repository. Enforces root-cause reproduction
  and single-hypothesis isolation before modifying code.
license: MIT
metadata:
  aek_kind: discipline
  aek_workflows: bugfix,reverse-engineering
  aek_version: "0.1.0"
  adapted_from: "obra/superpowers v7.0.2 (MIT)"
---

# AEK Systematic Debugging Discipline

## Purpose
Prevent symptom-masking patches and guess-and-check thrashing by requiring reproducible failure evidence and isolated root-cause analysis before any edit.

## Activation Criteria
- Activate ONLY when investigating a defect, failing test, crash, regression, or anomalous behavior (typically alongside `aek-bugfix`, or during `reverse-engineering` anomaly investigation on `DEEP` paths).
- Do **not** activate for greenfield or straightforward feature additions without a defect signal.

## Required Context
- Failing command, exit code, stack trace, or reproduction input.
- Active `.aek/tasks/<task-id>/state.json` route and `context_manifest.pointers`.

## Four-Stage Root-Cause Protocol
1. **Reproduce & Capture:**
   - Run the failing command or write a minimal failing test first; record the exact reproduction command and observed failure output.
   - Never hypothesize a fix before observing the failure locally (unless external dependencies prevent local reproduction, in which case record the gap explicitly).
2. **Isolate & Trace:**
   - Trace backward from the failure site through data and control flow using verified file paths and symbols (`path:line`).
   - Distinguish the proximate symptom from the upstream root cause and check sibling callers for the same fault pattern.
   - Record root-cause evidence on the active discovery/analysis phase via `aek status --complete-phase <phase> --evidence "<ref>"`.
3. **Single-Hypothesis Verification:**
   - Form one falsifiable hypothesis and test it with the smallest diagnostic probe or targeted edit.
   - **Escalation threshold:** If two consecutive fix hypotheses fail, stop patching; re-inspect assumptions, widen trace scope, and escalate the task route (`aek plan --path STANDARD|DEEP`) if architectural or cross-boundary uncertainty emerges.
4. **Minimal Fix + Regression Lock:**
   - Apply the minimal change at the root cause, keep a failing-then-passing regression test covering the original defect, and hand off to `aek-verification-before-completion` / `aek verify`.

## Outputs & Verification
- Reproducible failure trace, verified `path:line` root-cause evidence recorded on task phases, minimal root-cause fix, and regression test verified by `aek verify --task <task-id>` (`overall_status == "PASS"`, exit `0`).

## Dependencies & Limitations
- Requires local command execution or repository read access.
- Cannot prove runtime behavior of unavailable external services; document environmental gaps explicitly rather than guessing.

---
*Adaptation Notice: Adapted into AEK's file-first harness conventions from `obra/superpowers` (`systematic-debugging`, v7.0.2, MIT License — https://github.com/obra/superpowers). See `docs/THIRD-PARTY-NOTICES.md` for full license text.*

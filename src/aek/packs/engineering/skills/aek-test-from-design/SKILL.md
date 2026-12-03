---
name: aek-test-from-design
description: >-
  Use this skill when writing or maintaining executable tests from an approved
  AEK test-handoff.json artifact in engineering:test-from-design. Enforces
  CASE:<case-id> tag discipline, immutable handoff expected values (D4), and
  explicit stale-case marking when upstream baselines change (D3).
license: MIT
metadata:
  aek_workflow: test-from-design
  aek_version: "0.1.0"
---

# AEK Test-From-Design Skill

## Purpose
Implement executable unit (`UT`) and integration (`IT`) tests from a verified `test-handoff.json` baseline without breaking bidirectional traceability (`test-handoff.json` <-> test code <-> run evidence).

## Activation Criteria & Required Inputs
- Active workflow is `engineering:test-from-design` (`t1-validate-handoff` through `t6-write-evidence`).
- Read `test-handoff.json` (verified `READY` at T1) and `tests/test_from_design_generated.py` (generated at T2).
- Do not read or mutate upstream design models (`design.json`, `function-design.json`, `detail-design.json`, `decision-table/*.json`) to redefine test expectations.

## Tag Discipline (`D1` / `D2`)
1. Every automated case in `test-handoff.json` (`cases[]` excluding `manual_cases[]`) must have at least one test carrying `# CASE:<case-id>` (`TRACE-1` fails T5 when any candidate case lacks a tag — **D1**).
2. Never add or keep `# CASE:<case-id>` tags that are absent from the active `test-handoff.json` (`TRACE-2` fails T5 on orphan tags — **D2**).
3. Keep `# expected: <JSON>` on the line immediately following `# CASE:<case-id>` (and always within 5 lines before any subsequent `CASE:` tag) so `trace_check` can verify expected-value integrity.

## Never Edit `expected` Values (`D4` — Non-Negotiable)
- Treat `expected` (`{"actions": [...], "messages": [...]}`) from `test-handoff.json` as an immutable oracle derived from the approved decision table / design baseline.
- **Never** alter `# expected: <JSON>` or the `expected = ...` literal inside a test function to make a failing test pass. Any divergence from `test-handoff.json` triggers `TRACE-4` (`ERROR`) and fails the T5 gate.
- Only replace skeleton placeholder `actual = ...` logic with real preconditions, fixtures, mocks, and subject-under-test (SUT) invocations that compute `actual` and assert `actual == expected`.
- If the expected behavior itself is wrong, stop and raise an upstream design `change-request` so the design pack emits a newly approved `test-handoff.json`.

## How to Mark & Resolve a `stale` Case (`D3`)
- When a newly approved `test-handoff.json` changes a case's `expected` or `inputs_fingerprint` on an already-edited test file, T2 preserves your test file and records affected cases in `t2-skeletons.json` under `stale_cases`. Prior `PASS` evidence is never reused for stale cases.
- Mark any unmigrated test explicitly in its header block right below `# expected:`:
  ```python
  # CASE:TC-DT-SCR-KANJI-01-R1
  # expected: {"actions": ["A1", "A3"], "messages": []}
  # aek-status: stale
  ```
- While `# aek-status: stale` is present, T4 records `"result": "STALE"` (never `"PASS"`) and T5 blocks completion (`TRACE-3` `ERROR`).
- To clear `stale`: update the SUT setup for the new inputs, sync `# expected:` and `expected = ...` to the exact new `test-handoff.json` entry, re-run the test, and remove `# aek-status: stale`.

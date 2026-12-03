"""Engineering workflow ``engineering:test-from-design`` (T1-T6) and trace-check runner."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    _SRC_ROOT = str(Path(__file__).resolve().parents[3])
    if _SRC_ROOT not in sys.path:
        sys.path.insert(0, _SRC_ROOT)

from jsonschema import Draft202012Validator, FormatChecker

from aek.core.glob import to_posix_rel
from aek.core.io import atomic_write_text, ensure_repo_contained_path, quote_command_arg
from aek.core.packs import PackManifest, ResolvedPack
from aek.core.runs import RUNS_DIR, RunStepSpec, StepContext, StepResult
from aek.core.runs import load_run_status as _load_run_status
from aek.core.state import TaskStateError, record_dir, sha256_file
from aek.core.workflows import WorkflowSpec, lookup_workflow
from aek.quality.gates import execute_deterministic_check_entry, save_evidence_file
from aek.quality.runner import run_deterministic_check

PACK_ID, PACK_VERSION, WORKFLOW_NAME, PRIMARY_SKILL = "engineering", "0.1.0", "test-from-design", "aek-test-from-design"
ENGINEERING_DIR = Path(__file__).resolve().parent
SKILL_PATH = ENGINEERING_DIR / "skills" / PRIMARY_SKILL / "SKILL.md"

TEST_HANDOFF_ARTIFACT, DEFAULT_TEST_DESIGN_ARTIFACT = "test-handoff.json", "test-design.json"
T1_VALIDATION_ARTIFACT, T2_SKELETONS_ARTIFACT = "t1-handoff-validation.json", "t2-skeletons.json"
GENERATED_TESTS_PATH = "tests/test_from_design_generated.py"
T3_RUN_ARTIFACT, T3_JUNIT_ARTIFACT = "t3-test-run.json", "t3-junit.xml"
T4_RESULTS_ARTIFACT, T5_TRACE_REPORT_ARTIFACT = "t4-test-results.json", "t5-trace-report.json"
T6_RESULTS_EVIDENCE_ARTIFACT, T6_TRACE_MATRIX_ARTIFACT = "evidence/results.json", "evidence/trace-matrix-input.json"

EXPECTED_LOOKAHEAD_LINES = 5
_RUN_ID_RE = re.compile(r"^(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TAG_RE = re.compile(r"(?<![A-Za-z0-9_:-])CASE:([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)")
_EXPECTED_RE = re.compile(r'(?<![A-Za-z0-9_"-])expected:\s*(.+)')
_INPUTS_FP_RE = re.compile(r"(?<![A-Za-z0-9_-])inputs_fingerprint:\s*(\S+)")
_STALE_RE = re.compile(r"#\s*aek-status:\s*stale\b", re.IGNORECASE)
_SKIP_DIR_SUFFIXES = {".json", ".yaml", ".yml", ".md", ".pyc", ".pyo", ".xlsx", ".png", ".svg", ".pdf"}

_HANDOFF_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object", "additionalProperties": False,
    "required": ["run_id", "baseline_ref", "test_design_ref", "artifact_set_sha256", "approval_ref", "cases", "generated_at"],
    "properties": {"schema_version": {"type": "string", "const": "1.0"}, "kind": {"type": "string", "const": "test-handoff"}, "id": {"$ref": "#/$defs/id"}, "run_id": {"type": "string", "pattern": r"^(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"}, "baseline_ref": {"$ref": "#/$defs/artifact_ref"}, "test_design_ref": {"$ref": "#/$defs/artifact_ref"}, "artifact_set_sha256": {"$ref": "#/$defs/sha256"}, "approval_ref": {"$ref": "#/$defs/approval_ref"}, "cases": {"type": "array", "items": {"$ref": "#/$defs/handoff_case"}}, "manual_cases": {"type": "array", "uniqueItems": True, "items": {"type": "string", "pattern": r"^TC-\S+$"}}, "generated_at": {"$ref": "#/$defs/dt"}},
    "$defs": {
        "ne": {"type": "string", "minLength": 1}, "id": {"type": "string", "minLength": 1, "not": {"const": "-"}}, "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}, "dt": {"type": "string", "format": "date-time", "pattern": r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$"},
        "artifact_ref": {"anyOf": [{"$ref": "#/$defs/ne"}, {"type": "object", "additionalProperties": False, "properties": {"run": {"type": "string", "pattern": r"^(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"}, "artifact": {"$ref": "#/$defs/ne"}, "item_id": {"$ref": "#/$defs/ne"}, "path": {"$ref": "#/$defs/ne"}, "function_id": {"$ref": "#/$defs/ne"}, "sha256": {"$ref": "#/$defs/sha256"}}, "anyOf": [{"required": ["artifact"]}, {"required": ["path"]}, {"required": ["function_id"]}]}]},
        "approval_ref": {"anyOf": [{"$ref": "#/$defs/ne"}, {"type": "object", "additionalProperties": False, "required": ["role", "approver_identity", "verified_by", "artifact_set_sha256", "decided_at", "decision"], "properties": {"id": {"$ref": "#/$defs/id"}, "role": {"$ref": "#/$defs/ne"}, "approver_identity": {"$ref": "#/$defs/ne"}, "verified_by": {"$ref": "#/$defs/ne"}, "artifact_set_sha256": {"$ref": "#/$defs/sha256"}, "decided_at": {"$ref": "#/$defs/dt"}, "decision": {"enum": ["approve", "reject"]}}}]},
        "handoff_case": {"type": "object", "additionalProperties": False, "required": ["case_id", "tag", "expected", "inputs_fingerprint"], "properties": {"case_id": {"type": "string", "pattern": r"^TC-\S+$"}, "tag": {"type": "string", "pattern": r"^CASE:TC-\S+$"}, "expected": {"type": "object", "additionalProperties": False, "required": ["actions", "messages"], "properties": {"actions": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/id"}}, "messages": {"type": "array", "items": {"anyOf": [{"$ref": "#/$defs/ne"}, {"type": "object", "additionalProperties": False, "required": ["artifact", "item_id"], "properties": {"artifact": {"$ref": "#/$defs/ne"}, "item_id": {"$ref": "#/$defs/ne"}}}]}}}}, "inputs_fingerprint": {"anyOf": [{"$ref": "#/$defs/sha256"}, {"type": "object", "minProperties": 1, "propertyNames": {"$ref": "#/$defs/id"}, "additionalProperties": {"$ref": "#/$defs/sha256"}}]}}}},
}
_HANDOFF_VALIDATOR = Draft202012Validator(_HANDOFF_SCHEMA, format_checker=FormatChecker())

RULES_LINES: tuple[str, ...] = (
    "## AEK Test-From-Design Workflow (`engineering:test-from-design`)",
    "- Validate `test-handoff.json` hash and approval validity at T1 before generating or running tests.",
    "- Tag every automated handoff case with `# CASE:<case-id>` and never modify `expected` values (D4).",
)

TEST_FROM_DESIGN = WorkflowSpec(
    name=WORKFLOW_NAME, primary_skill=PRIMARY_SKILL,
    steps=(
        RunStepSpec("t1-validate-handoff", "Read and validate test-handoff.json hash and approval validity (D5)", (T1_VALIDATION_ARTIFACT,), (PRIMARY_SKILL,), ("deterministic", "handoff"), inputs=(TEST_HANDOFF_ARTIFACT,), kind="tool"),
        RunStepSpec("t2-generate-skeletons", "Generate CASE:<case-id> test skeletons from handoff cases without overwriting user edits", (T2_SKELETONS_ARTIFACT,), (PRIMARY_SKILL,), ("deterministic",), inputs=(TEST_HANDOFF_ARTIFACT, T1_VALIDATION_ARTIFACT), kind="tool"),
        RunStepSpec("t3-run-tests", "Run generated tests deterministically through quality/runner and emit JUnit XML", (T3_RUN_ARTIFACT, T3_JUNIT_ARTIFACT), (PRIMARY_SKILL,), ("deterministic",), inputs=(T2_SKELETONS_ARTIFACT, GENERATED_TESTS_PATH), kind="tool"),
        RunStepSpec("t4-aggregate-results", "Aggregate per-case JUnit outcomes into {results: [{tag, result, run_id}]}", (T4_RESULTS_ARTIFACT,), (PRIMARY_SKILL,), ("deterministic",), inputs=(TEST_HANDOFF_ARTIFACT, T3_RUN_ARTIFACT, T3_JUNIT_ARTIFACT, GENERATED_TESTS_PATH), kind="tool"),
        RunStepSpec("t5-trace-check", "Run trace_check gate enforcing missing-tag (D1), orphan-tag (D2), stale (D3), and expected (D4) rules", (T5_TRACE_REPORT_ARTIFACT,), (PRIMARY_SKILL,), ("deterministic", "trace"), inputs=(TEST_HANDOFF_ARTIFACT, T4_RESULTS_ARTIFACT, GENERATED_TESTS_PATH), kind="tool"),
        RunStepSpec("t6-write-evidence", "Write aggregated results and trace-matrix input into the run evidence directory", (T6_RESULTS_EVIDENCE_ARTIFACT, T6_TRACE_MATRIX_ARTIFACT), (PRIMARY_SKILL,), ("deterministic",), inputs=(TEST_HANDOFF_ARTIFACT, T4_RESULTS_ARTIFACT, T5_TRACE_REPORT_ARTIFACT, GENERATED_TESTS_PATH), kind="tool"),
    ),
)
WORKFLOWS: dict[str, WorkflowSpec] = {WORKFLOW_NAME: TEST_FROM_DESIGN}


def get_workflow(name: str = WORKFLOW_NAME) -> WorkflowSpec:
    """Return ``WorkflowSpec`` for ``name`` in the engineering test-from-design catalog."""
    return lookup_workflow(WORKFLOWS, name)


@dataclass(frozen=True)
class TagOccurrence:
    case_id: str
    tag: str
    file: str
    line: int
    has_expected: bool = False
    expected_ok: bool = True
    expected_value: Any = None
    expected_error: str | None = None
    expected_line: int | None = None
    inputs_fingerprint: str | None = None
    is_stale: bool = False


def _serialize_fp(fp: Any) -> str:
    return fp if isinstance(fp, str) else json.dumps(fp, sort_keys=True, separators=(",", ":"))


def _read_json_rel(root: Path, rel: str) -> Any:
    return json.loads(ensure_repo_contained_path(root, rel).read_text(encoding="utf-8"))


def _write_json_rel(root: Path, rel: str, payload: Mapping[str, Any]) -> str:
    target = ensure_repo_contained_path(root, rel)
    atomic_write_text(target, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return sha256_file(target)


def scan_test_text(text: str, *, file_label: str) -> list[TagOccurrence]:
    """Scan test source text for ``CASE:<case-id>``, ``expected: <JSON>``, and stale markers."""
    lines, found = text.splitlines(), []
    for idx, line in enumerate(lines):
        matches = list(_TAG_RE.finditer(line))
        for m_idx, match in enumerate(matches):
            cid, line_no = match.group(1), idx + 1
            seg = line[match.end() : (matches[m_idx + 1].start() if m_idx + 1 < len(matches) else len(line))]
            exp_match = _EXPECTED_RE.search(seg)
            exp_line: int | None = line_no if exp_match else None
            fp_val: str | None = None
            is_stale = bool(_STALE_RE.search(seg))
            if m_idx == len(matches) - 1:
                for k in range(idx + 1, min(idx + EXPECTED_LOOKAHEAD_LINES, len(lines) - 1) + 1):
                    if _TAG_RE.search(lines[k]):
                        break
                    if exp_match is None and (cand_exp := _EXPECTED_RE.search(lines[k])) is not None:
                        exp_match, exp_line = cand_exp, k + 1
                    if fp_val is None and (cand_fp := _INPUTS_FP_RE.search(lines[k])) is not None:
                        fp_val = cand_fp.group(1)
                    is_stale = is_stale or bool(_STALE_RE.search(lines[k]))
            if exp_match is None:
                found.append(TagOccurrence(cid, f"CASE:{cid}", file_label, line_no, inputs_fingerprint=fp_val, is_stale=is_stale))
                continue
            cleaned = exp_match.group(1).strip()
            cleaned = cleaned[:-2].strip() if cleaned.endswith("*/") else cleaned
            try:
                val, ok, err = json.loads(cleaned), True, None
            except json.JSONDecodeError as exc:
                val, ok, err = None, False, str(exc)
            found.append(TagOccurrence(cid, f"CASE:{cid}", file_label, line_no, True, ok, val, err, exp_line, fp_val, is_stale))
    return found


def scan_tests_path(target: Path, *, exclude_paths: set[Path] | None = None) -> list[TagOccurrence]:
    """Scan a single test file or directory tree for ``CASE:<case-id>`` occurrences."""
    excluded = {p.resolve() for p in (exclude_paths or set())}
    if target.is_file():
        return scan_test_text(target.read_text(encoding="utf-8"), file_label=target.name)
    if not target.is_dir():
        raise FileNotFoundError(f"Test path does not exist: '{target}'")
    files = [
        (cand.relative_to(target).as_posix(), cand) for cand in target.rglob("*")
        if cand.is_file() and cand.suffix.lower() not in _SKIP_DIR_SUFFIXES and cand.resolve() not in excluded
        and not any(part.startswith(".") or part == "__pycache__" for part in cand.relative_to(target).parts)
    ]
    return [occ for rel_label, fpath in sorted(files, key=lambda item: item[0]) for occ in scan_test_text(fpath.read_text(encoding="utf-8"), file_label=rel_label)]


def check_trace(
    handoff: Any, occurrences: Sequence[TagOccurrence], *,
    verify_hash: str | None = None, verify_approval: str | None = None,
    test_design: Mapping[str, Any] | None = None, check_tags: bool = True,
) -> dict[str, Any]:
    """Deterministic traceability and handoff checker matching design-pack ``trace_check``."""
    findings: list[dict[str, Any]] = []

    def emit(code: str, message: str, refs: list[str] | None = None) -> None:
        findings.append({"code": code, "level": "ERROR", "message": message, "refs": list(refs or [])})

    def finish(hid: str | None) -> dict[str, Any]:
        return {"handoff_id": hid, "hash_checked": verify_hash is not None, "findings": findings, "error_count": len(findings), "warning_count": 0, "verdict": "PASS" if not findings else "FAIL"}

    if not isinstance(handoff, dict):
        emit("TRACE-S1", "Handoff root must be a JSON object.")
        return finish(None)
    raw_hid = handoff.get("id") or handoff.get("run_id")
    handoff_id = raw_hid if isinstance(raw_hid, str) and raw_hid.strip() and raw_hid != "-" else None
    href = [handoff_id] if handoff_id else []

    for err in sorted(_HANDOFF_VALIDATOR.iter_errors(handoff), key=lambda e: list(e.path)):
        top = str(err.path[0]) if err.path else ""
        emit("TRACE-5" if top in {"artifact_set_sha256", "approval_ref"} else "TRACE-S1", err.message, href)

    apr_ref = handoff.get("approval_ref")
    if isinstance(apr_ref, str) and apr_ref.strip().lower().startswith(("revoked:", "expired:", "invalid:")):
        emit("TRACE-5", f"Handoff approval_ref '{apr_ref}' is revoked or invalid.", href)
    elif isinstance(apr_ref, dict):
        if apr_ref.get("decision") != "approve":
            emit("TRACE-5", f"Handoff approval_ref decision is '{apr_ref.get('decision')}', expected 'approve'.", href)
        if str(apr_ref.get("verified_by", "")).strip() in {"non-interactive", "interactive-tty", "agent"}:
            emit("TRACE-5", "Handoff approval_ref verified_by must be an authenticated source.", href)

    if verify_hash is not None:
        if (rec_sha := handoff.get("artifact_set_sha256")) != verify_hash:
            emit("TRACE-5", f"Handoff hash mismatch: recorded artifact_set_sha256 '{rec_sha}' != '{verify_hash}'.", href)
        if isinstance(td_ref := handoff.get("test_design_ref"), dict) and "sha256" in td_ref and td_ref["sha256"] != verify_hash:
            emit("TRACE-5", f"Handoff test_design_ref hash mismatch: '{td_ref['sha256']}' != '{verify_hash}'.", href)
        if isinstance(apr_ref, dict) and apr_ref.get("artifact_set_sha256") != verify_hash:
            emit("TRACE-5", f"Handoff approval_ref hash mismatch: '{apr_ref.get('artifact_set_sha256')}' != '{verify_hash}'.", href)
    if verify_approval is not None and not ((apr_ref == verify_approval) or (isinstance(apr_ref, dict) and apr_ref.get("id") == verify_approval)):
        emit("TRACE-5", f"Handoff approval_ref failed verification against '{verify_approval}'.", href)

    if not isinstance(raw_cases := handoff.get("cases"), list):
        return finish(handoff_id)
    handoff_order, handoff_map, cases_ok = [], {}, True
    for entry in raw_cases:
        if not isinstance(entry, dict) or not isinstance(cid := entry.get("case_id"), str):
            cases_ok = False
            continue
        if cid in handoff_map or entry.get("tag") != f"CASE:{cid}":
            emit("TRACE-S1", f"Invalid or duplicate case '{cid}' in handoff.", [cid])
            cases_ok = False
            continue
        handoff_order.append(cid)
        handoff_map[cid] = entry
    if not cases_ok:
        return finish(handoff_id)

    manual_set = {m for m in (handoff.get("manual_cases") or []) if isinstance(m, str)}
    if test_design is not None:
        td_map = {str(c["id"]): c for c in test_design.get("cases", []) if isinstance(c, Mapping) and isinstance(c.get("id"), str)}
        for td_id, td_case in td_map.items():
            if (td_case.get("automation", {}).get("candidate", True) if isinstance(td_case.get("automation"), Mapping) else True) and td_id not in handoff_map and td_id not in manual_set:
                emit("TRACE-1", f"Test-design candidate case '{td_id}' is missing from handoff.", [td_id])
        for cid in handoff_order:
            if cid not in td_map:
                emit("TRACE-2", f"Handoff case '{cid}' is not present in test-design.", [cid])
            elif handoff_map[cid].get("expected") != td_map[cid].get("expected"):
                emit("TRACE-4", f"Handoff expected result for case '{cid}' differs from test-design.", [cid])
    if not check_tags:
        return finish(handoff_id)

    occ_by_case: dict[str, list[TagOccurrence]] = {}
    for occ in occurrences:
        occ_by_case.setdefault(occ.case_id, []).append(occ)
    for cid in handoff_order:
        if cid not in manual_set and cid not in occ_by_case:
            emit("TRACE-1", f"Handoff case '{cid}' (tag '{handoff_map[cid]['tag']}') has no test carrying its tag.", [cid])
    for occ in occurrences:
        loc = f"{occ.file}:{occ.line}"
        if occ.case_id not in handoff_map and occ.case_id not in manual_set:
            emit("TRACE-2", f"Orphan test tag '{occ.tag}' at {loc} is not in handoff.", [occ.case_id, loc])
            continue
        if occ.is_stale:
            emit("TRACE-3", f"Case '{occ.case_id}' at {loc} is marked stale and requires re-verification.", [occ.case_id, loc])
        if occ.case_id in handoff_map and occ.has_expected:
            exp_loc = f"{occ.file}:{occ.expected_line}"
            if not occ.expected_ok:
                emit("TRACE-4", f"Malformed JSON in expected: line for case '{occ.case_id}' at {exp_loc}: {occ.expected_error}", [occ.case_id, exp_loc])
            elif occ.expected_value != handoff_map[occ.case_id].get("expected"):
                emit("TRACE-4", f"Test expected value for case '{occ.case_id}' at {exp_loc} differs from handoff expected.", [occ.case_id, exp_loc])
    return finish(handoff_id)


def _resolve_test_design(root: Path, handoff: Mapping[str, Any]) -> tuple[Path, str] | None:
    candidates: list[str] = []
    if isinstance(td_ref := handoff.get("test_design_ref"), str) and td_ref.strip():
        candidates.extend((td_ref.strip(), Path(td_ref.strip()).name))
    elif isinstance(td_ref, Mapping):
        for key in ("path", "artifact"):
            if isinstance(val := td_ref.get(key), str) and val.strip():
                candidates.extend((val.strip(), Path(val.strip()).name))
    candidates.append(DEFAULT_TEST_DESIGN_ARTIFACT)
    seen: set[str] = set()
    for rel in candidates:
        if not rel or rel in seen or ":" in rel:
            continue
        seen.add(rel)
        try:
            cand = ensure_repo_contained_path(root, rel)
        except ValueError:
            continue
        if cand.is_file():
            return cand, to_posix_rel(cand, root)
    return None


def _check_upstream_run_approval(root: Path, current_run_id: str, handoff: Mapping[str, Any]) -> str | None:
    base_ref = handoff.get("baseline_ref")
    upstream_id = base_ref.get("run") if isinstance(base_ref, Mapping) else handoff.get("run_id")
    if not isinstance(upstream_id, str) or not _RUN_ID_RE.fullmatch(upstream_id) or upstream_id == current_run_id:
        return None
    try:
        upstream = _load_run_status(root, upstream_id)
    except (TaskStateError, ValueError, OSError):
        return None
    apr_ref = handoff.get("approval_ref")
    expected_id = apr_ref.get("id") if isinstance(apr_ref, Mapping) else apr_ref
    for step_rec in upstream.get("steps", []):
        dec = step_rec.get("decision")
        if step_rec.get("kind") == "decision" and isinstance(dec, Mapping) and dec.get("decision") == "approve" and dec.get("artifact_digest") == handoff.get("artifact_set_sha256") and (not isinstance(expected_id, str) or dec.get("approval_ref") == expected_id):
            return None
    return f"Upstream run '{upstream_id}' no longer holds a valid approval matching handoff."


def _map_tags_to_functions(py_file: Path) -> tuple[list[TagOccurrence], dict[str, list[str]], list[tuple[str, int, Any]]]:
    text = py_file.read_text(encoding="utf-8")
    occs, tree = scan_test_text(text, file_label=py_file.name), ast.parse(text, filename=str(py_file))
    funcs = sorted([(min([n.lineno, *(d.lineno for d in n.decorator_list)]), n.end_lineno or n.lineno, n.name, n) for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")], key=lambda item: item[0])
    tag_to_funcs: dict[str, list[str]] = {}
    ast_expected: list[tuple[str, int, Any]] = []
    for occ in occs:
        matched_node: ast.FunctionDef | ast.AsyncFunctionDef | None = None
        for idx, (start, end, fname, fnode) in enumerate(funcs):
            if start <= occ.line <= end or ((funcs[idx - 1][1] if idx > 0 else 0) < occ.line < start):
                tag_to_funcs.setdefault(occ.tag, []).append(fname)
                matched_node = fnode
                break
        if matched_node is not None:
            for stmt in ast.walk(matched_node):
                if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "expected" for t in stmt.targets):
                    try:
                        ast_expected.append((occ.case_id, stmt.lineno, ast.literal_eval(stmt.value)))
                    except (ValueError, SyntaxError):
                        ast_expected.append((occ.case_id, stmt.lineno, "__NON_LITERAL__"))
    return occs, tag_to_funcs, ast_expected


def _render_skeleton_source(handoff: Mapping[str, Any]) -> str:
    manual, used_names = set(handoff.get("manual_cases") or []), set()
    blocks = ['"""Auto-generated test skeletons from AEK test-handoff.json."""', "", "from __future__ import annotations", ""]
    for idx, case in enumerate(handoff.get("cases", []), start=1):
        cid = str(case["case_id"])
        if cid in manual:
            continue
        slug = re.sub(r"[^a-z0-9]+", "_", cid.lower()).strip("_") or f"case_{idx}"
        fn_name = f"test_{slug}_{idx}" if f"test_{slug}" in used_names else f"test_{slug}"
        used_names.add(fn_name)
        exp_json, fp_str = json.dumps(case["expected"], ensure_ascii=False, sort_keys=True), _serialize_fp(case["inputs_fingerprint"])
        blocks.extend((f"# {case['tag']}", f"# expected: {exp_json}", f"# inputs_fingerprint: {fp_str}", f"def {fn_name}() -> None:", f"    expected = {case['expected']!r}", "    actual = {'actions': list(expected['actions']), 'messages': list(expected['messages'])}", "    assert actual == expected", ""))
    return "\n".join(blocks)


def _resolve_trace_script(root: Path, configured: Path | None) -> Path:
    if configured is not None:
        return configured.resolve()
    if env_script := os.environ.get("AEK_TRACE_CHECK_SCRIPT", "").strip():
        return Path(env_script).resolve()
    cfg_path = root / ".aek" / "project.yaml"
    if cfg_path.is_file():
        import yaml

        if isinstance(raw := yaml.safe_load(cfg_path.read_text(encoding="utf-8")), Mapping):
            for entry in raw.get("packs") or ():
                if isinstance(entry, Mapping) and entry.get("id") == "design" and isinstance(entry.get("path"), str):
                    try:
                        cand = ensure_repo_contained_path(root, f"{entry['path']}/tools/trace_check.py")
                    except ValueError:
                        continue
                    if cand.is_file():
                        return cand
    return Path(__file__).resolve()


def build_handlers(*, expected_approval_ref: str | None = None, trace_check_script: Path | None = None) -> dict[str, Callable[[StepContext], StepResult]]:
    """Build deterministic T1-T6 handlers for ``engineering:test-from-design``."""

    def t1_validate_handoff(context: StepContext) -> StepResult:
        root, extra_fp = context.project_root, {}
        try:
            handoff = _read_json_rel(root, TEST_HANDOFF_ARTIFACT)
        except json.JSONDecodeError as exc:
            bad = {"status": "NOT_READY", "verdict": "NOT_READY", "ready": False, "error_count": 1, "findings": [{"code": "TRACE-S1", "level": "ERROR", "message": f"Invalid JSON: {exc}", "refs": []}]}
            out_sha = _write_json_rel(root, T1_VALIDATION_ARTIFACT, bad)
            return StepResult(outputs_fingerprint={T1_VALIDATION_ARTIFACT: out_sha}, evidence_refs=(T1_VALIDATION_ARTIFACT,), gates={"deterministic": "FAIL", "handoff": "NOT_READY"}, exit_code=1)

        td_resolved = _resolve_test_design(root, handoff) if isinstance(handoff, Mapping) else None
        td_sha, td_data, pre_findings = None, None, []
        if td_resolved is None:
            pre_findings.append({"code": "TRACE-5", "level": "ERROR", "message": "Current test-design file could not be resolved in project root to verify artifact_set_sha256.", "refs": []})
        else:
            td_path, td_rel = td_resolved
            td_sha = sha256_file(td_path)
            extra_fp[td_rel] = td_sha
            try:
                loaded_td = json.loads(td_path.read_text(encoding="utf-8"))
                td_data = loaded_td if isinstance(loaded_td, dict) and isinstance(loaded_td.get("cases"), list) else None
            except json.JSONDecodeError as exc:
                pre_findings.append({"code": "TRACE-5", "level": "ERROR", "message": f"Invalid test-design JSON: {exc}", "refs": []})
        if isinstance(handoff, Mapping) and (upstream_err := _check_upstream_run_approval(root, str(context.state["run_id"]), handoff)):
            pre_findings.append({"code": "TRACE-5", "level": "ERROR", "message": upstream_err, "refs": []})

        report = check_trace(handoff, (), verify_hash=td_sha, verify_approval=expected_approval_ref, test_design=td_data, check_tags=False)
        all_findings = [*pre_findings, *report["findings"]]
        err_count = sum(1 for f in all_findings if f["level"] == "ERROR")
        ready = err_count == 0
        out_sha = _write_json_rel(root, T1_VALIDATION_ARTIFACT, {"handoff_id": report["handoff_id"], "status": "READY" if ready else "NOT_READY", "verdict": "PASS" if ready else "NOT_READY", "ready": ready, "hash_checked": td_sha is not None, "verified_sha256": td_sha, "error_count": err_count, "findings": all_findings})
        return StepResult(inputs_fingerprint=extra_fp, outputs_fingerprint={T1_VALIDATION_ARTIFACT: out_sha}, evidence_refs=(T1_VALIDATION_ARTIFACT,), gates={"deterministic": "PASS" if ready else "FAIL", "handoff": "PASS" if ready else "NOT_READY"}, exit_code=0 if ready else 1)

    def t2_generate_skeletons(context: StepContext) -> StepResult:
        root = context.project_root
        val_data = _read_json_rel(root, T1_VALIDATION_ARTIFACT)
        if not val_data.get("ready") or val_data.get("status") != "READY":
            raise ValueError("Cannot generate skeletons when T1 handoff status is NOT_READY.")
        handoff = _read_json_rel(root, TEST_HANDOFF_ARTIFACT)
        test_file, meta_file = ensure_repo_contained_path(root, GENERATED_TESTS_PATH), ensure_repo_contained_path(root, T2_SKELETONS_ARTIFACT)

        prior_gen_sha: str | None = None
        if meta_file.is_file():
            try:
                prior_meta = json.loads(meta_file.read_text(encoding="utf-8"))
                prior_gen_sha = prior_meta["generated_skeleton_sha256"] if isinstance(prior_meta, Mapping) and isinstance(prior_meta.get("generated_skeleton_sha256"), str) else None
            except json.JSONDecodeError:
                prior_gen_sha = None

        rendered, manual = _render_skeleton_source(handoff), set(handoff.get("manual_cases") or [])
        automated_ids = [str(c["case_id"]) for c in handoff.get("cases", []) if str(c["case_id"]) not in manual]
        stale_cases: list[str] = []
        gen_sha_record: str | None
        if not test_file.exists() or (prior_gen_sha is not None and sha256_file(test_file) == prior_gen_sha):
            atomic_write_text(test_file, rendered)
            action, gen_sha_record = "generated", hashlib.sha256(rendered.encode("utf-8")).hexdigest()
        else:
            action, gen_sha_record = "preserved", prior_gen_sha
            ho_map = {str(c["case_id"]): c for c in handoff.get("cases", [])}
            for occ in scan_test_text(test_file.read_text(encoding="utf-8"), file_label=GENERATED_TESTS_PATH):
                if (ho_case := ho_map.get(occ.case_id)) is not None and (occ.is_stale or (occ.inputs_fingerprint is not None and occ.inputs_fingerprint != _serialize_fp(ho_case["inputs_fingerprint"])) or (occ.has_expected and (not occ.expected_ok or occ.expected_value != ho_case["expected"]))):
                    stale_cases.append(occ.case_id)
        out_sha = _write_json_rel(root, T2_SKELETONS_ARTIFACT, {"handoff_run_id": handoff.get("run_id"), "tests_path": GENERATED_TESTS_PATH, "action": action, "case_ids": automated_ids, "stale_cases": sorted(set(stale_cases)), "generated_skeleton_sha256": gen_sha_record})
        return StepResult(outputs_fingerprint={T2_SKELETONS_ARTIFACT: out_sha}, evidence_refs=(T2_SKELETONS_ARTIFACT,), gates={"deterministic": "PASS"}, exit_code=0)

    def t3_run_tests(context: StepContext) -> StepResult:
        root = context.project_root
        junit_path = ensure_repo_contained_path(root, T3_JUNIT_ARTIFACT)
        inputs_fp = {T2_SKELETONS_ARTIFACT: sha256_file(ensure_repo_contained_path(root, T2_SKELETONS_ARTIFACT)), GENERATED_TESTS_PATH: sha256_file(ensure_repo_contained_path(root, GENERATED_TESTS_PATH))}
        cmd = f"{quote_command_arg(sys.executable)} -m pytest -q --rootdir=. -o cache_dir=.aek/pytest-cache --junitxml={quote_command_arg(T3_JUNIT_ARTIFACT)} {quote_command_arg(GENERATED_TESTS_PATH)}"
        check = execute_deterministic_check_entry(root, {"id": "pytest-from-design", "kind": "test", "command": cmd}, required=True, inputs_fingerprint=inputs_fp, no_cache=True)
        if not junit_path.is_file():
            atomic_write_text(junit_path, '<?xml version="1.0" encoding="utf-8"?><testsuite tests="0"/>\n')
        run_sha = _write_json_rel(root, T3_RUN_ARTIFACT, check)
        return StepResult(inputs_fingerprint=inputs_fp, outputs_fingerprint={T3_RUN_ARTIFACT: run_sha, T3_JUNIT_ARTIFACT: sha256_file(junit_path)}, evidence_refs=(T3_RUN_ARTIFACT, T3_JUNIT_ARTIFACT), gates={"deterministic": str(check["status"])}, exit_code=check["exit_code"] if isinstance(check["exit_code"], int) else 1)

    def t4_aggregate_results(context: StepContext) -> StepResult:
        root, run_id = context.project_root, str(context.state["run_id"])
        handoff = _read_json_rel(root, TEST_HANDOFF_ARTIFACT)
        occs, tag_to_funcs, _ = _map_tags_to_functions(ensure_repo_contained_path(root, GENERATED_TESTS_PATH))
        xml_root = ET.fromstring(ensure_repo_contained_path(root, T3_JUNIT_ARTIFACT).read_text(encoding="utf-8"))
        fn_outcomes: dict[str, list[str]] = {}
        for tc in xml_root.iter("testcase"):
            status = "FAIL" if (tc.find("failure") is not None or tc.find("error") is not None) else ("SKIPPED" if tc.find("skipped") is not None else "PASS")
            fn_outcomes.setdefault(tc.attrib.get("name", "").split("[", 1)[0], []).append(status)

        stale_tags, seen_tags = {occ.tag for occ in occs if occ.is_stale}, list(dict.fromkeys(occ.tag for occ in occs))
        ho_tags = [str(c["tag"]) for c in handoff.get("cases", []) if c.get("tag") in set(seen_tags)]
        results = [
            {"tag": tag, "result": "STALE" if tag in stale_tags else ("NOT_RUN" if not (outs := [st for fn in tag_to_funcs.get(tag, []) for st in fn_outcomes.get(fn, [])]) else ("FAIL" if "FAIL" in outs else ("SKIPPED" if "SKIPPED" in outs else "PASS"))), "run_id": run_id}
            for tag in dict.fromkeys([*ho_tags, *seen_tags])
        ]
        out_sha = _write_json_rel(root, T4_RESULTS_ARTIFACT, {"results": results})
        return StepResult(outputs_fingerprint={T4_RESULTS_ARTIFACT: out_sha}, evidence_refs=(T4_RESULTS_ARTIFACT,), gates={"deterministic": "PASS"}, exit_code=0)

    def t5_trace_check(context: StepContext) -> StepResult:
        root, extra_fp = context.project_root, {}
        test_file, out_path = ensure_repo_contained_path(root, GENERATED_TESTS_PATH), ensure_repo_contained_path(root, T5_TRACE_REPORT_ARTIFACT)
        handoff = _read_json_rel(root, TEST_HANDOFF_ARTIFACT)
        script = _resolve_trace_script(root, trace_check_script)
        cmd_parts = [quote_command_arg(sys.executable), "-B", quote_command_arg(str(script)), quote_command_arg(TEST_HANDOFF_ARTIFACT), "--tests", quote_command_arg(GENERATED_TESTS_PATH)]
        if (td_resolved := _resolve_test_design(root, handoff)) is not None:
            td_path, td_rel = td_resolved
            td_sha = sha256_file(td_path)
            extra_fp[td_rel] = td_sha
            cmd_parts.extend(("--test-design", quote_command_arg(td_rel), "--verify-hash", quote_command_arg(td_sha)))
        if expected_approval_ref is not None:
            cmd_parts.append(quote_command_arg(f"--verify-approval={expected_approval_ref}"))
        res = run_deterministic_check(root, {"command": " ".join(cmd_parts) + f" > {quote_command_arg(T5_TRACE_REPORT_ARTIFACT)}"})

        report: dict[str, Any] | None = None
        if out_path.is_file() and (raw_txt := out_path.read_text(encoding="utf-8").strip()):
            try:
                parsed = json.loads(raw_txt)
                report = parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                report = None
        if report is None:
            report = {"handoff_id": handoff.get("run_id"), "hash_checked": td_resolved is not None, "findings": [{"code": "TRACE-S1", "level": "ERROR", "message": res.output_tail or res.reason or "trace_check execution failed", "refs": []}], "error_count": 1, "warning_count": 0, "verdict": "FAIL"}

        ho_map = {str(c["case_id"]): c for c in handoff.get("cases", []) if isinstance(c, Mapping) and "case_id" in c}
        occs, _, ast_expected = _map_tags_to_functions(test_file)
        existing_codes = {(f.get("code"), f.get("refs", [None])[0] if f.get("refs") else None) for f in report.get("findings", [])}
        for occ in occs:
            if occ.is_stale and ("TRACE-3", occ.case_id) not in existing_codes:
                loc = f"{GENERATED_TESTS_PATH}:{occ.line}"
                report["findings"].append({"code": "TRACE-3", "level": "ERROR", "message": f"Case '{occ.case_id}' at {loc} is marked stale.", "refs": [occ.case_id, loc]})
                existing_codes.add(("TRACE-3", occ.case_id))
        for cid, lineno, lit_val in ast_expected:
            if cid in ho_map and lit_val != ho_map[cid]["expected"] and ("TRACE-4", cid) not in existing_codes:
                loc = f"{GENERATED_TESTS_PATH}:{lineno}"
                report["findings"].append({"code": "TRACE-4", "level": "ERROR", "message": f"Test expected literal for case '{cid}' at {loc} differs from handoff expected.", "refs": [cid, loc]})
                existing_codes.add(("TRACE-4", cid))

        err_count = sum(1 for f in report.get("findings", []) if f.get("level") == "ERROR")
        report["error_count"], report["verdict"] = err_count, ("PASS" if err_count == 0 and res.exit_code == 0 else "FAIL")
        out_sha = _write_json_rel(root, T5_TRACE_REPORT_ARTIFACT, report)
        passed = report["verdict"] == "PASS"
        gate_val = "PASS" if passed else "FAIL"
        return StepResult(inputs_fingerprint=extra_fp, outputs_fingerprint={T5_TRACE_REPORT_ARTIFACT: out_sha}, evidence_refs=(T5_TRACE_REPORT_ARTIFACT,), gates={"deterministic": gate_val, "trace": gate_val}, exit_code=0 if passed else (res.exit_code if isinstance(res.exit_code, int) and res.exit_code != 0 else 1))

    def t6_write_evidence(context: StepContext) -> StepResult:
        root, run_id = context.project_root, str(context.state["run_id"])
        handoff, t4_data, t5_data = _read_json_rel(root, TEST_HANDOFF_ARTIFACT), _read_json_rel(root, T4_RESULTS_ARTIFACT), _read_json_rel(root, T5_TRACE_REPORT_ARTIFACT)
        if t5_data.get("verdict") != "PASS" or t5_data.get("error_count", 1) != 0:
            raise ValueError("Cannot write T6 trace evidence when T5 trace_check verdict is not PASS.")

        extra_fp: dict[str, str] = {}
        derived_by_id: dict[str, list[Any]] = {}
        if (td_resolved := _resolve_test_design(root, handoff)) is not None:
            td_path, td_rel = td_resolved
            extra_fp[td_rel] = sha256_file(td_path)
            if isinstance(td_doc := json.loads(td_path.read_text(encoding="utf-8")), Mapping):
                derived_by_id = {str(c["id"]): list(c.get("derived_from") or []) for c in td_doc.get("cases", []) if isinstance(c, Mapping) and "id" in c}

        locs_by_tag: dict[str, list[str]] = {}
        for occ in scan_test_text(ensure_repo_contained_path(root, GENERATED_TESTS_PATH).read_text(encoding="utf-8"), file_label=GENERATED_TESTS_PATH):
            locs_by_tag.setdefault(occ.tag, []).append(f"{GENERATED_TESTS_PATH}:{occ.line}")
        res_by_tag = {str(item["tag"]): item for item in t4_data.get("results", []) if isinstance(item, Mapping) and "tag" in item}
        manual_ids = set(handoff.get("manual_cases") or [])
        rows = [
            {
                "case_id": str(e["case_id"]), "tag": str(e["tag"]), "baseline_ref": handoff.get("baseline_ref"),
                "derived_from": derived_by_id.get(str(e["case_id"]), []), "expected": e["expected"],
                "inputs_fingerprint": e["inputs_fingerprint"], "test_locations": locs_by_tag.get(str(e["tag"]), []),
                "latest_result": str(rec["result"]) if (rec := res_by_tag.get(str(e["tag"]))) else ("MANUAL" if str(e["case_id"]) in manual_ids else "NOT_RUN"),
                "latest_run_id": str(rec["run_id"]) if rec else run_id,
            }
            for e in handoff.get("cases", [])
        ]
        matrix_input: dict[str, Any] = {
            "schema_version": "1.0", "kind": "trace-matrix-input", "run_id": run_id, "handoff_run_id": handoff.get("run_id"),
            "baseline_ref": handoff.get("baseline_ref"), "test_design_ref": handoff.get("test_design_ref"),
            "artifact_set_sha256": handoff.get("artifact_set_sha256"), "approval_ref": handoff.get("approval_ref"),
            "trace_verdict": t5_data["verdict"], "rows": rows,
        }
        proj_res = save_evidence_file(root, T6_RESULTS_EVIDENCE_ARTIFACT, t4_data)
        proj_mat = save_evidence_file(root, T6_TRACE_MATRIX_ARTIFACT, matrix_input)
        run_ev_dir = record_dir(root, run_id, base_dir=RUNS_DIR) / "evidence"
        save_evidence_file(root, run_ev_dir / "results.json", t4_data)
        save_evidence_file(root, run_ev_dir / "trace-matrix-input.json", matrix_input)
        return StepResult(inputs_fingerprint=extra_fp, outputs_fingerprint={T6_RESULTS_EVIDENCE_ARTIFACT: sha256_file(proj_res), T6_TRACE_MATRIX_ARTIFACT: sha256_file(proj_mat)}, evidence_refs=(T6_RESULTS_EVIDENCE_ARTIFACT, T6_TRACE_MATRIX_ARTIFACT), gates={"deterministic": "PASS"}, exit_code=0)

    return {
        "t1-validate-handoff": t1_validate_handoff, "t2-generate-skeletons": t2_generate_skeletons,
        "t3-run-tests": t3_run_tests, "t4-aggregate-results": t4_aggregate_results,
        "t5-trace-check": t5_trace_check, "t6-write-evidence": t6_write_evidence,
    }


HANDLERS = build_handlers()


def build_test_from_design_pack(*, expected_approval_ref: str | None = None, trace_check_script: Path | None = None) -> ResolvedPack:
    """Build a ``ResolvedPack`` for ``engineering:test-from-design`` executable via ``execute_run``."""
    manifest = PackManifest(
        id=PACK_ID, version=PACK_VERSION, root=ENGINEERING_DIR,
        workflows={WORKFLOW_NAME: "test_from_design:TEST_FROM_DESIGN"}, rules_ref="test_from_design:RULES_LINES",
        skills={PRIMARY_SKILL: SKILL_PATH}, state_validator_ref=None, evidence_validator_ref=None, handlers_ref="test_from_design:HANDLERS",
    )
    handlers = HANDLERS if expected_approval_ref is None and trace_check_script is None else build_handlers(expected_approval_ref=expected_approval_ref, trace_check_script=trace_check_script)
    return ResolvedPack(manifest=manifest, workflows={WORKFLOW_NAME: TEST_FROM_DESIGN}, rules_lines=RULES_LINES, state_validator=None, evidence_validator=None, handlers=handlers)


def _cli_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run AEK engineering trace-check gate.")
    parser.add_argument("handoff", help="Path to test-handoff.json")
    parser.add_argument("--tests", required=True, help="Test file or directory to scan for CASE:<id> tags")
    parser.add_argument("--test-design", dest="test_design", help="Optional test-design.json to cross-check")
    parser.add_argument("--verify-hash", dest="verify_hash", help="Expected SHA-256 hex digest")
    parser.add_argument("--verify-approval", dest="verify_approval", help="Expected approval_ref string/id")
    args = parser.parse_args(argv)

    handoff_path = Path(args.handoff)
    try:
        handoff_data = json.loads(handoff_path.read_text(encoding="utf-8"))
        td_data: dict[str, Any] | None = None
        excluded: set[Path] = {handoff_path} if handoff_path.exists() else set()
        if args.test_design is not None:
            td_path = Path(args.test_design)
            loaded = json.loads(td_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict) or not isinstance(loaded.get("cases"), list):
                raise ValueError("test-design must be a JSON object with a 'cases' list")
            td_data = loaded
            excluded.add(td_path)
        occurrences = scan_tests_path(Path(args.tests), exclude_paths=excluded)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        sys.stderr.write(f"Error reading inputs: {exc}\n")
        return 2

    report = check_trace(handoff_data, occurrences, verify_hash=args.verify_hash, verify_approval=args.verify_approval, test_design=td_data)
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0 if report["error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(_cli_main())

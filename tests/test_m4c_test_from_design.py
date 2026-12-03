"""E2E run-engine tests for ``engineering:test-from-design`` (T1-T6 and D1/D2/D3/D4/D5 gates)."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from aek.core.runs import execute_run, load_run_status
from aek.packs.engineering import test_from_design as tfd

PILOT_PACK_DIR = Path.home() / "Documents" / "Projects" / "kiokoto-design" / "design-pack"
PILOT_HANDOFF_SRC = PILOT_PACK_DIR / "examples" / "kanji-card-grid.test-handoff.json"
PILOT_TD_SRC = PILOT_PACK_DIR / "examples" / "kanji-card-grid.test-design.json"
PILOT_TRACE_SCRIPT = PILOT_PACK_DIR / "tools" / "trace_check.py"
PILOT_TD_REL = "design-pack/examples/kanji-card-grid.test-design.json"


def _build_fallback_pilot_pair() -> tuple[bytes, bytes]:
    rules = [
        ("R1", {"C1": "Y", "C2": "Y", "C3": "Y"}, ["A1", "A3"], "INFERENCE"),
        ("R2", {"C1": "Y", "C2": "Y", "C3": "N"}, ["A1", "A4"], "INFERENCE"),
        ("R3", {"C1": "Y", "C2": "N", "C3": "Y"}, ["A2", "A3"], "INFERENCE"),
        ("R4", {"C1": "Y", "C2": "N", "C3": "N"}, ["A2", "A4"], "INFERENCE"),
        ("R5", {"C1": "N", "C2": "Y", "C3": "Y"}, ["A2", "A3"], "INFERENCE"),
        ("R6", {"C1": "N", "C2": "Y", "C3": "N"}, ["A2", "A4"], "FACT"),
    ]
    dt_sha = "7e20a6a63ebfe633e355bc4e2e795fbbc079a77bf242cdbd7934372a3d668751"
    td_cases, ho_cases = [], []
    for seq, (rid, inputs, actions, status) in enumerate(rules, start=1):
        cid, expected = f"TC-DT-SCR-KANJI-01-{rid}", {"actions": actions, "messages": []}
        fp = hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        td_cases.append({"id": cid, "seq": seq, "level": "IT", "technique": ["decision_table"], "title": cid, "preconditions": [], "inputs": inputs, "expected": expected, "derived_from": [{"artifact": "DT-SCR-KANJI-01", "sha256": dt_sha, "rule": rid}], "origin": "generated", "status": status, "automation": {"candidate": True, "target": "api"}})
        ho_cases.append({"case_id": cid, "tag": f"CASE:{cid}", "expected": expected, "inputs_fingerprint": fp})
    td_bytes = (json.dumps({"schema_version": "1.0", "kind": "test-design", "level": "IT", "cases": td_cases, "excluded": []}, indent=2) + "\n").encode("utf-8")
    ho_doc = {"schema_version": "1.0", "kind": "test-handoff", "run_id": "kanji-card-grid-m4c-pilot", "baseline_ref": "bd:SCR-KANJI-GRID", "test_design_ref": PILOT_TD_REL, "artifact_set_sha256": hashlib.sha256(td_bytes).hexdigest(), "approval_ref": "approval:bd-scr-kanji-grid-v1", "cases": ho_cases, "generated_at": "2026-12-03T08:20:00Z"}
    return (json.dumps(ho_doc, indent=2) + "\n").encode("utf-8"), td_bytes


def _stage_pilot_project(project_dir: Path) -> Path:
    td_dst = project_dir / PILOT_TD_REL
    td_dst.parent.mkdir(parents=True, exist_ok=True)
    ho_dst = project_dir / tfd.TEST_HANDOFF_ARTIFACT
    if PILOT_HANDOFF_SRC.is_file() and PILOT_TD_SRC.is_file():
        shutil.copyfile(PILOT_HANDOFF_SRC, ho_dst)
        shutil.copyfile(PILOT_TD_SRC, td_dst)
    else:
        ho_bytes, td_bytes = _build_fallback_pilot_pair()
        ho_dst.write_bytes(ho_bytes)
        td_dst.write_bytes(td_bytes)
    return project_dir


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def test_pilot_e2e_t1_through_t6_completes_and_resumes(tmp_path: Path) -> None:
    assert tfd.SKILL_PATH.is_file() and tfd.get_workflow(tfd.WORKFLOW_NAME).primary_skill == "aek-test-from-design"
    proj = _stage_pilot_project(tmp_path / "pilot")
    src_ho_sha = hashlib.sha256(PILOT_HANDOFF_SRC.read_bytes()).hexdigest() if PILOT_HANDOFF_SRC.is_file() else None
    ext_script = PILOT_TRACE_SCRIPT if PILOT_TRACE_SCRIPT.is_file() else None
    pack = tfd.build_test_from_design_pack(expected_approval_ref="approval:bd-scr-kanji-grid-v1", trace_check_script=ext_script)

    state = execute_run(proj, pack, tfd.WORKFLOW_NAME, "pilot-m4c")
    assert state["status"] == "completed" and state["pack_id"] == "engineering" and state["workflow"] == "test-from-design"
    assert [(s["id"], s["status"], s["exit_code"]) for s in state["steps"]] == [
        ("t1-validate-handoff", "completed", 0), ("t2-generate-skeletons", "completed", 0),
        ("t3-run-tests", "completed", 0), ("t4-aggregate-results", "completed", 0),
        ("t5-trace-check", "completed", 0), ("t6-write-evidence", "completed", 0),
    ]
    t1_val = _load_json(proj / tfd.T1_VALIDATION_ARTIFACT)
    assert t1_val["status"] == "READY" and t1_val["verdict"] == "PASS" and t1_val["hash_checked"] is True

    gen_src = (proj / tfd.GENERATED_TESTS_PATH).read_text(encoding="utf-8")
    expected_tags = [f"CASE:TC-DT-SCR-KANJI-01-R{i}" for i in range(1, 7)]
    assert all(f"# {tag}" in gen_src for tag in expected_tags)
    t4_res = _load_json(proj / tfd.T4_RESULTS_ARTIFACT)
    assert t4_res == {"results": [{"tag": tag, "result": "PASS", "run_id": "pilot-m4c"} for tag in expected_tags]}

    t5_rep = _load_json(proj / tfd.T5_TRACE_REPORT_ARTIFACT)
    assert t5_rep["verdict"] == "PASS" and t5_rep["error_count"] == 0 and t5_rep["hash_checked"] is True
    assert _load_json(proj / state["steps"][4]["evidence_path"])["gates"] == {"deterministic": "PASS", "trace": "PASS"}

    run_ev_dir = proj / ".aek" / "runs" / "pilot-m4c" / "evidence"
    assert _load_json(proj / tfd.T6_RESULTS_EVIDENCE_ARTIFACT) == t4_res == _load_json(run_ev_dir / "results.json")
    matrix = _load_json(proj / tfd.T6_TRACE_MATRIX_ARTIFACT)
    assert _load_json(run_ev_dir / "trace-matrix-input.json") == matrix
    assert matrix["trace_verdict"] == "PASS" and len(matrix["rows"]) == 6
    assert all(r["latest_result"] == "PASS" and r["test_locations"] and r["derived_from"] for r in matrix["rows"])

    resumed = execute_run(proj, pack, tfd.WORKFLOW_NAME, "pilot-m4c")
    assert [s["completed_at"] for s in resumed["steps"]] == [s["completed_at"] for s in state["steps"]]
    assert load_run_status(proj, "pilot-m4c") == resumed
    if src_ho_sha is not None:
        assert hashlib.sha256(PILOT_HANDOFF_SRC.read_bytes()).hexdigest() == src_ho_sha

    fb_proj = tmp_path / "ci-fallback-pilot"
    (fb_proj / PILOT_TD_REL).parent.mkdir(parents=True, exist_ok=True)
    fb_ho_bytes, fb_td_bytes = _build_fallback_pilot_pair()
    (fb_proj / tfd.TEST_HANDOFF_ARTIFACT).write_bytes(fb_ho_bytes)
    (fb_proj / PILOT_TD_REL).write_bytes(fb_td_bytes)
    assert execute_run(fb_proj, tfd.build_test_from_design_pack(), tfd.WORKFLOW_NAME, "ci-fallback")["status"] == "completed"


@pytest.mark.parametrize("tamper_kind", ["hash_mismatch", "revoked_approval", "wrong_expected_approval"])
def test_d5_tampered_handoff_hash_or_invalid_approval_is_not_ready_at_t1(tmp_path: Path, tamper_kind: str) -> None:
    proj = _stage_pilot_project(tmp_path / tamper_kind)
    ho_path = proj / tfd.TEST_HANDOFF_ARTIFACT
    ho_data = _load_json(ho_path)
    expected_apr: str | None = None
    if tamper_kind == "hash_mismatch":
        ho_data["artifact_set_sha256"] = "0" * 64
    elif tamper_kind == "revoked_approval":
        ho_data["approval_ref"] = "revoked:bd-scr-kanji-grid-v1"
    else:
        expected_apr = "approval:superseded-v2"
    ho_path.write_text(json.dumps(ho_data, indent=2) + "\n", encoding="utf-8")

    state = execute_run(proj, tfd.build_test_from_design_pack(expected_approval_ref=expected_apr), tfd.WORKFLOW_NAME, f"d5-{tamper_kind}")
    assert state["status"] == "failed" and state["stop_step"] == "t1-validate-handoff"
    assert [s["status"] for s in state["steps"]] == ["failed", *(["pending"] * 5)]
    assert not (proj / tfd.GENERATED_TESTS_PATH).exists()
    t1_val = _load_json(proj / tfd.T1_VALIDATION_ARTIFACT)
    assert t1_val["status"] == "NOT_READY" and t1_val["verdict"] == "NOT_READY"
    assert any(f["code"] == "TRACE-5" and f["level"] == "ERROR" for f in t1_val["findings"])
    assert _load_json(proj / state["steps"][0]["evidence_path"])["gates"]["handoff"] == "NOT_READY"


def test_d1_missing_generated_test_for_case_fails_t5_gate(tmp_path: Path) -> None:
    proj = _stage_pilot_project(tmp_path / "d1")
    pack = tfd.build_test_from_design_pack()
    assert execute_run(proj, pack, tfd.WORKFLOW_NAME, "d1-run")["status"] == "completed"

    test_file = proj / tfd.GENERATED_TESTS_PATH
    pruned, sep, _ = test_file.read_text(encoding="utf-8").partition("# CASE:TC-DT-SCR-KANJI-01-R6")
    assert sep and "CASE:TC-DT-SCR-KANJI-01-R6" not in pruned
    test_file.write_text(pruned, encoding="utf-8")

    state = execute_run(proj, pack, tfd.WORKFLOW_NAME, "d1-run")
    assert state["status"] == "failed" and state["stop_step"] == "t5-trace-check"
    assert [s["status"] for s in state["steps"][:4]] == ["completed"] * 4 and state["steps"][4]["status"] == "failed"
    t5_rep = _load_json(proj / tfd.T5_TRACE_REPORT_ARTIFACT)
    assert t5_rep["verdict"] == "FAIL" and any(f["code"] == "TRACE-1" and "TC-DT-SCR-KANJI-01-R6" in f["refs"] for f in t5_rep["findings"])
    assert _load_json(proj / state["steps"][4]["evidence_path"])["gates"]["trace"] == "FAIL"


@pytest.mark.parametrize("mode", ["comment_expected", "python_literal_expected"])
def test_d4_tampered_expected_in_generated_test_fails_t5_gate(tmp_path: Path, mode: str) -> None:
    proj = _stage_pilot_project(tmp_path / f"d4-{mode}")
    pack = tfd.build_test_from_design_pack()
    assert execute_run(proj, pack, tfd.WORKFLOW_NAME, "d4-run")["status"] == "completed"

    test_file = proj / tfd.GENERATED_TESTS_PATH
    src = test_file.read_text(encoding="utf-8")
    old_s = '# CASE:TC-DT-SCR-KANJI-01-R2\n# expected: {"actions": ["A1", "A4"], "messages": []}' if mode == "comment_expected" else "def test_tc_dt_scr_kanji_01_r2() -> None:\n    expected = {'actions': ['A1', 'A4'], 'messages': []}"
    tampered = src.replace(old_s, old_s.replace("A1", "A9").replace("A4", "A9"), 1)
    assert tampered != src
    test_file.write_text(tampered, encoding="utf-8")

    state = execute_run(proj, pack, tfd.WORKFLOW_NAME, "d4-run")
    assert state["status"] == "failed" and state["stop_step"] == "t5-trace-check"
    t5_rep = _load_json(proj / tfd.T5_TRACE_REPORT_ARTIFACT)
    assert t5_rep["verdict"] == "FAIL" and any(f["code"] == "TRACE-4" and "TC-DT-SCR-KANJI-01-R2" in f["refs"] for f in t5_rep["findings"])


def test_d2_orphan_tag_and_d3_stale_marker_fail_t5_gate(tmp_path: Path) -> None:
    proj = _stage_pilot_project(tmp_path / "d2-d3")
    pack = tfd.build_test_from_design_pack()
    assert execute_run(proj, pack, tfd.WORKFLOW_NAME, "d2-d3-run")["status"] == "completed"

    test_file = proj / tfd.GENERATED_TESTS_PATH
    src = test_file.read_text(encoding="utf-8").replace("# CASE:TC-DT-SCR-KANJI-01-R1\n", "# CASE:TC-DT-SCR-KANJI-01-R1\n# aek-status: stale\n", 1)
    test_file.write_text(src + "\n# CASE:TC-DT-SCR-KANJI-01-R99\ndef test_orphan() -> None:\n    assert True\n", encoding="utf-8")

    state = execute_run(proj, pack, tfd.WORKFLOW_NAME, "d2-d3-run")
    assert state["status"] == "failed" and state["stop_step"] == "t5-trace-check"
    t4_map = {r["tag"]: r["result"] for r in _load_json(proj / tfd.T4_RESULTS_ARTIFACT)["results"]}
    assert t4_map["CASE:TC-DT-SCR-KANJI-01-R1"] == "STALE"
    assert {"TRACE-2", "TRACE-3"} <= {f["code"] for f in _load_json(proj / tfd.T5_TRACE_REPORT_ARTIFACT)["findings"]}

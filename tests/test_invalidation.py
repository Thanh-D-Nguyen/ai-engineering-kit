"""Tests for SHA-256 inputs_fingerprint phase and check invalidation."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from aek.core.io import quote_command_arg
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.gates import (
    evaluate_evidence_staleness,
    evidence_file_path,
    run_verify,
)
from aek.packs.engineering.router import RoutingInputs, classify_and_route
from aek.packs.engineering.state import (
    complete_phase,
    create_or_update_task_state,
    evaluate_phase_staleness,
)


def _setup_repo(tmp_path: Path) -> None:
    subprocess.run(["git", "-c", "core.hooksPath=", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    (tmp_path / "mod_a.py").write_text("def a():\n    return 1\n", encoding="utf-8")
    (tmp_path / "mod_b.py").write_text("def b():\n    return 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "pyproject.toml", "mod_a.py", "mod_b.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "core.hooksPath=", "commit", "--no-verify", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)


def test_editing_planned_target_invalidates_verify_not_understand_or_plan(tmp_path: Path) -> None:
    _setup_repo(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="demo", profile="rapid")
    py_exe = quote_command_arg(sys.executable)
    cfg_data["checks"] = [
        {
            "id": "check-a",
            "kind": "test",
            "command": f"{py_exe} -c \"import mod_a; assert mod_a.a() == 1\"",
            "watch_paths": ["mod_a.py"],
            "required": True,
        },
        {
            "id": "check-b",
            "kind": "lint",
            "command": f"{py_exe} -c \"import mod_b; assert mod_b.b() == 2\"",
            "watch_paths": ["mod_b.py"],
            "cache_toolchain": [sys.executable],
            "required": True,
        },
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    # STANDARD route via breaking_change so understand/analyze/plan exist
    inputs = RoutingInputs(intent="feature", target_files=["mod_a.py"], breaking_change=True)
    decision = classify_and_route(cfg, inputs)
    state = create_or_update_task_state(tmp_path, cfg, "task-inv", "Edit A", inputs, decision)
    complete_phase(tmp_path, cfg, state, "understand")
    complete_phase(tmp_path, cfg, state, "plan")

    ev1 = run_verify(tmp_path, cfg, state)
    assert ev1["overall_status"] == "PASS"
    assert all(not item["cached"] for item in ev1["deterministic"])

    # Modify planned target mod_a.py (still valid Python returning 1, different hash)
    (tmp_path / "mod_a.py").write_text("def a():\n    # comment\n    return 1\n", encoding="utf-8")

    # Upstream understand/plan stay completed; verify becomes stale!
    stale_phases = evaluate_phase_staleness(tmp_path, cfg, state)
    assert "verify" in stale_phases
    assert "understand" not in stale_phases
    assert "plan" not in stale_phases

    # Live evidence staleness flips even though disk file had stale: false
    disk_ev = json.loads(evidence_file_path(tmp_path, "task-inv").read_text(encoding="utf-8"))
    assert disk_ev["stale"] is False
    ev_stale, reasons = evaluate_evidence_staleness(tmp_path, cfg, state, disk_ev)
    assert ev_stale is True
    assert any("check-a" in r and "mod_a.py" in r for r in reasons)
    assert not any("check-b" in r for r in reasons)

    # Re-running verify reruns check-a (cached=False) and reuses check-b (cached=True)
    ev2 = run_verify(tmp_path, cfg, state)
    assert ev2["overall_status"] == "PASS"
    by_id = {item["id"]: item for item in ev2["deterministic"]}
    assert by_id["check-a"]["cached"] is False
    assert by_id["check-b"]["cached"] is True


def test_p0_3_repro_d_fallback_fingerprint_includes_head_and_diff(tmp_path: Path) -> None:
    """Repro D: fallback check fingerprint (no watch_paths) includes git_head and git_diff."""
    subprocess.run(["git", "-c", "core.hooksPath=", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "src" / "b.txt").write_text("ok\n", encoding="utf-8")
    subprocess.run(["git", "add", "src/a.py", "src/b.txt"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "core.hooksPath=", "commit", "--no-verify", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    cfg_data = build_default_project_config(tmp_path, name="repro-d", profile="rapid")
    cfg_data["checks"] = [
        {
            "id": "t",
            "kind": "test",
            "command": f"{quote_command_arg(sys.executable)} -c \"import pathlib, sys; sys.exit(0 if 'ok' in pathlib.Path('src/b.txt').read_text() else 1)\"",
            "required": True,
        }
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    inputs = RoutingInputs(intent="feature", target_files=["src/a.py"])
    decision = classify_and_route(cfg, inputs)
    state = create_or_update_task_state(tmp_path, cfg, "d", "Edit a", inputs, decision)

    # Dirty src/a.py -> verify PASS
    (tmp_path / "src" / "a.py").write_text("x = 2\n", encoding="utf-8")
    ev1 = run_verify(tmp_path, cfg, state)
    assert ev1["overall_status"] == "PASS"
    fp1 = ev1["deterministic"][0]["inputs_fingerprint"]
    assert "aek:git_head" in fp1
    assert "aek:git_diff" in fp1

    # Stage & commit a breaking change to src/b.txt while src/a.py remains dirty with same content
    (tmp_path / "src" / "b.txt").write_text("BROKEN\n", encoding="utf-8")
    subprocess.run(["git", "add", "src/b.txt"], cwd=tmp_path, check=True)
    # First check staged diff invalidation before committing
    stale_staged, reasons_staged = evaluate_evidence_staleness(tmp_path, cfg, state, ev1)
    assert stale_staged is True
    assert any("aek:git_diff" in r for r in reasons_staged)

    subprocess.run(["git", "-c", "core.hooksPath=", "commit", "--no-verify", "-m", "break b.txt"], cwd=tmp_path, check=True, capture_output=True)
    stale_committed, reasons_committed = evaluate_evidence_staleness(tmp_path, cfg, state, ev1)
    assert stale_committed is True
    assert any("aek:git_head" in r for r in reasons_committed)

    ev2 = run_verify(tmp_path, cfg, state)
    assert ev2["deterministic"][0]["cached"] is False
    assert ev2["overall_status"] == "FAIL"

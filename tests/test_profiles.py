"""Tests for raise-only policy_overrides, check_waiver, and evidence digest (P1-1)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from aek.cli import main
from aek.core.config import ConfigError
from aek.core.io import quote_command_arg
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.gates import run_verify
from aek.packs.engineering.router import RoutingInputs, classify_and_route
from aek.packs.engineering.state import create_or_update_task_state


def _init_git(tmp_path: Path) -> None:
    subprocess.run(["git", "-c", "core.hooksPath=", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "core.hooksPath=", "commit", "--no-verify", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)


def test_p1_1_repro_e_policy_overrides_reject_downgrade_without_waiver(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Repro E: regulated profile cannot be weakened via policy_overrides without check_waiver."""
    _init_git(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="reg-weak", profile="regulated")
    cfg_data["checks"] = []
    cfg_data["policy_overrides"] = {
        "min_path_for_code": "FAST",
        "required_check_kinds": [],
        "require_all_policy_kinds_configured": False,
        "require_semantic_review_on": [],
        "require_human_decision_on": [],
    }
    write_project_config(tmp_path, cfg_data)

    with pytest.raises(ConfigError, match="check_waiver"):
        load_project_config(tmp_path)

    capsys.readouterr()
    assert main(["doctor", "-C", str(tmp_path), "--json"]) == 1
    doctor_out = json.loads(capsys.readouterr().out)
    assert doctor_out["healthy"] is False
    assert any(
        d["level"] == "error" and "check_waiver" in d["message"]
        for d in doctor_out["diagnostics"]
    )

    # Single-key downgrades are also rejected (fast_path_max_files raised, commit_evidence cleared, subset list)
    for bad_override in (
        {"fast_path_max_files": 3},
        {"commit_evidence": False},
        {"required_check_kinds": ["test"]},
    ):
        cfg_data["policy_overrides"] = bad_override
        write_project_config(tmp_path, cfg_data)
        with pytest.raises(ConfigError, match="check_waiver"):
            load_project_config(tmp_path)


def test_p1_1_policy_overrides_raise_only_waiver_and_evidence_digest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _init_git(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="raised", profile="standard")
    py_exe = quote_command_arg(sys.executable)
    cfg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{py_exe} -c \"print('ok')\""},
    ]
    cfg_data["policy_overrides"] = {
        "min_path_for_code": "STANDARD",
        "fast_path_max_files": 1,
        "required_check_kinds": ["security"],
        "require_all_policy_kinds_configured": False,
        "require_semantic_review_on": ["FAST"],
        "require_human_decision_on": ["unresolved_requirement"],
        "commit_evidence": True,
    }
    write_project_config(tmp_path, cfg_data)

    cfg = load_project_config(tmp_path)
    assert cfg.effective_policy["min_path_for_code"] == "STANDARD"
    assert cfg.effective_policy["fast_path_max_files"] == 1
    assert cfg.effective_policy["required_check_kinds"] == ["test", "lint", "security"]
    assert set(cfg.effective_policy["require_semantic_review_on"]) == {"FAST", "STANDARD", "DEEP"}
    assert "sensitive_path" in cfg.effective_policy["require_human_decision_on"]
    assert "unresolved_requirement" in cfg.effective_policy["require_human_decision_on"]
    assert cfg.effective_policy["commit_evidence"] is True
    assert isinstance(cfg.policy_overrides_digest, str) and len(cfg.policy_overrides_digest) == 64

    inputs = RoutingInputs(intent="bugfix", target_files=["app.py"])
    decision = classify_and_route(cfg, inputs)
    state = create_or_update_task_state(tmp_path, cfg, "task-digest", "Test", inputs, decision)
    ev = run_verify(tmp_path, cfg, state)
    assert ev["policy_overrides_digest"] == cfg.policy_overrides_digest

    # Regulated downgrade WITH explicit check_waiver succeeds and doctor warns
    reg_data = build_default_project_config(tmp_path, name="reg-waived", profile="regulated")
    reg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{py_exe} -c \"print('ok')\""},
    ]
    reg_data["policy_overrides"] = {
        "required_check_kinds": ["test"],
        "require_all_policy_kinds_configured": False,
    }
    reg_data["check_waiver"] = {
        "decision": "waived-for-prototype",
        "rationale": "Legacy repo has no lint or security scanner yet",
        "approver": "sec-lead",
        "decided_at": "2026-11-24T00:00:00Z",
        "waived_keys": ["required_check_kinds", "require_all_policy_kinds_configured"],
    }
    write_project_config(tmp_path, reg_data)
    reg_cfg = load_project_config(tmp_path)
    assert reg_cfg.effective_policy["required_check_kinds"] == ["test"]
    assert reg_cfg.effective_policy["require_all_policy_kinds_configured"] is False

    assert main(["sync", "-C", str(tmp_path)]) == 0
    capsys.readouterr()
    assert main(["doctor", "-C", str(tmp_path), "--json"]) == 0
    doc_out = json.loads(capsys.readouterr().out)
    assert any(
        d["level"] == "warn" and "check_waiver" in d["message"]
        for d in doc_out["diagnostics"]
    )

"""Tests for independent complexity x governance routing and mid-task escalation."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.router import PATH_PHASES, RoutingInputs, classify_and_route
from aek.packs.engineering.state import (
    complete_phase,
    create_or_update_task_state,
    detect_and_apply_escalations,
)


def _init_cfg(repo: Path, profile: str = "standard", sensitive_paths: list[str] | None = None):
    data = build_default_project_config(repo, name="demo", profile=profile)
    if sensitive_paths is not None:
        data["sensitive_paths"] = sensitive_paths
    write_project_config(repo, data)
    return load_project_config(repo)


def test_fast_path_for_small_low_risk_task(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path, profile="standard")
    decision = classify_and_route(
        cfg,
        RoutingInputs(intent="bugfix", target_files=["src/math_utils.py"]),
    )
    assert decision.complexity == "low"
    assert decision.risk == "low"
    assert decision.path == "FAST"
    assert decision.phases == PATH_PHASES["FAST"]
    assert decision.selected_skills == [
        "aek-bugfix",
        "aek-systematic-debugging",
        "aek-verification-before-completion",
    ]


def test_independent_governance_elevates_small_sensitive_edit_to_deep(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path, profile="standard", sensitive_paths=["src/auth/**"])
    decision = classify_and_route(
        cfg,
        RoutingInputs(intent="feature", target_files=["src/auth/login.py"]),
    )
    assert decision.complexity == "low"
    assert decision.risk == "high"
    assert decision.path == "DEEP"
    assert decision.sensitive_paths_matched == ["src/auth/login.py"]
    assert decision.selected_skills == ["aek-feature", "aek-verification-before-completion"]


def test_breaking_change_routes_standard_and_large_count_routes_deep(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path, profile="rapid")
    med = classify_and_route(
        cfg,
        RoutingInputs(intent="feature", target_files=["api.py"], breaking_change=True),
    )
    assert med.complexity == "low"
    assert med.risk == "medium"
    assert med.path == "STANDARD"

    many_files = [f"src/mod_{i}.py" for i in range(9)]
    deep = classify_and_route(cfg, RoutingInputs(intent="feature", target_files=many_files))
    assert deep.complexity == "high"
    assert deep.path == "DEEP"


def test_regulated_profile_floor_and_non_code_exception(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path, profile="regulated")
    code_dec = classify_and_route(cfg, RoutingInputs(intent="bugfix", target_files=["app.py"]))
    assert code_dec.path == "STANDARD"

    doc_dec = classify_and_route(cfg, RoutingInputs(intent="feature", target_files=["README.md"]))
    assert doc_dec.path == "FAST"


def test_cli_path_override_allows_escalation_and_blocks_downgrade(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path, profile="standard")
    up = classify_and_route(
        cfg,
        RoutingInputs(intent="bugfix", target_files=["app.py"], path_override="DEEP"),
    )
    assert up.path == "DEEP"

    with pytest.raises(ValueError, match="Cannot downgrade"):
        classify_and_route(
            cfg,
            RoutingInputs(
                intent="reverse-engineering",
                target_files=["app.py"],
                path_override="FAST",
            ),
        )


def test_mid_task_git_escalation_preserves_completed_phases(tmp_path: Path) -> None:
    subprocess.run(["git", "-c", "core.hooksPath=", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)

    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "src" / "auth").mkdir(parents=True)
    (tmp_path / "src" / "auth" / "token.py").write_text("tok = 'a'\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py", "src/auth/token.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "core.hooksPath=", "commit", "--no-verify", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    cfg = _init_cfg(tmp_path, profile="standard", sensitive_paths=["src/auth/**"])
    inputs = RoutingInputs(intent="bugfix", target_files=["app.py"])
    decision = classify_and_route(cfg, inputs)
    state = create_or_update_task_state(tmp_path, cfg, "task-esc", "Fix", inputs, decision)
    assert state["route"]["path"] == "FAST"

    complete_phase(tmp_path, cfg, state, "inspect")

    # Touching a sensitive file triggers escalation FAST -> DEEP while keeping inspect completed
    (tmp_path / "src" / "auth" / "token.py").write_text("tok = 'b'\n", encoding="utf-8")
    escalations = detect_and_apply_escalations(tmp_path, cfg, state)
    assert len(escalations) == 1
    assert escalations[0]["from_path"] == "FAST"
    assert escalations[0]["to_path"] == "DEEP"
    assert escalations[0]["trigger"] == "sensitive_path_touched"
    assert state["route"]["path"] == "DEEP"
    phase_map = {p["id"]: p["status"] for p in state["phases"]}
    assert "discover" in phase_map and phase_map["discover"] == "pending"
    assert "validate" in phase_map

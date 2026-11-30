"""Tests for fail-closed quality gate aggregation and CLI exit codes."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from aek.cli import main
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
from aek.packs.engineering.state import create_or_update_task_state
from aek.quality.gates import (
    aggregate_overall_status,
    exit_code_for_status,
)


def _init_git(tmp_path: Path) -> None:
    subprocess.run(["git", "-c", "core.hooksPath=", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text("print('ok')\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "core.hooksPath=", "commit", "--no-verify", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)


def test_fail_closed_aggregation_matrix() -> None:
    assert aggregate_overall_status([], [], [], stale=False) == "NOT_RUN"
    assert (
        aggregate_overall_status(
            [{"required": True, "status": "PASS"}],
            [{"required": True, "status": "NOT_RUN"}],
            [],
            stale=False,
        )
        == "PARTIAL"
    )
    assert (
        aggregate_overall_status(
            [{"required": True, "status": "PASS"}],
            [{"required": True, "status": "FAIL"}],
            [],
            stale=False,
        )
        == "FAIL"
    )
    assert (
        aggregate_overall_status(
            [{"required": True, "status": "PASS"}],
            [],
            [],
            stale=True,
        )
        == "PARTIAL"
    )
    assert (
        aggregate_overall_status(
            [{"required": True, "status": "PASS"}],
            [{"required": True, "status": "PASS"}],
            [{"required": True, "status": "NOT_APPLICABLE"}],
            stale=False,
        )
        == "PASS"
    )
    assert exit_code_for_status("PASS") == 0
    assert exit_code_for_status("FAIL") == 1
    assert exit_code_for_status("PARTIAL") == 2
    assert exit_code_for_status("NOT_RUN") == 2


def test_regulated_missing_required_kind_blocks_pass_until_not_applicable(tmp_path: Path) -> None:
    _init_git(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="reg", profile="regulated")
    py_exe = quote_command_arg(sys.executable)
    cfg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{py_exe} -c \"print('t')\"", "required": True},
        {"id": "ok-lint", "kind": "lint", "command": f"{py_exe} -c \"print('l')\"", "required": True},
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    inputs = RoutingInputs(intent="bugfix", target_files=["app.py"])
    decision = classify_and_route(cfg, inputs)
    create_or_update_task_state(tmp_path, cfg, "task-reg", "Reg fix", inputs, decision)

    # Missing security check + semantic NOT_RUN -> PARTIAL, exit code 2
    rc = main(["verify", "-C", str(tmp_path), "--task", "task-reg"])
    assert rc == 2

    # Declare security not_applicable_kinds and record semantic review -> PASS (exit 0)
    cfg_data["not_applicable_kinds"] = ["security"]
    write_project_config(tmp_path, cfg_data)
    rc2 = main(
        [
            "verify",
            "-C",
            str(tmp_path),
            "--task",
            "task-reg",
            "--record-semantic",
            "architecture-and-requirements=PASS",
            "--evidence-ref",
            "app.py:1",
            "--notes",
            "Reviewed print call.",
        ]
    )
    assert rc2 == 0


def test_zero_checks_on_code_cannot_pass(tmp_path: Path) -> None:
    _init_git(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="empty", profile="rapid")
    cfg_data["checks"] = []
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    inputs = RoutingInputs(intent="bugfix", target_files=["app.py"])
    decision = classify_and_route(cfg, inputs)
    state = create_or_update_task_state(tmp_path, cfg, "task-empty", "Fix", inputs, decision)

    ev = run_verify(tmp_path, cfg, state)
    assert ev["overall_status"] == "NOT_RUN"
    assert ev["deterministic"][0]["id"] == "no-deterministic-checks"
    assert exit_code_for_status(ev["overall_status"]) == 2


def test_human_decision_requires_rationale_and_approver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_git(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="sec", profile="standard")
    cfg_data["sensitive_paths"] = ["app.py"]
    cfg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{quote_command_arg(sys.executable)} -c \"print('ok')\"", "required": True}
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    inputs = RoutingInputs(intent="bugfix", target_files=["app.py"])
    decision = classify_and_route(cfg, inputs)
    create_or_update_task_state(tmp_path, cfg, "task-hum", "Sensitive fix", inputs, decision)

    # Without human decision & semantic review, exit 2 (PARTIAL)
    assert main(["verify", "-C", str(tmp_path), "--task", "task-hum"]) == 2

    # Attempting to pass human decision interactively with empty rationale/approver fails (exit 1)
    monkeypatch.setattr("aek.cli.is_interactive_tty", lambda: True)
    answers_empty = iter(["approved", "", "", "y"])
    monkeypatch.setattr("builtins.input", lambda: next(answers_empty))
    assert (
        main(
            [
                "approve",
                "-C",
                str(tmp_path),
                "--task",
                "task-hum",
                "--gate",
                "sensitive_path",
                "--status",
                "PASS",
            ]
        )
        == 1
    )

    # Providing semantic evidence + complete interactive TTY human decision passes (exit 0)
    assert (
        main(
            [
                "verify",
                "-C",
                str(tmp_path),
                "--task",
                "task-hum",
                "--record-semantic",
                "architecture-and-requirements=PASS",
                "--evidence-ref",
                "app.py:1",
            ]
        )
        == 2
    )
    answers_ok = iter(["y"])
    monkeypatch.setattr("builtins.input", lambda: next(answers_ok))
    rc = main(
        [
            "approve",
            "-C",
            str(tmp_path),
            "--task",
            "task-hum",
            "--gate",
            "sensitive_path",
            "--status",
            "PASS",
            "--decision",
            "approved",
            "--rationale",
            "Verified isolated change",
            "--approver",
            "owner",
        ]
    )
    assert rc == 0


def test_p0_1_repro_a_semantic_and_human_invalidated_on_code_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Repro A: rewriting src/a.py invalidates prior semantic and human approvals."""
    _init_git(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "src/a.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "core.hooksPath=", "commit", "--no-verify", "-m", "add src/a.py"], cwd=tmp_path, check=True, capture_output=True)

    cfg_data = build_default_project_config(tmp_path, name="repro-a", profile="standard")
    cfg_data["checks"] = [
        {
            "id": "t",
            "kind": "test",
            "command": f"{quote_command_arg(sys.executable)} -c \"print('ok')\"",
            "applies_to": ["src/**"],
            "required": True,
        }
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    inputs = RoutingInputs(intent="feature", target_files=["src/a.py"], breaking_change=True)
    decision = classify_and_route(cfg, inputs)
    state = create_or_update_task_state(tmp_path, cfg, "a", "Breaking edit", inputs, decision)

    (tmp_path / "src" / "a.py").write_text("x = 2\n", encoding="utf-8")
    assert (
        main(
            [
                "verify",
                "-C",
                str(tmp_path),
                "--task",
                "a",
                "--record-semantic",
                "architecture-and-requirements=PASS",
                "--notes",
                "ok",
            ]
        )
        == 2
    )

    monkeypatch.setattr("aek.cli.is_interactive_tty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda: "y")
    assert (
        main(
            [
                "approve",
                "-C",
                str(tmp_path),
                "--task",
                "a",
                "--gate",
                "breaking_change",
                "--status",
                "PASS",
                "--decision",
                "ok",
                "--rationale",
                "ok",
                "--approver",
                "me",
            ]
        )
        == 0
    )

    # Rewrite src/a.py completely -> staleness must flag BOTH semantic and human entries
    (tmp_path / "src" / "a.py").write_text("def completely_new():\n    return 999\n", encoding="utf-8")
    ev_disk = json.loads(evidence_file_path(tmp_path, "a").read_text(encoding="utf-8"))
    is_stale, reasons = evaluate_evidence_staleness(tmp_path, cfg, state, ev_disk)
    assert is_stale is True
    assert any("semantic gate 'architecture-and-requirements'" in r for r in reasons)
    assert any("human decision 'breaking_change'" in r for r in reasons)

    # Re-running verify resets both entries to NOT_RUN and blocks PASS (exit 2)
    assert main(["verify", "-C", str(tmp_path), "--task", "a"]) == 2
    ev_after = json.loads(evidence_file_path(tmp_path, "a").read_text(encoding="utf-8"))
    assert ev_after["overall_status"] == "PARTIAL"
    assert ev_after["semantic"][0]["status"] == "NOT_RUN"
    assert ev_after["human_decisions"][0]["status"] == "NOT_RUN"


def test_p0_2_repro_c_all_not_applicable_checks_on_code_cannot_pass(tmp_path: Path) -> None:
    """Repro C: all configured checks NOT_APPLICABLE on code scope must fail closed (NOT_RUN)."""
    _init_git(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="repro-c", profile="standard")
    cfg_data["checks"] = [
        {
            "id": "t",
            "kind": "test",
            "command": f"{quote_command_arg(sys.executable)} -c \"print('ok')\"",
            "applies_to": ["src/**"],
            "required": True,
        }
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "z.py").write_text("z = 1\n", encoding="utf-8")
    inputs = RoutingInputs(intent="feature", target_files=["lib/z.py"])
    decision = classify_and_route(cfg, inputs)
    state = create_or_update_task_state(tmp_path, cfg, "c", "Edit lib", inputs, decision)

    ev = run_verify(tmp_path, cfg, state)
    assert ev["overall_status"] == "NOT_RUN"
    assert exit_code_for_status(ev["overall_status"]) == 2
    by_id = {item["id"]: item for item in ev["deterministic"]}
    assert by_id["t"]["status"] == "NOT_APPLICABLE"
    assert by_id["no-applicable-kind:test"]["status"] == "NOT_RUN"
    assert by_id["no-applicable-kind:lint"]["status"] == "NOT_RUN"

    # Non-code docs edit with applies_to=['src/**'] stays allowed
    (tmp_path / "lib" / "z.py").unlink()
    (tmp_path / "README.md").write_text("# Docs\n", encoding="utf-8")
    doc_inputs = RoutingInputs(intent="feature", target_files=["README.md"])
    doc_decision = classify_and_route(cfg, doc_inputs)
    doc_state = create_or_update_task_state(tmp_path, cfg, "c-doc", "Docs only", doc_inputs, doc_decision)
    doc_ev = run_verify(tmp_path, cfg, doc_state)
    assert doc_ev["overall_status"] == "PASS"


def test_p1_2_non_interactive_approve_marked_and_treated_as_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_git(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="non-tty", profile="standard")
    cfg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{quote_command_arg(sys.executable)} -c \"print('ok')\"", "required": True}
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    inputs = RoutingInputs(intent="feature", target_files=["app.py"], breaking_change=True)
    decision = classify_and_route(cfg, inputs)
    create_or_update_task_state(tmp_path, cfg, "task-nontty", "Break", inputs, decision)
    main(
        [
            "verify",
            "-C",
            str(tmp_path),
            "--task",
            "task-nontty",
            "--record-semantic",
            "architecture-and-requirements=PASS",
            "--notes",
            "ok",
        ]
    )

    monkeypatch.setattr("aek.cli.is_interactive_tty", lambda: False)
    rc = main(
        [
            "approve",
            "-C",
            str(tmp_path),
            "--task",
            "task-nontty",
            "--gate",
            "breaking_change",
            "--status",
            "PASS",
            "--decision",
            "self-approved",
            "--rationale",
            "agent",
            "--approver",
            "agent",
        ]
    )
    assert rc == 2
    ev = json.loads(evidence_file_path(tmp_path, "task-nontty").read_text(encoding="utf-8"))
    assert ev["overall_status"] == "PARTIAL"
    assert ev["human_decisions"][0]["recorded_via"] == "non-interactive"
    assert ev["human_decisions"][0]["status"] == "NOT_RUN"

    # Even if status were manually set to PASS with recorded_via=non-interactive, aggregation treats as NOT_RUN
    assert (
        aggregate_overall_status(
            [{"required": True, "status": "PASS"}],
            [],
            [{"required": True, "status": "PASS", "recorded_via": "non-interactive"}],
            stale=False,
        )
        == "PARTIAL"
    )


def test_p1_2_interactive_approve_requires_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_git(tmp_path)
    cfg_data = build_default_project_config(tmp_path, name="abort-tty", profile="standard")
    cfg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{quote_command_arg(sys.executable)} -c \"print('ok')\"", "required": True}
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)

    inputs = RoutingInputs(intent="feature", target_files=["app.py"], breaking_change=True)
    decision = classify_and_route(cfg, inputs)
    create_or_update_task_state(tmp_path, cfg, "task-abort", "Break", inputs, decision)

    monkeypatch.setattr("aek.cli.is_interactive_tty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda: "n")
    rc = main(
        [
            "approve",
            "-C",
            str(tmp_path),
            "--task",
            "task-abort",
            "--gate",
            "breaking_change",
            "--status",
            "PASS",
            "--decision",
            "ok",
            "--rationale",
            "ok",
            "--approver",
            "human",
        ]
    )
    assert rc == 1
    assert not evidence_file_path(tmp_path, "task-abort").exists()

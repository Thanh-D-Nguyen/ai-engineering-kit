"""Run CLI coverage with the pack resolver supplied by an in-test module."""

import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

from aek.cli import main
from aek.core.config import build_default_project_config, write_project_config
from aek.core.io import quote_command_arg
from aek.core.runs import RunStepSpec
from aek.core.workflows import StepSpec, WorkflowSpec


@pytest.fixture
def cli_project(tmp_path, monkeypatch):
    evidence_steps = []
    state_statuses = []
    (tmp_path / "prepare.py").write_text(
        'from pathlib import Path\n'
        'p = Path("prepared")\n'
        'p.write_text(p.read_text() + "x" if p.exists() else "x")\n',
    )
    (tmp_path / "review.txt").write_text("version 1")

    def validate_evidence(evidence):
        evidence_steps.append(evidence["step_id"])
        if (
            evidence["step_id"] == "agent-draft"
            and (tmp_path / "draft.txt").read_text() != "accepted draft"
        ):
            raise ValueError("Draft did not pass evidence validation.")

    def validate_state(state):
        state_statuses.append(state["status"])
        assert state["pack_id"] == "fixture"

    pack = SimpleNamespace(
        manifest=SimpleNamespace(id="fixture", version="1.0", root=tmp_path),
        rules_lines=(),
        workflows={"demo": WorkflowSpec("demo", (
            RunStepSpec(
                "tool-prepare", "Prepare", ("prepared",),
                command=f"{quote_command_arg(sys.executable)} prepare.py",
                quality_gates=("deterministic",),
            ),
            StepSpec("agent-draft", "Write draft", ("draft.txt",)),
            RunStepSpec(
                "decision-review", "Review", inputs=("review.txt",), quality_gates=("human",),
            ),
        ))},
        handlers={},
        evidence_validator=validate_evidence,
        state_validator=validate_state,
    )
    resolver = ModuleType("aek.core.packs")
    resolver.resolve_enabled_packs = lambda root, config: [pack]
    monkeypatch.setitem(sys.modules, resolver.__name__, resolver)
    write_project_config(tmp_path, build_default_project_config(tmp_path))
    return resolver, evidence_steps, state_statuses


def _run(root, capsys, expected_code, workflow="fixture:demo"):
    assert main(["run", "-C", str(root), "--workflow", workflow, "--run", "demo"]) == expected_code
    return json.loads(capsys.readouterr().out)


def _decide(root, capsys, choice):
    assert main([
        "decide", "-C", str(root), "--run", "demo", "--step", "decision-review",
        "--decision", choice, "--by", "test-reviewer", "--note", "synthetic review",
    ]) == 0
    return json.loads(capsys.readouterr().out)


def test_cli_end_to_end_and_read_only_status(tmp_path, capsys, cli_project):
    resolver, evidence_steps, state_statuses = cli_project
    state = _run(tmp_path, capsys, 2)
    assert state["run_id"] == "demo"
    assert state["status"] == "awaiting_agent"
    assert state["stop_step"] == "agent-draft"
    assert state["steps"][1]["declared_outputs"] == ["draft.txt"]
    assert (tmp_path / "prepared").read_text() == "x"

    (tmp_path / "draft.txt").write_text("accepted draft")
    state = _run(tmp_path, capsys, 3)
    assert state["status"] == "blocked_on_decision"
    assert state["stop_step"] == "decision-review"
    assert state["steps"][1]["status"] == "completed"
    approved = _decide(tmp_path, capsys, "approve")
    decision = approved["steps"][2]["decision"]
    assert decision["by"] == "test-reviewer"
    assert decision["decision"] == "approve"
    assert decision["note"] == "synthetic review"
    assert decision["step_id"] == "decision-review"
    assert decision["timestamp"].endswith("Z")
    assert len(decision["artifact_digest"]) == 64

    state = _run(tmp_path, capsys, 0)
    assert state["status"] == "completed"
    assert [step["status"] for step in state["steps"]] == ["completed"] * 3
    assert evidence_steps == ["tool-prepare", "agent-draft", "decision-review"]
    assert "running" in state_statuses
    assert (tmp_path / "prepared").read_text() == "x"

    saved = tmp_path / ".aek/runs/demo/state.json"
    mtime = saved.stat().st_mtime_ns

    def no_resolve(*_):
        pytest.fail("Read-only status must not load the pack.")

    resolver.resolve_enabled_packs = no_resolve
    assert main(["run-status", "-C", str(tmp_path), "--run", "demo"]) == 0
    assert json.loads(capsys.readouterr().out) == state
    assert saved.stat().st_mtime_ns == mtime
    assert (tmp_path / "prepared").read_text() == "x"


def test_stale_approval_requires_fresh_decision_and_rejection_is_terminal(
    tmp_path, capsys, cli_project,
):
    _run(tmp_path, capsys, 2)
    (tmp_path / "draft.txt").write_text("accepted draft")
    _run(tmp_path, capsys, 3)
    _decide(tmp_path, capsys, "approve")
    (tmp_path / "review.txt").write_text("version 2")
    state = _run(tmp_path, capsys, 3)
    assert state["status"] == "blocked_on_decision"
    assert "fresh decision" in state["stop_reason"]
    assert "decision" not in state["steps"][2]
    rejected = _decide(tmp_path, capsys, "reject")
    assert rejected["status"] == "rejected"
    assert rejected["steps"][2]["decision"]["decision"] == "reject"
    assert _run(tmp_path, capsys, 4) == rejected


def test_agent_output_must_pass_pack_validation(tmp_path, capsys, cli_project):
    _run(tmp_path, capsys, 2)
    (tmp_path / "draft.txt").write_text("invalid")
    state = _run(tmp_path, capsys, 1)
    assert state["status"] == "failed"
    assert "Draft did not pass evidence validation" in state["stop_reason"]
    assert state["steps"][2]["status"] == "pending"


def test_decide_binds_the_current_review_files(tmp_path, capsys, cli_project):
    _run(tmp_path, capsys, 2)
    (tmp_path / "draft.txt").write_text("accepted draft")
    before = _run(tmp_path, capsys, 3)
    (tmp_path / "review.txt").write_text("revised before approval")
    approved = _decide(tmp_path, capsys, "approve")
    assert approved["steps"][2]["inputs_fingerprint"] != before["steps"][2]["inputs_fingerprint"]
    assert _run(tmp_path, capsys, 0)["status"] == "completed"


@pytest.mark.parametrize("workflow, error", [
    ("unknown:demo", "Unknown or disabled pack 'unknown'"),
    ("fixture:unknown", "Unsupported workflow 'unknown'"),
])
def test_cli_reports_unknown_pack_or_workflow(tmp_path, capsys, cli_project, workflow, error):
    assert main(["run", "-C", str(tmp_path), "--workflow", workflow, "--run", "demo"]) == 1
    assert error in capsys.readouterr().err
    assert not (tmp_path / "prepared").exists()

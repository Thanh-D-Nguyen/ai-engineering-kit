"""Run CLI coverage with the pack resolver supplied by an in-test module."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from aek.cli import main
from aek.core.config import build_default_project_config, write_project_config
from aek.core.io import quote_command_arg
from aek.core.runs import RunStepSpec
from aek.core.workflows import WorkflowSpec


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
        manifest=SimpleNamespace(id="fixture", version="1.0", root=tmp_path, skills={}),
        rules_lines=(),
        workflows={"demo": WorkflowSpec("demo", (
            RunStepSpec(
                "tool-prepare", "Prepare", ("prepared",),
                command=f"{quote_command_arg(sys.executable)} prepare.py",
                quality_gates=("deterministic",),
            ),
            RunStepSpec("agent-draft", "Write draft", ("draft.txt",), kind="agent"),
            RunStepSpec(
                "decision-review", "Review", inputs=("review.txt",), quality_gates=("human",),
                kind="decision",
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


def _run(root, capsys, expected_code, workflow="fixture:demo", *, agent_done=None):
    args = ["run", "-C", str(root), "--workflow", workflow, "--run", "demo"]
    if agent_done:
        args.extend(["--agent-done", agent_done])
    assert main(args) == expected_code
    return json.loads(capsys.readouterr().out)


def _decide(root, capsys, choice, step="decision-review", expected_code=0):
    assert main([
        "decide", "-C", str(root), "--run", "demo", "--step", step,
        "--decision", choice, "--by", "test-reviewer", "--note", "synthetic review",
    ]) == expected_code
    captured = capsys.readouterr()
    return captured.err if expected_code == 1 else json.loads(captured.out)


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
    assert decision["decided_at"].endswith("Z")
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
    assert state["steps"][2]["decision"] is None
    rejected = _decide(tmp_path, capsys, "reject", expected_code=4)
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
    for choice in ("approve", "reject"):
        error = _decide(tmp_path, capsys, choice, expected_code=1)
        assert "Decision artifacts changed since the run stopped" in error
    assert main(["run-status", "-C", str(tmp_path), "--run", "demo"]) == 3
    assert json.loads(capsys.readouterr().out) == before

    refreshed = _run(tmp_path, capsys, 3)
    reviewed = refreshed["steps"][2]["inputs_fingerprint"]
    assert reviewed != before["steps"][2]["inputs_fingerprint"]
    approved = _decide(tmp_path, capsys, "approve")
    assert approved["steps"][2]["inputs_fingerprint"] == reviewed
    assert _run(tmp_path, capsys, 0)["status"] == "completed"


@pytest.mark.parametrize("workflow, error", [
    ("unknown:demo", "Unknown or disabled pack 'unknown'"),
    ("fixture:unknown", "Unsupported workflow 'unknown'"),
])
def test_cli_reports_unknown_pack_or_workflow(tmp_path, capsys, cli_project, workflow, error):
    assert main(["run", "-C", str(tmp_path), "--workflow", workflow, "--run", "demo"]) == 1
    assert error in capsys.readouterr().err
    assert not (tmp_path / "prepared").exists()


def test_external_design_pack_runs_agent_handoff_and_decision(tmp_path, capsys):
    fixture = Path(__file__).resolve().parents[1] / "examples/fixture-design"
    shutil.copytree(fixture, tmp_path / fixture.name)
    config = build_default_project_config(
        tmp_path, profile="studio", workflows=["basic-design"], adapters=["generic"],
    )
    config["packs"] = [{"id": fixture.name, "path": fixture.name}]
    write_project_config(tmp_path, config)
    (tmp_path / "brief.txt").write_text("Vocabulary practice")
    workflow = "fixture-design:basic-design"
    (tmp_path / "design-notes.txt").write_text("Leftover notes.")

    state = _run(tmp_path, capsys, 2, workflow)
    assert state["stop_step"] == "agent-review"
    assert state["steps"][4]["declared_outputs"] == ["design-notes.txt"]
    assert main(["run-status", "-C", str(tmp_path), "--run", "demo"]) == 2
    assert json.loads(capsys.readouterr().out) == state

    rendered = tmp_path / "deliverables/design.txt"
    assert "Vocabulary practice" in rendered.read_text()
    assert _run(tmp_path, capsys, 2, workflow)["stop_step"] == "agent-review"
    (tmp_path / "design-notes.txt").write_text("Keep the reading hint visible.")
    state = _run(tmp_path, capsys, 3, workflow, agent_done="agent-review")
    assert state["stop_step"] == "decision-approve"
    assert "design-notes.txt" in state["steps"][5]["inputs_fingerprint"]
    _decide(tmp_path, capsys, "approve", step="decision-approve")
    state = _run(tmp_path, capsys, 0, workflow)
    assert [step["status"] for step in state["steps"]] == ["completed"] * 6
    assert state["steps"][4]["outputs"] == ["design-notes.txt"]
    assert (tmp_path / state["steps"][4]["evidence_path"]).is_file()
    assert _run(tmp_path, capsys, 0, workflow)["steps"] == state["steps"]


def test_cli_module_invokes_entry_point():
    result = subprocess.run(
        [sys.executable, "-m", "aek.cli", "--version"],
        capture_output=True, text=True, timeout=5, check=False,
    )
    assert result.returncode == 0
    assert result.stdout.startswith("aek ")

"""Run engine tests using a synthetic resolved pack and real files."""

import subprocess
import sys
from types import SimpleNamespace

import pytest

from aek.core.io import quote_command_arg
from aek.core.runs import (
    RunStepSpec,
    StepResult,
    execute_run,
    load_run_status,
    run_lock,
)
from aek.core.state import TaskStateError, sha256_file
from aek.core.workflows import StepSpec, WorkflowSpec


def _pack(root, *steps, handlers=None, evidence_validator=None, state_validator=None):
    return SimpleNamespace(
        manifest=SimpleNamespace(id="fixture", version="1", root=root),
        workflows={"demo": WorkflowSpec("demo", steps)},
        rules_lines=(),
        handlers=handlers or {},
        evidence_validator=evidence_validator,
        state_validator=state_validator,
    )


def _counting_pack(root):
    def build(context):
        assert context.project_root == root.resolve()
        assert context.state["status"] == "running"
        assert context.step.id == "tool-build"
        counter = root / "calls"
        counter.write_text(counter.read_text() + "x" if counter.exists() else "x")
        (root / "built").write_text((root / "source").read_text())
        return StepResult(outputs_fingerprint={"built": sha256_file(root / "built")})

    return _pack(
        root,
        RunStepSpec("tool-build", "Build", ("built",), inputs=("source",)),
        StepSpec("agent-summary", "Summarize", ("summary",)),
        handlers={"tool-build": build},
    )


def test_resume_reuses_unchanged_steps_and_invalidates_downstream(tmp_path):
    (tmp_path / "source").write_text("first")
    pack = _counting_pack(tmp_path)

    def run():
        return execute_run(tmp_path, pack, "demo", "resume")

    assert run()["status"] == "awaiting_agent"
    assert run()["status"] == "awaiting_agent"
    assert (tmp_path / "calls").read_text() == "x"
    (tmp_path / "summary").write_text("summary of first")
    assert run()["status"] == "completed"

    (tmp_path / "source").write_text("second")
    state = run()
    assert (tmp_path / "calls").read_text() == "xx"
    assert (tmp_path / "built").read_text() == "second"
    assert state["status"] == "awaiting_agent"
    assert state["steps"][1]["completed_at"] is None
    assert state["steps"][1]["invalidation_reason"] == "Step inputs changed."
    assert run()["status"] == "awaiting_agent"
    (tmp_path / "summary").write_text("summary of second")
    assert run()["status"] == "completed"
    assert (tmp_path / "calls").read_text() == "xx"


def test_corrupt_output_is_marked_stale_and_rebuilt(tmp_path):
    (tmp_path / "source").write_text("original")
    pack = _counting_pack(tmp_path)
    execute_run(tmp_path, pack, "demo", "corrupt")
    (tmp_path / "built").write_text("tampered")
    state = execute_run(tmp_path, pack, "demo", "corrupt")
    assert state["steps"][0]["status"] == "completed"
    assert state["steps"][0]["invalidation_reason"] == "Step outputs changed or are missing."
    assert (tmp_path / "calls").read_text() == "xx"
    assert (tmp_path / "built").read_text() == "original"
    assert load_run_status(tmp_path, "corrupt") == state


def test_corrupt_evidence_also_invalidates_completion(tmp_path):
    (tmp_path / "source").write_text("original")
    pack = _counting_pack(tmp_path)
    state = execute_run(tmp_path, pack, "demo", "evidence")
    evidence = tmp_path / state["steps"][0]["evidence_refs"][-1]
    evidence.write_text("{}")
    state = execute_run(tmp_path, pack, "demo", "evidence")
    assert state["steps"][0]["invalidation_reason"] == "Step evidence changed or is missing."
    assert (tmp_path / "calls").read_text() == "xx"


def test_agent_cannot_reuse_tampered_output(tmp_path):
    pack = _pack(tmp_path, StepSpec("agent-write", "Write", ("output",)))
    execute_run(tmp_path, pack, "demo", "agent")
    output = tmp_path / "output"
    output.write_text("original")
    assert execute_run(tmp_path, pack, "demo", "agent")["status"] == "completed"
    output.write_text("tampered")
    for _ in range(2):
        state = execute_run(tmp_path, pack, "demo", "agent")
        assert state["status"] == "awaiting_agent"
        assert state["steps"][0]["invalidation_reason"] == "Step outputs changed or are missing."
    output.write_text("revised")
    assert execute_run(tmp_path, pack, "demo", "agent")["status"] == "completed"


def test_nonzero_command_records_failure_and_does_not_dispatch_next_step(tmp_path):
    command = f'{quote_command_arg(sys.executable)} -c "raise SystemExit(7)"'
    pack = _pack(
        tmp_path,
        RunStepSpec("tool-fail", "Fail", command=command),
        StepSpec("agent-next", "Wait", ("output",)),
    )
    state = execute_run(tmp_path, pack, "demo", "failed")
    assert state["status"] == "failed"
    assert state["steps"][0]["exit_code"] == 7
    assert state["steps"][1]["status"] == "pending"
    assert (tmp_path / state["steps"][0]["evidence_refs"][0]).is_file()


def test_failed_required_gate_stops_the_run(tmp_path):
    pack = _pack(
        tmp_path,
        StepSpec("tool-review", "Review", quality_gates=("review",)),
        StepSpec("agent-next", "Wait", ("output",)),
        handlers={"tool-review": lambda _: StepResult(gates={"review": "PARTIAL"})},
    )
    state = execute_run(tmp_path, pack, "demo", "gates")
    assert state["status"] == "failed"
    assert "Required gates did not pass: review" in state["stop_reason"]
    assert state["steps"][1]["status"] == "pending"


def test_lock_conflict_fails_fast_and_lock_releases_on_error(tmp_path):
    pack = _pack(tmp_path, StepSpec("agent-write", "Write", ("output",)))
    child = (
        "import sys; from pathlib import Path; from aek.core.runs import run_lock\n"
        "with run_lock(Path(sys.argv[1]), 'locked'):\n"
        "    print('locked', flush=True); input()"
    )
    with run_lock(tmp_path, "locked"):
        result = subprocess.run(
            [sys.executable, "-c", child, str(tmp_path)],
            input="\n", capture_output=True, text=True, timeout=5, check=False,
        )
        assert result.returncode != 0
        assert "Cannot acquire lock for run 'locked'" in result.stderr
        with pytest.raises(TaskStateError, match="Cannot acquire lock"):
            execute_run(tmp_path, pack, "demo", "locked")

    with pytest.raises(RuntimeError, match="writer failed"), run_lock(tmp_path, "locked"):
        raise RuntimeError("writer failed")
    assert execute_run(tmp_path, pack, "demo", "locked")["status"] == "awaiting_agent"


@pytest.mark.parametrize("case", ["handler", "workflow", "skill"])
def test_preflight_fails_before_any_step_executes(tmp_path, case):
    def should_not_run(_):
        pytest.fail("First step executed before workflow validation.")

    next_step = (
        StepSpec("tool-missing", "No implementation") if case == "handler"
        else StepSpec("agent-write", "Write", ("output",), ("missing-skill",))
    )
    pack = _pack(
        tmp_path,
        StepSpec("tool-first", "First"),
        next_step,
        handlers={"tool-first": should_not_run},
    )
    with pytest.raises(ValueError, match={
        "handler": "no handler or declared command",
        "workflow": "Unsupported workflow 'unknown'",
        "skill": "missing skill 'missing-skill'",
    }[case]):
        execute_run(tmp_path, pack, "unknown" if case == "workflow" else "demo", "invalid")
    assert not (tmp_path / ".aek").exists()


def test_preflight_accepts_pack_local_skill(tmp_path):
    skill = tmp_path / "pack/skills/example/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("# Example")
    pack = _pack(
        tmp_path / "pack", StepSpec("agent-write", "Write", ("output",), ("example",)),
    )
    assert execute_run(tmp_path, pack, "demo", "skill")["status"] == "awaiting_agent"


@pytest.mark.parametrize("location", [".aek/runs", ".aek/runs/escape", "output"])
def test_symlink_escapes_are_rejected(tmp_path, location):
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    outside.mkdir()
    link = root / location
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks are unavailable.")
    pack = _pack(root, StepSpec("agent-write", "Write", ("output",)))
    with pytest.raises(ValueError, match="escapes repository root"):
        execute_run(root, pack, "demo", "escape")
    assert list(outside.iterdir()) == []


def test_process_interruption_preserves_completed_prefix(tmp_path):
    calls = []

    def first(_):
        calls.append("first")
        return StepResult()

    def second(_):
        calls.append("second")
        if calls.count("second") == 1:
            raise KeyboardInterrupt
        return StepResult()

    pack = _pack(
        tmp_path, StepSpec("tool-first", "First"), StepSpec("tool-second", "Second"),
        handlers={"tool-first": first, "tool-second": second},
    )
    with pytest.raises(KeyboardInterrupt):
        execute_run(tmp_path, pack, "demo", "interrupted")
    assert [step["status"] for step in load_run_status(tmp_path, "interrupted")["steps"]] == [
        "completed", "running",
    ]
    assert execute_run(tmp_path, pack, "demo", "interrupted")["status"] == "completed"
    assert calls == ["first", "second", "second"]

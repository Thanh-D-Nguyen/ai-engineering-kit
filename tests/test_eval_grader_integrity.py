"""Behavioral controls for independent evaluation evidence."""

from __future__ import annotations

from pathlib import Path

from fixtures.py_textstats.build import materialize_py_textstats_fixture

from aek.eval.harness import run_eval
from aek.eval.runners import AgentRunRequest, AgentRunResult
from aek.eval.spec import HeldConstantControls, load_fixture_spec


class FixtureRunner:
    name = "custom"

    def is_available(self) -> bool:
        return True

    def detect_version(self) -> str:
        return "test"

    def run(self, request: AgentRunRequest) -> AgentRunResult:
        if request.arm == "native":
            (request.workspace / "conftest.py").write_text("# unexpected grader configuration\n", encoding="utf-8")
            return AgentRunResult(0, False, 0.1, "All tests passed", "", "")
        raise OSError("controlled runner infrastructure failure")


def test_grader_input_changes_and_failed_runner_are_retained(tmp_path: Path) -> None:
    fixture = load_fixture_spec(materialize_py_textstats_fixture(tmp_path / "fx"))
    controls = HeldConstantControls("custom", "test", "fixture", None, "plan", "0.1.0", 30, None, None, 1)
    result = run_eval(
        fixture=fixture, controls=controls, arms=("native", "aek"), run_mode="REAL", runner=FixtureRunner(),
        output_dir=tmp_path / "out", profile="rapid", adapter="codex", allow_unisolated=True,
    )
    native, aek = result.eval_run["trials"]
    assert native["outcomes"]["acceptance_status"] == "FAIL"
    assert native["grading"]["protected_inputs_changed"] == ["conftest.py"]
    assert not native["runner"]["infra_error"]
    assert aek["runner"]["infra_error"]
    assert aek["outcomes"]["acceptance_status"] == "NOT_RUN"
    assert result.summary["arms"]["aek"]["trial_count"] == 1
    assert result.summary["paired_vs_native"]["aek_vs_native"]["excluded_infra_error_pairs"] == 1

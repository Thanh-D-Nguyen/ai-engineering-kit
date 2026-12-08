"""Small offline end-to-end check of paired artifact and grader plumbing."""

from __future__ import annotations

import os
import shlex
from pathlib import Path

import pytest
import yaml
from conftest import init_git_repo, run_git

from aek.eval.execution import DockerIsolation
from aek.eval.harness import run_eval
from aek.eval.runners import CommandAgentRunner
from aek.eval.spec import HeldConstantControls, load_fixture_spec

# These are plumbing fixtures, with a deterministic actor and zero model calls.
CASES = {
    "greenfield": ("def normalize(value): return value.strip()", "normalize(' a ') == 'a'"),
    "brownfield": ("def invoice(items): return sum(items, 0)", "invoice([3, 2]) == 5 and invoice([]) == 0"),
    "defect": ("def clamp(value): return max(0, value)", "clamp(-2) == 0 and clamp(2) == 2"),
    "refactor": ("def total(items): return sum(items)", "total([2, 3]) == 5 and total([]) == 0"),
    "security": ("def redact(fields): return {k: v for k, v in fields.items() if k != 'token'}",
                 "redact({'token': 'test', 'name': 'sample'}) == {'name': 'sample'}"),
}


def test_offline_paired_smoke_for_five_task_types(tmp_path: Path) -> None:
    image = os.environ.get("AEK_TEST_DOCKER_PILOT_IMAGE")
    if not image:
        pytest.skip("needs the local Docker pilot image with Python and runtime dependencies")
    repo = tmp_path / "fixture"
    repo.mkdir()
    init_git_repo(repo, files={"solution.py": "existing_api = 1\n"})
    changes = {task_id: case[0] for task_id, case in CASES.items()}
    actor = (
        "import os, pathlib, subprocess\n"
        f"cases = {changes!r}\n"
        "task = pathlib.Path(os.environ['AEK_EVAL_PROMPT_FILE']).read_text().strip()\n"
        "if os.environ['AEK_EVAL_ARM'] == 'aek':\n"
        "    subprocess.run(['aek', '--version'], check=True)\n"
        "with open('solution.py', 'a', encoding='utf-8') as stream:\n"
        "    stream.write(cases[task] + '\\n')\n"
    )
    tasks = []
    for key, (_, oracle) in CASES.items():
        hidden = tmp_path / f"{key}-oracle.py"
        hidden.write_text(
            f"from solution import *\nassert {oracle}\n", encoding="utf-8", newline="\n",
        )
        tasks.append({
            "task_id": key,
            "prompt": key,
            "expected_files": ["solution.py"],
            "regression_command": '''{python} -c "from solution import existing_api; assert existing_api == 1"''',
            "acceptance_command": '''{python} -c "import runpy; runpy.run_path('private_oracle.py')"''',
            "hidden_acceptance_files": [{"source": hidden.name, "dest": "private_oracle.py"}],
            "grader_timeout_seconds": 15,
        })
    manifest = tmp_path / "eval-fixture.yaml"
    manifest.write_text(yaml.safe_dump({
        "fixture_name": "hardening-smoke", "repo_path": repo.name,
        "base_commit": run_git(repo, "rev-parse", "HEAD").stdout.strip(),
        "tasks": tasks,
    }), encoding="utf-8", newline="\n")
    isolation = DockerIsolation(image)
    controls = HeldConstantControls("custom", isolation.image, "deterministic", None, "plan", "0.1.0", 15, None, None, 1)
    result = run_eval(
        fixture=load_fixture_spec(manifest), controls=controls, arms=("native", "aek"), run_mode="REAL",
        runner=CommandAgentRunner(f"python3 -c {shlex.quote(actor)}"), output_dir=tmp_path / "run",
        profile="rapid", adapter="codex", isolation=isolation,
    )
    assert result.summary["total_trials"] == 10
    for stats in result.summary["arms"].values():
        assert stats["complete_evidence_count"] == 5
        assert stats["task_completion_rate"] == 1.0
        assert stats["hidden_regression_rate"] == 0.0
        assert stats["input_tokens_mean"] is None
    assert result.summary["paired_vs_native"]["aek_vs_native"]["paired_count"] == 5

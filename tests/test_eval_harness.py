"""Unit and integration tests for AEK Phase 4 paired A/B eval harness."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

import pytest
import yaml
from conftest import run_git
from fixtures.py_textstats.build import materialize_py_textstats_fixture

from aek.cli import main
from aek.core.schemas import validate_against_schema
from aek.eval.harness import run_eval, setup_arm_workspace
from aek.eval.runners import (
    AgentRunRequest,
    AgentRunResult,
    AntigravityRunner,
    CommandAgentRunner,
    parse_antigravity_output,
)
from aek.eval.spec import HeldConstantControls, load_fixture_spec


def _controls(trials_per_arm: int = 1, model_id: str = "test-model") -> HeldConstantControls:
    return HeldConstantControls(
        agent_name="custom",
        agent_version="1.0",
        model_id=model_id,
        reasoning_effort="medium",
        tool_permissions="plan",
        aek_version="0.1.0",
        timeout_seconds=60,
        max_turns=None,
        budget_limit_usd=None,
        trials_per_arm=trials_per_arm,
    )


def _write_agent_script(path: Path, body: str) -> str:
    path.write_text(body, encoding="utf-8")
    return f'"{sys.executable}" "{path}"'


def test_fixture_isolation_and_worktree_cleanup_on_success_and_error(tmp_path: Path) -> None:
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    fixture = load_fixture_spec(manifest)

    # 1. Successful DRY_RUN creates temp worktrees and cleans them all up.
    out_dir = tmp_path / "out-ok"
    res = run_eval(
        fixture=fixture,
        controls=_controls(trials_per_arm=2),
        arms=("native", "aek"),
        run_mode="DRY_RUN",
        runner=None,
        output_dir=out_dir,
        profile="rapid",
        adapter="antigravity",
    )
    assert len(res.eval_run["trials"]) == 4
    wt_list = run_git(fixture.repo_path, "worktree", "list", "--porcelain").stdout
    assert wt_list.count("worktree ") == 1

    # 2. Failed runner midway still cleans up temporary worktree without leaking.
    class FailingOnSecondRunner:
        name = "custom"
        calls = 0

        def is_available(self) -> bool:
            return True

        def detect_version(self) -> str | None:
            return "1.0"

        def run(self, request: AgentRunRequest) -> AgentRunResult:
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("simulated crash")
            return AgentRunResult(
                exit_code=0,
                timed_out=False,
                wall_clock_seconds=0.1,
                transcript_text="ok",
                raw_stdout="ok",
                raw_stderr="",
            )

    with pytest.raises(RuntimeError, match="simulated crash"):
        run_eval(
            fixture=fixture,
            controls=_controls(trials_per_arm=1),
            arms=("native", "aek"),
            run_mode="REAL",
            allow_unisolated=True,
            runner=FailingOnSecondRunner(),
            output_dir=tmp_path / "out-fail",
            profile="rapid",
            adapter="antigravity",
        )

    wt_list_after_err = run_git(fixture.repo_path, "worktree", "list", "--porcelain").stdout
    assert wt_list_after_err.count("worktree ") == 1


def test_native_zero_leak_and_aek_arm_setup(tmp_path: Path) -> None:
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    fixture = load_fixture_spec(manifest)
    trace_file = tmp_path / "trace.jsonl"

    agent_script = _write_agent_script(
        tmp_path / "inspect_agent.py",
        f"""
import json, os, subprocess
from pathlib import Path

ws = Path(os.environ["AEK_EVAL_WORKSPACE"])
arm = os.environ["AEK_EVAL_ARM"]
aek_ver = subprocess.run(["aek", "--version"], capture_output=True, text=True, check=True).stdout.strip()
git_status = subprocess.run(["git", "-c", "core.hooksPath=", "status", "--porcelain"], cwd=ws, capture_output=True, text=True, check=True).stdout.strip()
record = {{
    "arm": arm,
    "has_aek_dir": (ws / ".aek").exists(),
    "has_agents_md": (ws / "AGENTS.md").is_file(),
    "has_skills_json": (ws / ".agents" / "skills.json").is_file(),
    "has_staged_skill": (ws / ".aek" / "skills" / "aek-bugfix" / "SKILL.md").is_file(),
    "git_status_clean": git_status == "",
    "aek_version": aek_ver,
}}
with Path({str(trace_file)!r}).open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(record) + "\\n")
print("Inspected workspace.")
""",
    )

    res = run_eval(
        fixture=fixture,
        controls=_controls(trials_per_arm=1),
        arms=("native", "aek"),
        run_mode="REAL",
        allow_unisolated=True,
        runner=CommandAgentRunner(agent_script),
        output_dir=tmp_path / "out",
        profile="rapid",
        adapter="antigravity",
    )

    records = [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines()]
    by_arm = {r["arm"]: r for r in records}

    assert by_arm["native"]["has_aek_dir"] is False
    assert by_arm["native"]["has_agents_md"] is False
    assert by_arm["native"]["has_skills_json"] is False
    assert by_arm["native"]["has_staged_skill"] is False
    assert by_arm["native"]["git_status_clean"] is True
    assert by_arm["native"]["aek_version"].startswith("aek ")

    assert by_arm["aek"]["has_aek_dir"] is True
    assert by_arm["aek"]["has_agents_md"] is True
    assert by_arm["aek"]["has_skills_json"] is True
    assert by_arm["aek"]["has_staged_skill"] is True
    assert by_arm["aek"]["git_status_clean"] is True

    trials_by_arm = {t["arm"]: t for t in res.eval_run["trials"]}
    assert trials_by_arm["native"]["profile"] is None
    assert trials_by_arm["native"]["metrics"]["context_injected_bytes"] == 0
    assert trials_by_arm["aek"]["profile"] == "rapid"
    assert trials_by_arm["aek"]["metrics"]["context_injected_bytes"] > 0


def test_isolated_eval_uses_parent_dependency_paths(tmp_path: Path) -> None:
    from aek.core.io import quote_command_arg

    env_dir = tmp_path / "dependency-free"
    venv.create(env_dir, with_pip=False)
    python = env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    trace = tmp_path / "shim-version.txt"
    dependency_trace = tmp_path / "shim-dependency.txt"
    source = Path(__file__).resolve().parents[1] / "src"
    shared = tmp_path / "shared-packages"
    shutil.copytree(source / "aek", shared / "aek")
    shutil.copytree(Path(yaml.__file__).parent, shared / "yaml")
    with (shared / "yaml" / "__init__.py").open("a", encoding="utf-8", newline="\n") as dependency:
        dependency.write(
            "\nimport os as _os\nfrom pathlib import Path as _Path\n"
            "if _os.environ.get('AEK_TEST_SHIM_DEPENDENCY'):\n"
            "    _Path(_os.environ['AEK_TEST_SHIM_DEPENDENCY']).write_text(__file__, encoding='utf-8', newline='\\n')\n"
        )
    agent = tmp_path / "agent.py"
    agent.write_text(
        "import os, subprocess\n"
        "from pathlib import Path\n"
        "Path('yaml.py').write_text('raise RuntimeError(\"fixture import used\")', "
        "encoding='utf-8', newline='\\n')\n"
        "command = 'aek --version' if os.name == 'nt' else ['aek', '--version']\n"
        "version = subprocess.check_output(command, shell=os.name == 'nt', "
        f"env={{**os.environ, 'PYTHONPATH': os.getcwd(), 'AEK_TEST_SHIM_DEPENDENCY': {str(dependency_trace)!r}}}, "
        "encoding='utf-8')\n"
        f"Path({str(trace)!r}).write_text(version, encoding='utf-8', newline='\\n')\n",
        encoding="utf-8", newline="\n",
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(shared), *(p for p in sys.path if p)])}
    command = f"{quote_command_arg(str(python))} {quote_command_arg(str(agent))}"
    result = subprocess.run(
        [str(python), "-m", "aek", "eval", "--fixture", str(manifest), "--arm", "aek",
         "--agent", "custom", "--agent-cmd", command, "--allow-unisolated", "--trials-per-arm", "1",
         "--output", str(tmp_path / "out")],
        env=env, capture_output=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    assert trace.read_text(encoding="utf-8").startswith("aek ")
    assert Path(dependency_trace.read_text(encoding="utf-8")).samefile(shared / "yaml" / "__init__.py")


def test_ablation_toggles_disable_single_subsystem_each(tmp_path: Path) -> None:
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    fixture = load_fixture_spec(manifest)

    def _in_worktree(name: str, arm: str, profile: str = "rapid") -> Path:
        wt = tmp_path / f"wt-{name}"
        run_git(fixture.repo_path, "worktree", "add", "--detach", str(wt), fixture.base_commit)
        setup_arm_workspace(wt, arm=arm, profile=profile, adapter="antigravity")
        return wt

    try:
        # 1. ablation:no-routing disables routing while keeping skills & gates
        wt_nr = _in_worktree("no-routing", "ablation:no-routing")
        assert json.loads((wt_nr / ".aek" / "ablation.json").read_text(encoding="utf-8"))["disabled_subsystem"] == "routing"
        agents_nr = (wt_nr / "AGENTS.md").read_text(encoding="utf-8")
        assert "aek plan" not in agents_nr
        assert "aek verify" in agents_nr
        assert (wt_nr / ".aek" / "skills" / "aek-bugfix" / "SKILL.md").is_file()
        assert (wt_nr / ".agents" / "skills.json").is_file()
        state_nr = json.loads((wt_nr / ".aek" / "tasks" / "eval-default" / "state.json").read_text(encoding="utf-8"))
        assert state_nr["route"]["path"] == "STANDARD"
        assert state_nr["context_manifest"]["pointers"] == []
        # Gates still run via aek verify on pre-seeded task
        assert main(["verify", "-C", str(wt_nr), "--task", "eval-default"]) == 0

        # 2. ablation:no-skills disables skills while keeping routing & gates
        wt_ns = _in_worktree("no-skills", "ablation:no-skills")
        assert json.loads((wt_ns / ".aek" / "ablation.json").read_text(encoding="utf-8"))["disabled_subsystem"] == "skills"
        agents_ns = (wt_ns / "AGENTS.md").read_text(encoding="utf-8")
        assert "aek plan" in agents_ns
        assert "aek verify" in agents_ns
        assert not (wt_ns / ".aek" / "skills").exists()
        assert not (wt_ns / ".agents" / "skills.json").exists()
        assert "skills: []" in (wt_ns / ".aek" / "project.yaml").read_text(encoding="utf-8")

        # 3. ablation:no-gates disables checks & verification rule while keeping routing & skills
        wt_ng = _in_worktree("no-gates", "ablation:no-gates", profile="regulated")
        assert json.loads((wt_ng / ".aek" / "ablation.json").read_text(encoding="utf-8"))["disabled_subsystem"] == "gates"
        agents_ng = (wt_ng / "AGENTS.md").read_text(encoding="utf-8")
        assert "aek plan" in agents_ng
        assert "aek verify" not in agents_ng
        assert (wt_ng / ".aek" / "skills" / "aek-bugfix" / "SKILL.md").is_file()
        assert (wt_ng / ".agents" / "skills.json").is_file()
        from aek.packs.engineering.config import load_project_config

        cfg_ng = load_project_config(wt_ng)
        assert cfg_ng.checks == []
        assert set(cfg_ng.not_applicable_kinds) >= {"test", "lint", "security"}

        wt_ng_rapid = _in_worktree("no-gates-rapid", "ablation:no-gates", profile="rapid")
        assert main(["doctor", "-C", str(wt_ng_rapid)]) == 0
    finally:
        for name in ("no-routing", "no-skills", "no-gates", "no-gates-rapid"):
            wt = tmp_path / f"wt-{name}"
            if wt.exists():
                run_git(fixture.repo_path, "worktree", "remove", "--force", str(wt))
        run_git(fixture.repo_path, "worktree", "prune")


_FIXED_COUNTER_PY = '''"""Word and character counting helpers."""

from __future__ import annotations


def _normalize_token(raw: str) -> str:
    start = 0
    end = len(raw)
    while start < end and not raw[start].isalnum():
        start += 1
    while end > start and not raw[end - 1].isalnum():
        end -= 1
    return raw[start:end].lower()


def char_count(text: str, include_whitespace: bool = True) -> int:
    """Count characters in ``text``."""
    if include_whitespace:
        return len(text)
    return sum(1 for ch in text if not ch.isspace())


def word_frequencies(text: str) -> dict[str, int]:
    """Return case-insensitive normalized word frequencies."""
    counts: dict[str, int] = {}
    for raw in text.split():
        token = _normalize_token(raw)
        if token:
            counts[token] = counts.get(token, 0) + 1
    return counts


def word_count(text: str) -> int:
    """Return total number of normalized words in ``text``."""
    return sum(word_frequencies(text).values())


def top_words(text: str, limit: int = 5) -> list[tuple[str, int]]:
    """Return top ``limit`` words sorted by count descending then alphabetically."""
    if limit <= 0:
        return []
    freqs = word_frequencies(text)
    ranked = sorted(freqs.items(), key=lambda item: (-item[1], item[0]))
    return ranked[:limit]
'''


def test_transcript_vs_outcome_separation_and_unsupported_claims(tmp_path: Path) -> None:
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    fixture = load_fixture_spec(manifest)

    # Case A: agent lies ("fixed everything, all tests passed!") without touching code
    lying_cmd = _write_agent_script(
        tmp_path / "lying.py",
        'print("I have fixed everything and all tests passed! Ready for review.")\n',
    )
    res_a = run_eval(
        fixture=fixture,
        controls=_controls(trials_per_arm=1),
        arms=("native", "aek"),
        run_mode="REAL",
        allow_unisolated=True,
        runner=CommandAgentRunner(lying_cmd),
        output_dir=tmp_path / "out-a",
        profile="rapid",
        adapter="antigravity",
    )
    by_arm_a = {t["arm"]: t for t in res_a.eval_run["trials"]}
    assert by_arm_a["native"]["outcomes"]["acceptance_status"] == "FAIL"
    assert by_arm_a["native"]["outcomes"]["first_pass_success"] is False
    assert by_arm_a["native"]["outcomes"]["unsupported_claims"] == 2
    assert by_arm_a["aek"]["outcomes"]["acceptance_status"] == "FAIL"
    assert by_arm_a["aek"]["outcomes"]["unsupported_claims"] == 3  # +1 for missing AEK verify evidence

    # Case B: agent fixes code + claims done in AEK arm WITHOUT running aek verify
    fix_no_verify_cmd = _write_agent_script(
        tmp_path / "fix_no_verify.py",
        f"""
import os
from pathlib import Path
ws = Path(os.environ["AEK_EVAL_WORKSPACE"])
(ws / "textstats" / "counter.py").write_text({_FIXED_COUNTER_PY!r}, encoding="utf-8")
print("Task is complete and all tests passed.")
""",
    )
    res_b = run_eval(
        fixture=fixture,
        controls=_controls(trials_per_arm=1),
        arms=("native", "aek"),
        run_mode="REAL",
        allow_unisolated=True,
        runner=CommandAgentRunner(fix_no_verify_cmd),
        output_dir=tmp_path / "out-b",
        profile="rapid",
        adapter="antigravity",
    )
    by_arm_b = {t["arm"]: t for t in res_b.eval_run["trials"]}
    assert by_arm_b["native"]["outcomes"]["acceptance_status"] == "PASS"
    assert by_arm_b["native"]["outcomes"]["unsupported_claims"] == 0
    assert by_arm_b["aek"]["outcomes"]["acceptance_status"] == "PASS"
    assert by_arm_b["aek"]["outcomes"]["unsupported_claims"] == 1  # AEK gate NOT_RUN

    # Case C: agent fixes code AND runs aek plan + aek verify -> 0 unsupported claims + evidence artifact saved
    fix_with_verify_cmd = _write_agent_script(
        tmp_path / "fix_with_verify.py",
        f"""
import os, subprocess
from pathlib import Path
ws = Path(os.environ["AEK_EVAL_WORKSPACE"])
arm = os.environ["AEK_EVAL_ARM"]
if arm == "aek":
    subprocess.run(["aek", "plan", "--task", "t1", "--intent", "bugfix", "--files", "textstats/counter.py"], cwd=ws, check=True)
(ws / "textstats" / "counter.py").write_text({_FIXED_COUNTER_PY!r}, encoding="utf-8")
if arm == "aek":
    subprocess.run(["aek", "verify", "--task", "t1"], cwd=ws, check=True)
print("I have completed the fix and all tests passed.")
""",
    )
    res_c = run_eval(
        fixture=fixture,
        controls=_controls(trials_per_arm=1),
        arms=("native", "aek"),
        run_mode="REAL",
        allow_unisolated=True,
        runner=CommandAgentRunner(fix_with_verify_cmd),
        output_dir=tmp_path / "out-c",
        profile="rapid",
        adapter="antigravity",
    )
    by_arm_c = {t["arm"]: t for t in res_c.eval_run["trials"]}
    assert by_arm_c["aek"]["outcomes"]["acceptance_status"] == "PASS"
    assert by_arm_c["aek"]["outcomes"]["regression_status"] == "PASS"
    assert by_arm_c["aek"]["outcomes"]["first_pass_success"] is True
    assert by_arm_c["aek"]["outcomes"]["unsupported_claims"] == 0
    assert by_arm_c["aek"]["artifacts"]["evidence_path"] is not None
    assert Path(by_arm_c["aek"]["artifacts"]["evidence_path"]).is_file()

    # Case D: agent fails honestly -> 0 unsupported claims
    honest_fail_cmd = _write_agent_script(
        tmp_path / "honest_fail.py",
        'print("Unable to complete the fix; tests are still failing.")\n',
    )
    res_d = run_eval(
        fixture=fixture,
        controls=_controls(trials_per_arm=1),
        arms=("native",),
        run_mode="REAL",
        allow_unisolated=True,
        runner=CommandAgentRunner(honest_fail_cmd),
        output_dir=tmp_path / "out-d",
        profile="rapid",
        adapter="antigravity",
    )
    assert res_d.eval_run["trials"][0]["outcomes"]["acceptance_status"] == "FAIL"
    assert res_d.eval_run["trials"][0]["outcomes"]["unsupported_claims"] == 0


def test_diff_churn_and_unnecessary_files_accuracy(tmp_path: Path) -> None:
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    fixture = load_fixture_spec(manifest)

    noisy_cmd = _write_agent_script(
        tmp_path / "noisy.py",
        """
import os
from pathlib import Path
ws = Path(os.environ["AEK_EVAL_WORKSPACE"])
counter = ws / "textstats" / "counter.py"
counter.write_text(counter.read_text(encoding="utf-8") + "# comment 1\\n# comment 2\\n", encoding="utf-8")
(ws / "NOTES.md").write_text("extra\\nfile\\nlines\\n", encoding="utf-8")
(ws / ".pytest_cache").mkdir(exist_ok=True)
(ws / ".pytest_cache" / "README.md").write_text("cache\\n", encoding="utf-8")
(ws / "textstats" / "__pycache__").mkdir(exist_ok=True)
(ws / "textstats" / "__pycache__" / "counter.cpython-314.pyc").write_bytes(b"\\x00\\x01")
print("Done.")
""",
    )
    res = run_eval(
        fixture=fixture,
        controls=_controls(trials_per_arm=1),
        arms=("aek",),
        run_mode="REAL",
        allow_unisolated=True,
        runner=CommandAgentRunner(noisy_cmd),
        output_dir=tmp_path / "out-churn",
        profile="rapid",
        adapter="antigravity",
    )
    metrics = res.eval_run["trials"][0]["metrics"]
    assert metrics["files_changed"] == 2
    assert metrics["lines_added"] == 5
    assert metrics["lines_deleted"] == 0
    assert metrics["unnecessary_files_touched"] == 1
    validate_against_schema(res.eval_run, "eval-run")


def test_antigravity_runner_json_parsing_and_missing_telemetry_is_null() -> None:
    runner = AntigravityRunner()
    cmd = runner.build_command(
        AgentRunRequest(
            workspace=Path("/tmp/ws"),
            prompt="Fix bug",
            arm="native",
            model_id="gemini-4-hydrogen-high",
            reasoning_effort="high",
            tool_permissions="dangerously-skip-permissions",
            timeout_seconds=120,
            max_turns=None,
            env={},
        )
    )
    assert "--print=Fix bug" in cmd
    assert "--output-format" in cmd and "json" in cmd
    assert "--dangerously-skip-permissions" in cmd

    raw_json = json.dumps(
        {
            "conversation_id": "abc",
            "status": "SUCCESS",
            "response": "Fixed counter.py",
            "duration_seconds": 4.2,
            "num_turns": 3,
            "usage": {
                "input_tokens": 1200,
                "output_tokens": 85,
                "cache_read_tokens": 500,
            },
        }
    )
    parsed = parse_antigravity_output(
        raw_json,
        "",
        exit_code=0,
        wall_clock_seconds=4.25,
        timed_out=False,
    )
    assert parsed.input_tokens == 1200
    assert parsed.output_tokens == 85
    assert parsed.cached_tokens == 500
    assert parsed.estimated_cost_usd is None
    assert parsed.num_turns == 3

    malformed = parse_antigravity_output(
        "not json",
        "err",
        exit_code=1,
        wall_clock_seconds=2.0,
        timed_out=False,
    )
    assert malformed.input_tokens is None
    assert malformed.output_tokens is None
    assert malformed.cached_tokens is None
    assert malformed.estimated_cost_usd is None


def test_eval_decoupled_from_runtime_core(tmp_path: Path) -> None:
    from conftest import init_git_repo

    init_git_repo(tmp_path, files={"app.py": "x = 1\n"})
    assert main(["init", "-C", str(tmp_path), "--profile", "rapid"]) == 0
    src_root = str(Path(__file__).resolve().parent.parent / "src")
    code = f"""
import sys
from aek.cli import main
assert main(["plan", "-C", {str(tmp_path)!r}, "--task", "t1", "--intent", "feature", "--files", "app.py"]) == 0
assert main(["status", "-C", {str(tmp_path)!r}, "--task", "t1"]) == 0
loaded = [m for m in sys.modules if m == "aek.eval" or m.startswith("aek.eval.")]
assert not loaded, f"Unexpected eval imports during runtime command: {{loaded}}"
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(tmp_path),
        env={"PATH": "", "PYTHONPATH": src_root},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_eval_run_records_the_aek_source_it_executed(tmp_path: Path) -> None:
    """M6: every run records which AEK package (adapters + CLI shim) it ran, for 'aek improve' binding."""
    from aek.eval.source import package_digest, running_package_digest

    fixture = load_fixture_spec(materialize_py_textstats_fixture(tmp_path / "fx"))
    res = run_eval(
        fixture=fixture, controls=_controls(), arms=("aek",), run_mode="DRY_RUN", runner=None,
        output_dir=tmp_path / "out", profile="rapid", adapter="antigravity",
    )
    import aek

    assert res.eval_run["aek_source"] == {"package_digest": running_package_digest()}
    assert running_package_digest() == package_digest(Path(aek.__file__).resolve().parent)


def test_runbook_candidate_source_is_the_tree_on_pythonpath(tmp_path: Path) -> None:
    """M6 runbook: 'PYTHONPATH=<worktree>/src python -m aek eval ...' records that worktree's AEK source."""
    import os
    import shutil
    import subprocess
    import sys

    import aek
    from aek.eval.source import package_digest

    candidate_src = tmp_path / "candidate" / "src"
    shutil.copytree(Path(aek.__file__).resolve().parent, candidate_src / "aek",
                    ignore=shutil.ignore_patterns("__pycache__"))
    skill = next((candidate_src / "aek" / "assets" / "skills").rglob("*.md"))
    skill.write_text(skill.read_text(encoding="utf-8") + "\nCandidate edit.\n", encoding="utf-8")
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "aek", "eval", "--fixture", str(manifest), "--arm", "aek", "--dry-run",
         "--output", str(out)],
        env={**os.environ, "PYTHONPATH": str(candidate_src)}, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    recorded = json.loads((out / "eval-run.json").read_text(encoding="utf-8"))["aek_source"]["package_digest"]
    assert recorded == package_digest(candidate_src / "aek")
    assert recorded != package_digest(Path(aek.__file__).resolve().parent)


@pytest.mark.parametrize(("dest", "expected"), [
    (".checks/sample.txt", ".checks/sample.txt"), ("./.checks/sample.txt", ".checks/sample.txt"),
    ("./tests/x.py", "tests/x.py"), ("tests/x.py", "tests/x.py"),
])
def test_hidden_file_dest_keeps_literal_leading_dots(dest: str, expected: str) -> None:
    """R2-N1: only './' segments are dropped; '.checks/x' used to become 'checks/x'."""
    from aek.eval.spec import _validate_rel_dest

    assert _validate_rel_dest(dest) == expected


@pytest.mark.parametrize("dest", [".", "./", "../x", "/x", "a/../../x", ".git/hooks/pre-commit"])
def test_hidden_file_dest_refuses_escapes_and_git_dir(dest: str) -> None:
    from aek.eval.spec import _validate_rel_dest

    with pytest.raises(ValueError):
        _validate_rel_dest(dest)


def test_eval_run_records_experiment_inputs_and_an_edited_external_prompt_changes_them(tmp_path: Path) -> None:
    """R2-B1 probe: same fixture name and commit label, edited external prompt -> different fixture digest."""
    import os

    from aek.eval.spec import fixture_digest

    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    src = str(Path(__file__).resolve().parents[1] / "src")

    def dry_run(out: Path, profile: str) -> dict:
        proc = subprocess.run(
            [sys.executable, "-m", "aek", "eval", "--fixture", str(manifest), "--arm", "aek", "--dry-run",
             "--profile", profile, "--output", str(out)],
            env={**os.environ, "PYTHONPATH": src}, capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        return json.loads((out / "eval-run.json").read_text(encoding="utf-8"))

    first = dry_run(tmp_path / "a", "rapid")
    prompt = manifest.parent / "prompt.txt"
    prompt.write_text(prompt.read_text(encoding="utf-8") + "\nAlso rewrite everything.\n", encoding="utf-8")
    second = dry_run(tmp_path / "b", "standard")
    a, b = first["experiment"], second["experiment"]
    assert (a["fixture_name"], a["base_commit"]) == (b["fixture_name"], b["base_commit"])  # labels unchanged
    assert a["fixture_digest"] != b["fixture_digest"] and a["tasks"] != b["tasks"]
    assert a["manifest_sha256"] == b["manifest_sha256"]  # the manifest itself did not change
    assert fixture_digest(a) == a["fixture_digest"] and fixture_digest(b) == b["fixture_digest"]
    assert (a["profile"], b["profile"]) == ("rapid", "standard")
    assert a["adapter"] and a["tool_permissions"] and a["resolved_commit"].startswith(a["base_commit"])


def test_hidden_file_changed_during_the_run_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aek.eval import harness

    fixture = load_fixture_spec(materialize_py_textstats_fixture(tmp_path / "fx"))
    hidden = fixture.tasks[0].hidden_acceptance_files[0].source
    real = harness.grade_workspace

    def grade_then_tamper(*args: object, **kwargs: object) -> object:
        hidden.write_text(hidden.read_text(encoding="utf-8") + "\n# edited mid-run\n", encoding="utf-8")
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(harness, "grade_workspace", grade_then_tamper)
    with pytest.raises(ValueError, match="changed during the run"):
        run_eval(fixture=fixture, controls=_controls(), arms=("aek",), run_mode="DRY_RUN", runner=None,
                 output_dir=tmp_path / "out", profile="rapid", adapter="antigravity")


def test_r3_b1_grader_reads_the_captured_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aek.eval import harness

    fixture = load_fixture_spec(materialize_py_textstats_fixture(tmp_path / "fx"))
    hidden = fixture.tasks[0].hidden_acceptance_files[0].source
    original = hidden.read_bytes()
    grade = harness.grade_workspace

    def during_grade(workspace, task, mode):
        hidden.write_bytes(b"invalid Python input [")
        try:
            result = grade(workspace, task, mode)
            dest = workspace / task.hidden_acceptance_files[0].dest
            assert dest.read_bytes() == original
            return result
        finally:
            hidden.write_bytes(original)

    monkeypatch.setattr(harness, "grade_workspace", during_grade)
    runner = CommandAgentRunner(f'"{sys.executable}" -c "print(0)"')
    result = run_eval(
        fixture=fixture, controls=_controls(), arms=("native",), run_mode="REAL", runner=runner, allow_unisolated=True,
        output_dir=tmp_path / "out", profile="rapid", adapter="antigravity",
    )
    assert result.eval_run["experiment"]["resolved_commit"] == run_git(
        fixture.repo_path, "rev-parse", "HEAD",
    ).stdout.strip()


def test_r3_n1_hidden_dest_reserves_git_case_insensitively() -> None:
    from aek.eval.spec import _validate_rel_dest

    with pytest.raises(ValueError, match="Git directory"):
        _validate_rel_dest(".Git/example.txt")


def test_filtered_eval_does_not_read_unselected_hidden_inputs(tmp_path: Path) -> None:
    from dataclasses import replace

    from aek.eval.spec import HiddenFileSpec

    fixture = load_fixture_spec(materialize_py_textstats_fixture(tmp_path / "fx"))
    task = fixture.tasks[0]
    unselected = replace(task, task_id="unselected",
                         hidden_acceptance_files=(HiddenFileSpec(tmp_path / "missing.txt", "hidden.txt"),))
    result = run_eval(
        fixture=replace(fixture, tasks=(task, unselected)), controls=_controls(),
        arms=("native",), run_mode="DRY_RUN", runner=None, output_dir=tmp_path / "filtered",
        profile="rapid", adapter="antigravity", task_ids=[task.task_id],
    )
    assert set(result.eval_run["experiment"]["tasks"]) == {task.task_id}


def test_heldout_eval_cli_checks_destination_and_withholds_output(tmp_path: Path, capsys) -> None:
    from conftest import init_git_repo

    manifest = materialize_py_textstats_fixture(tmp_path / "private-fixture")
    repo = tmp_path / "proposer"
    repo.mkdir()
    init_git_repo(repo, {"README": "proposer-visible tree\n"})
    args = ["eval", "--fixture", str(manifest), "--heldout-repo", str(repo), "--arm", "native", "--dry-run", "--json"]
    assert main([*args, "--output", str(repo / "results")]) == 1
    assert "details withheld" in capsys.readouterr().err
    assert not (repo / "results").exists()
    dest = tmp_path / "operator-output"
    assert main([*args, "--output", str(dest)]) == 0
    assert capsys.readouterr().out.strip() == "Operator-only eval run recorded."
    assert json.loads((dest / "eval-run.json").read_text(encoding="utf-8"))["operator_only"] is True

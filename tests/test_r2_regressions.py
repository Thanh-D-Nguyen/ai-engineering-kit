"""Regression tests for Gate R2 findings (2 P0, 4 P1, 5 P2, 3 P3)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aek.cli import main
from aek.core.io import _quote_windows_cmd_arg, quote_command_arg, redact_secrets
from aek.core.workflows import summarize_workflow_progress
from aek.eval.harness import run_eval, setup_arm_workspace
from aek.eval.report import format_markdown_report, summarize_eval_run
from aek.eval.runners import (
    AgentRunRequest,
    AgentRunResult,
    AntigravityRunner,
    ClaudeCodeRunner,
    CommandAgentRunner,
)
from aek.eval.spec import HeldConstantControls, load_fixture_spec
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.gates import evaluate_evidence_staleness
from aek.packs.engineering.router import RoutingInputs, classify_and_route
from aek.quality.gates import evidence_file_path
from aek.quality.runner import run_deterministic_check
from conftest import init_git_repo, run_git
from fixtures.py_textstats.build import materialize_py_textstats_fixture


def _py_ok_check() -> dict[str, object]:
    return {
        "id": "ok-test",
        "kind": "test",
        "command": f"{quote_command_arg(sys.executable)} -c \"print('ok')\"",
        "required": True,
    }


def _py_ok_lint() -> dict[str, object]:
    return {
        "id": "ok-lint",
        "kind": "lint",
        "command": f"{quote_command_arg(sys.executable)} -c \"print('lint')\"",
        "required": True,
    }


def test_r2_p0_1_probe1_deep_task_touching_sensitive_path_requires_human_approval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Probe 1: pre-existing DEEP task editing sensitive_paths must update risk and require human gate."""
    repo = tmp_path / "p0-1"
    repo.mkdir()
    init_git_repo(
        repo,
        files={
            "src/app.py": "x = 1\n",
            "src/auth/sec.py": "SECRET = 'v1'\n",
        },
    )
    cfg_data = build_default_project_config(repo, name="p0-1", profile="standard")
    cfg_data["sensitive_paths"] = ["src/auth/**"]
    cfg_data["checks"] = [_py_ok_check(), _py_ok_lint()]
    write_project_config(repo, cfg_data)
    run_git(repo, "add", ".aek/project.yaml")
    run_git(repo, "commit", "-m", "add config")

    assert (
        main(
            [
                "plan",
                "-C",
                str(repo),
                "--task",
                "p1",
                "--files",
                "src/app.py",
                "--path",
                "DEEP",
            ]
        )
        == 0
    )

    # Edit sensitive file after planning on DEEP
    (repo / "src" / "auth" / "sec.py").write_text("SECRET = 'v2'\n", encoding="utf-8")

    # Even with semantic PASS recorded, verify MUST block (exit 2 / PARTIAL) on sensitive_path human gate
    rc = main(
        [
            "verify",
            "-C",
            str(repo),
            "--task",
            "p1",
            "--record-semantic",
            "architecture-and-requirements=PASS",
            "--notes",
            "Reviewed",
        ]
    )
    assert rc == 2

    state = json.loads((repo / ".aek" / "tasks" / "p1" / "state.json").read_text(encoding="utf-8"))
    assert state["classification"]["risk"] == "high"
    assert state["classification"]["signals"]["sensitive_paths_matched"] == ["src/auth/sec.py"]
    assert any(e["trigger"] == "sensitive_path_touched" for e in state["escalations"])

    ev = json.loads(evidence_file_path(repo, "p1").read_text(encoding="utf-8"))
    assert ev["overall_status"] == "PARTIAL"
    hum = {h["id"]: h for h in ev["human_decisions"]}
    assert "sensitive_path" in hum
    assert hum["sensitive_path"]["status"] == "NOT_RUN"

    # Interactive human approval clears the block (exit 0 / PASS)
    monkeypatch.setattr("aek.cli.is_interactive_tty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda: "y")
    assert (
        main(
            [
                "approve",
                "-C",
                str(repo),
                "--task",
                "p1",
                "--gate",
                "sensitive_path",
                "--status",
                "PASS",
                "--decision",
                "approved",
                "--rationale",
                "Reviewed auth diff",
                "--approver",
                "owner",
            ]
        )
        == 0
    )


def test_r2_p0_2_probes_4a_4b_symlink_write_containment(tmp_path: Path) -> None:
    """Probes 4A & 4B: symlinked .aek/tasks or skill/adapter directories cannot write outside repo_root."""
    if not hasattr(os, "symlink"):
        pytest.skip("Symlinks unavailable on this platform")

    outside_tasks = tmp_path / "outside-tasks"
    outside_tasks.mkdir()
    outside_skill = tmp_path / "outside-skill"
    outside_skill.mkdir()
    outside_agents = tmp_path / "outside-agents"
    outside_agents.mkdir()

    # Probe 4A: symlinked .aek/tasks -> outside_tasks
    repo_a = tmp_path / "repo-4a"
    repo_a.mkdir()
    init_git_repo(repo_a, files={"app.py": "x = 1\n"})
    assert main(["init", "-C", str(repo_a), "--profile", "rapid", "--no-sync"]) == 0
    (repo_a / ".aek" / "tasks").symlink_to(outside_tasks)

    assert main(["plan", "-C", str(repo_a), "--task", "p4a", "--files", "app.py"]) == 1
    assert not (outside_tasks / "p4a").exists()

    # Probe 4B: symlinked .aek/skills/aek-feature -> outside_skill (aborts before mutating AGENTS.md)
    repo_b = tmp_path / "repo-4b"
    repo_b.mkdir()
    init_git_repo(repo_b, files={"app.py": "x = 1\n", "AGENTS.md": "# User rules\n"})
    orig_agents = (repo_b / "AGENTS.md").read_bytes()
    assert main(["init", "-C", str(repo_b), "--profile", "rapid", "--no-sync"]) == 0
    (repo_b / ".aek" / "skills").mkdir(parents=True)
    (repo_b / ".aek" / "skills" / "aek-feature").symlink_to(outside_skill)

    assert main(["sync", "-C", str(repo_b)]) == 1
    assert not (outside_skill / "SKILL.md").exists()
    assert (repo_b / "AGENTS.md").read_bytes() == orig_agents

    # Symlinked .agents directory -> outside_agents also rejected before writing
    (repo_b / ".aek" / "skills" / "aek-feature").unlink()
    (repo_b / ".agents").symlink_to(outside_agents)
    assert main(["sync", "-C", str(repo_b)]) == 1
    assert not (outside_agents / "skills.json").exists()
    assert (repo_b / "AGENTS.md").read_bytes() == orig_agents

    # Directory adapter (.claude/skills/aek-feature) symlinked outside repo also rejected
    repo_c = tmp_path / "repo-4b-claude"
    repo_c.mkdir()
    init_git_repo(repo_c, files={"app.py": "x = 1\n"})
    assert (
        main(["init", "-C", str(repo_c), "--profile", "rapid", "--adapter", "claude-code", "--no-sync"])
        == 0
    )
    (repo_c / ".claude" / "skills").mkdir(parents=True)
    (repo_c / ".claude" / "skills" / "aek-feature").symlink_to(outside_skill)
    assert main(["sync", "-C", str(repo_c)]) == 1
    assert not (outside_skill / "SKILL.md").exists()
    assert not (repo_c / "CLAUDE.md").exists()


def test_r2_p1_1_probe3_semantic_not_applicable_rejected_on_required_gate(tmp_path: Path) -> None:
    """Probe 3: required semantic gate cannot be dismissed via NOT_APPLICABLE without check_waiver."""
    repo = tmp_path / "p1-1"
    repo.mkdir()
    init_git_repo(repo, files={"app.py": "x = 1\n"})
    cfg_data = build_default_project_config(repo, name="p1-1", profile="regulated")
    cfg_data["checks"] = [
        _py_ok_check(),
        _py_ok_lint(),
        {
            "id": "ok-sec",
            "kind": "security",
            "command": f"{quote_command_arg(sys.executable)} -c \"print('sec')\"",
            "required": True,
        },
    ]
    write_project_config(repo, cfg_data)
    assert main(["plan", "-C", str(repo), "--task", "p3", "--files", "app.py"]) == 0

    # Dismissing default architecture-and-requirements gate as NOT_APPLICABLE fails (even with notes)
    assert (
        main(
            [
                "verify",
                "-C",
                str(repo),
                "--task",
                "p3",
                "--record-semantic",
                "architecture-and-requirements=NOT_APPLICABLE",
            ]
        )
        == 1
    )
    assert (
        main(
            [
                "verify",
                "-C",
                str(repo),
                "--task",
                "p3",
                "--record-semantic",
                "architecture-and-requirements=NOT_APPLICABLE",
                "--notes",
                "trying to waive",
            ]
        )
        == 1
    )
    # Custom semantic gate NOT_APPLICABLE requires non-empty --notes
    assert (
        main(
            [
                "verify",
                "-C",
                str(repo),
                "--task",
                "p3",
                "--record-semantic",
                "custom-check=NOT_APPLICABLE",
            ]
        )
        == 1
    )
    assert main(["verify", "-C", str(repo), "--task", "p3"]) == 2

    # With explicit check_waiver for require_semantic_review_on + notes, NOT_APPLICABLE is accepted
    cfg_data["policy_overrides"] = {"require_semantic_review_on": []}
    cfg_data["check_waiver"] = {
        "decision": "waive-sem",
        "rationale": "Automated migration only",
        "approver": "lead",
        "decided_at": "2026-11-25T00:00:00Z",
        "waived_keys": ["require_semantic_review_on"],
    }
    write_project_config(repo, cfg_data)
    assert (
        main(
            [
                "verify",
                "-C",
                str(repo),
                "--task",
                "p3",
                "--record-semantic",
                "custom-check=NOT_APPLICABLE",
                "--notes",
                "Not relevant to script change",
            ]
        )
        == 0
    )


def test_r2_p1_2_probe2_fast_docs_task_editing_code_escalates_to_min_path_for_code(
    tmp_path: Path,
) -> None:
    """Probe 2: FAST non-code task editing a code file escalates to min_path_for_code and enforces semantic gate."""
    repo = tmp_path / "p1-2"
    repo.mkdir()
    init_git_repo(repo, files={"README.md": "# Hi\n", "src/app.py": "x = 1\n"})
    cfg_data = build_default_project_config(repo, name="p1-2", profile="standard")
    cfg_data["policy_overrides"] = {"min_path_for_code": "STANDARD"}
    cfg_data["checks"] = [_py_ok_check(), _py_ok_lint()]
    write_project_config(repo, cfg_data)
    run_git(repo, "add", ".aek/project.yaml")
    run_git(repo, "commit", "-m", "add config")

    assert main(["plan", "-C", str(repo), "--task", "p2", "--files", "README.md"]) == 0
    state_before = json.loads((repo / ".aek" / "tasks" / "p2" / "state.json").read_text(encoding="utf-8"))
    assert state_before["route"]["path"] == "FAST"

    (repo / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")

    # Must escalate to STANDARD and fail closed (exit 2 / PARTIAL) waiting on semantic review
    assert main(["verify", "-C", str(repo), "--task", "p2"]) == 2

    state_after = json.loads((repo / ".aek" / "tasks" / "p2" / "state.json").read_text(encoding="utf-8"))
    assert state_after["route"]["path"] == "STANDARD"
    assert any(e["to_path"] == "STANDARD" for e in state_after["escalations"])

    ev = json.loads(evidence_file_path(repo, "p2").read_text(encoding="utf-8"))
    assert ev["route_path"] == "STANDARD"
    assert ev["overall_status"] == "PARTIAL"
    assert ev["semantic"][0]["id"] == "architecture-and-requirements"
    assert ev["semantic"][0]["status"] == "NOT_RUN"


def test_r2_p1_3_spot_check_4_portable_python_and_missing_pytest_is_not_run(
    tmp_path: Path,
) -> None:
    """Spot-check #4: init writes portable python command (never AEK venv), missing pytest is NOT_RUN."""
    repo = tmp_path / "spot4"
    repo.mkdir()
    init_git_repo(
        repo,
        files={
            "pyproject.toml": "[project]\nname = 'spot4'\n",
            "tests/test_ok.py": "def test_ok():\n    assert True\n",
        },
    )
    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0
    cfg = load_project_config(repo)
    assert len(cfg.checks) == 1
    cmd = cfg.checks[0]["command"]
    assert cmd == ("python -m pytest -q" if os.name == "nt" else "python3 -m pytest -q")
    assert sys.executable not in cmd

    # Real venv without pytest -> No module named pytest -> NOT_RUN (exit 2), NOT FAIL (exit 1)
    venv_dir = repo / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv_dir)], check=True)
    # Re-init with --force so .venv relative command is detected
    assert main(["init", "-C", str(repo), "--profile", "rapid", "--force"]) == 0
    cfg_venv = load_project_config(repo)
    assert cfg_venv.checks[0]["command"].startswith(".venv")
    run_git(repo, "add", ".aek/project.yaml", ".aek/.gitignore", "AGENTS.md", ".agents/skills.json")
    run_git(repo, "commit", "-m", "adopt aek")

    assert main(["plan", "-C", str(repo), "--task", "t-spot", "--files", "tests/test_ok.py"]) == 0
    rc = main(["verify", "-C", str(repo), "--task", "t-spot"])
    assert rc == 2
    ev = json.loads(evidence_file_path(repo, "t-spot").read_text(encoding="utf-8"))
    assert ev["overall_status"] == "NOT_RUN"
    assert ev["deterministic"][0]["status"] == "NOT_RUN"
    assert "No module named pytest" in (ev["deterministic"][0]["reason"] or "")

    # Real test failure with ModuleNotFoundError inside test suite remains FAIL
    failing_res = run_deterministic_check(
        repo,
        {
            "id": "real-fail",
            "kind": "test",
            "command": (
                f"{quote_command_arg(sys.executable)} -c "
                "\"import sys; print('FAILED tests/test_x.py'); "
                "print('ModuleNotFoundError: No module named foo', file=sys.stderr); sys.exit(1)\""
            ),
        },
    )
    assert failing_res.status == "FAIL"


def test_r2_p1_4_probe5_secret_redaction_covers_aws_json_escaped_basic_auth_and_tokens(
    tmp_path: Path,
) -> None:
    """Probe 5: redact_secrets and live aek verify scrub AWS, JSON, escaped JSON, basic auth, and tokens."""
    sha = "b" * 64
    sample = (
        f"sha256={sha}\n"
        '{"input_tokens": 120000000, "output_tokens": 85000000}\n'
        "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\n"
        '{"api_key": "super_secret_json_key_999"}\n'
        'API_KEY=\\"super_secret_escaped_999\\"\n'
        '{"secret": \\"escaped_json_secret_value\\"}\n'
        "url=https://deploy_user:super_pass_123@registry.example.com/pkg\n"
        "GITHUB_TOKEN=custom_github_token_value_12345\n"
        "MY_CUSTOM_SECRET=very_secret_custom_value\n"
    )
    cleaned = redact_secrets(sample)
    assert sha in cleaned
    assert '"input_tokens": 120000000' in cleaned
    assert '"output_tokens": 85000000' in cleaned
    for leaked in (
        "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "super_secret_json_key_999",
        "super_secret_escaped_999",
        "escaped_json_secret_value",
        "super_pass_123",
        "custom_github_token_value_12345",
        "very_secret_custom_value",
    ):
        assert leaked not in cleaned
    assert "https://deploy_user:[REDACTED]@registry.example.com/pkg" in cleaned
    assert '{"api_key": "[REDACTED]"}' in cleaned
    assert 'API_KEY=\\"[REDACTED]\\"' in cleaned

    # Live aek verify redacts Probe 5 patterns from persisted evidence.json
    repo = tmp_path / "probe5"
    repo.mkdir()
    init_git_repo(
        repo,
        files={
            "app.py": "x = 1\n",
            "leak.py": (
                'print(\'{"api_key": "super_secret_json_key_999"}\')\n'
                "print('AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY')\n"
                "print('https://alice:s3cr3tp4ss@example.org/git')\n"
            ),
        },
    )
    cfg_data = build_default_project_config(repo, name="probe5", profile="rapid")
    cfg_data["checks"] = [
        {
            "id": "leak-probe5",
            "kind": "test",
            "command": f"{quote_command_arg(sys.executable)} leak.py",
        }
    ]
    write_project_config(repo, cfg_data)
    assert main(["plan", "-C", str(repo), "--task", "p5", "--files", "app.py"]) == 0
    assert main(["verify", "-C", str(repo), "--task", "p5"]) == 0
    ev_text = evidence_file_path(repo, "p5").read_text(encoding="utf-8")
    assert "super_secret_json_key_999" not in ev_text
    assert "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY" not in ev_text
    assert "s3cr3tp4ss" not in ev_text
    ev_data = json.loads(ev_text)
    tail = ev_data["deterministic"][0]["output_tail"]
    assert '{"api_key": "[REDACTED]"}' in tail
    assert "AWS_SECRET_ACCESS_KEY=[REDACTED]" in tail
    assert "https://alice:[REDACTED]@example.org/git" in tail


def test_r2_p2_1_probe4c_case_insensitive_sensitive_paths(tmp_path: Path) -> None:
    """Probe 4C: mixed-case paths match sensitive_paths and route to DEEP with risk=high."""
    repo = tmp_path / "p2-1"
    repo.mkdir()
    init_git_repo(repo, files={"src/auth/sec.py": "k = 1\n"})
    cfg_data = build_default_project_config(repo, name="p2-1", profile="standard")
    cfg_data["sensitive_paths"] = ["src/auth/**"]
    write_project_config(repo, cfg_data)
    cfg = load_project_config(repo)

    decision = classify_and_route(
        cfg,
        RoutingInputs(intent="feature", target_files=["src/AUTH/sec.py"]),
    )
    assert decision.path == "DEEP"
    assert decision.risk == "high"
    assert len(decision.sensitive_paths_matched) == 1


def test_r2_p2_2_probe7_evidence_staleness_detects_route_profile_and_gate_changes(
    tmp_path: Path,
) -> None:
    """Probe 7: escalating route or tightening profile marks prior evidence stale without file edits."""
    repo = tmp_path / "p2-2"
    repo.mkdir()
    init_git_repo(repo, files={"app.py": "x = 1\n"})
    cfg_data = build_default_project_config(repo, name="p2-2", profile="standard")
    cfg_data["checks"] = [_py_ok_check(), _py_ok_lint()]
    write_project_config(repo, cfg_data)
    run_git(repo, "add", ".aek/project.yaml")
    run_git(repo, "commit", "-m", "add config")

    assert main(["plan", "-C", str(repo), "--task", "p7", "--files", "app.py"]) == 0
    assert main(["verify", "-C", str(repo), "--task", "p7"]) == 0

    # 1. Escalate FAST -> DEEP via --security-impact without editing any source file
    assert (
        main(
            [
                "plan",
                "-C",
                str(repo),
                "--task",
                "p7",
                "--files",
                "app.py",
                "--security-impact",
            ]
        )
        == 0
    )
    cfg = load_project_config(repo)
    state = json.loads((repo / ".aek" / "tasks" / "p7" / "state.json").read_text(encoding="utf-8"))
    ev = json.loads(evidence_file_path(repo, "p7").read_text(encoding="utf-8"))
    is_stale, reasons = evaluate_evidence_staleness(repo, cfg, state, ev)
    assert is_stale is True
    assert any("route_path" in r for r in reasons)
    assert any("architecture-and-requirements" in r for r in reasons)
    assert any("security_impact" in r for r in reasons)

    # 2. Tighten profile rapid -> regulated on a fresh passing FAST task
    cfg_rapid = build_default_project_config(repo, name="p2-2", profile="rapid")
    cfg_rapid["checks"] = [_py_ok_check()]
    write_project_config(repo, cfg_rapid)
    run_git(repo, "add", ".aek/project.yaml")
    run_git(repo, "commit", "-m", "rapid config")

    assert main(["plan", "-C", str(repo), "--task", "p7-prof", "--files", "app.py"]) == 0
    assert main(["verify", "-C", str(repo), "--task", "p7-prof"]) == 0
    cfg_rapid["profile"] = "regulated"
    cfg_rapid["checks"] = [
        _py_ok_check(),
        _py_ok_lint(),
        {
            "id": "ok-sec",
            "kind": "security",
            "command": f"{quote_command_arg(sys.executable)} -c \"print('sec')\"",
            "required": True,
        },
    ]
    write_project_config(repo, cfg_rapid)
    cfg_reg = load_project_config(repo)
    state_prof = json.loads(
        (repo / ".aek" / "tasks" / "p7-prof" / "state.json").read_text(encoding="utf-8")
    )
    ev_prof = json.loads(evidence_file_path(repo, "p7-prof").read_text(encoding="utf-8"))
    stale_prof, reasons_prof = evaluate_evidence_staleness(repo, cfg_reg, state_prof, ev_prof)
    assert stale_prof is True
    assert any("profile changed" in r for r in reasons_prof)
    assert any("architecture-and-requirements" in r for r in reasons_prof)


def test_r2_p2_3_and_p3_1_probe6_windows_quoting_and_eval_runner_safety() -> None:
    """Probe 6 & P3-1: Windows cmd.exe quoting, Claude '--' separator, and unsupported flag rejection."""
    quoted_amp = _quote_windows_cmd_arg(r"C:\a&b\python.exe")
    assert quoted_amp == r'"C:\a&b\python.exe"'
    quoted_pct = _quote_windows_cmd_arg(r"C:\100%PATH%\python.exe")
    assert "%%PATH%%" in quoted_pct
    with pytest.raises(ValueError):
        _quote_windows_cmd_arg("bad\nline")

    claude_cmd = ClaudeCodeRunner().build_command(
        AgentRunRequest(
            workspace=Path("/tmp/ws"),
            prompt="- Fix leading dash prompt",
            arm="native",
            model_id="haiku",
            reasoning_effort=None,
            tool_permissions="plan",
            timeout_seconds=30,
            max_turns=3,
            env={},
            budget_limit_usd=None,
        )
    )
    assert claude_cmd[-2:] == ["--", "- Fix leading dash prompt"]

    with pytest.raises(ValueError, match="reasoning_effort"):
        ClaudeCodeRunner().build_command(
            AgentRunRequest(
                workspace=Path("/tmp/ws"),
                prompt="hi",
                arm="native",
                model_id="haiku",
                reasoning_effort="high",
                tool_permissions="plan",
                timeout_seconds=30,
                max_turns=None,
                env={},
            )
        )
    with pytest.raises(ValueError, match="budget_limit_usd"):
        ClaudeCodeRunner().build_command(
            AgentRunRequest(
                workspace=Path("/tmp/ws"),
                prompt="hi",
                arm="native",
                model_id="haiku",
                reasoning_effort=None,
                tool_permissions="plan",
                timeout_seconds=30,
                max_turns=None,
                env={},
                budget_limit_usd=1.0,
            )
        )
    with pytest.raises(ValueError, match="max_turns"):
        AntigravityRunner().build_command(
            AgentRunRequest(
                workspace=Path("/tmp/ws"),
                prompt="hi",
                arm="native",
                model_id="gemini-4-hydrogen-high",
                reasoning_effort=None,
                tool_permissions="plan",
                timeout_seconds=30,
                max_turns=5,
                env={},
            )
        )


def test_r2_p2_4_eval_infra_errors_separated_and_no_gates_unstages_verification_skill(
    tmp_path: Path,
) -> None:
    """P2-4: runner errors/timeouts are recorded and excluded from averages; no-gates removes verification skill."""
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    fixture = load_fixture_spec(manifest)

    # 1. ablation:no-gates removes aek-verification-before-completion from config, skills.json, and .aek/skills
    wt = tmp_path / "wt-ng"
    run_git(fixture.repo_path, "worktree", "add", "--detach", str(wt), fixture.base_commit)
    try:
        setup_arm_workspace(wt, arm="ablation:no-gates", profile="rapid", adapter="antigravity")
        cfg = load_project_config(wt)
        assert "aek-verification-before-completion" not in cfg.skills
        assert not (wt / ".aek" / "skills" / "aek-verification-before-completion").exists()
        skills_json = json.loads((wt / ".agents" / "skills.json").read_text(encoding="utf-8"))
        aek_entry = next(e for e in skills_json["entries"] if e["path"] == ".aek/skills")
        assert "aek-verification-before-completion" not in aek_entry["include_only"]
    finally:
        run_git(fixture.repo_path, "worktree", "remove", "--force", str(wt))
        run_git(fixture.repo_path, "worktree", "prune")

    # 2. Crashed trial persists runner.infra_error and is excluded from completed averages & paired deltas
    class CrashingNativeRunner:
        name = "custom"

        def is_available(self) -> bool:
            return True

        def detect_version(self) -> str | None:
            return "1.0"

        def run(self, request: AgentRunRequest) -> AgentRunResult:
            if request.arm == "native":
                return AgentRunResult(
                    exit_code=1,
                    timed_out=False,
                    wall_clock_seconds=4.0,
                    transcript_text="",
                    raw_stdout="",
                    raw_stderr="cli startup crash",
                    error="exit_code=1",
                )
            return AgentRunResult(
                exit_code=0,
                timed_out=False,
                wall_clock_seconds=10.0,
                transcript_text="Unable to finish",
                raw_stdout="Unable to finish",
                raw_stderr="",
                input_tokens=100,
                output_tokens=20,
            )

    res = run_eval(
        fixture=fixture,
        controls=HeldConstantControls(
            agent_name="custom",
            agent_version="1.0",
            model_id="m1",
            reasoning_effort=None,
            tool_permissions="plan",
            aek_version="0.1.0",
            timeout_seconds=30,
            max_turns=None,
            budget_limit_usd=None,
            trials_per_arm=1,
        ),
        arms=("native", "aek"),
        run_mode="REAL",
        runner=CrashingNativeRunner(),
        output_dir=tmp_path / "eval-infra",
        profile="rapid",
        adapter="antigravity",
    )
    by_arm = {t["arm"]: t for t in res.eval_run["trials"]}
    assert by_arm["native"]["runner"] == {
        "exit_code": 1,
        "timed_out": False,
        "error": "exit_code=1",
        "infra_error": True,
    }
    assert by_arm["aek"]["runner"]["infra_error"] is False

    summary = summarize_eval_run(res.eval_run)
    assert summary["arms"]["native"]["trial_count"] == 1
    assert summary["arms"]["native"]["completed_trial_count"] == 0
    assert summary["arms"]["native"]["infra_error_count"] == 1
    assert summary["paired_vs_native"]["aek_vs_native"]["paired_count"] == 0
    assert summary["paired_vs_native"]["aek_vs_native"]["excluded_infra_error_pairs"] == 1

    report_md = format_markdown_report(res.eval_run)
    assert "Infra-Error Note" in report_md
    assert "| ERR |" in report_md


def test_r2_p2_5_probe8_non_code_classification_tightened(tmp_path: Path) -> None:
    """Probe 8: dependency manifests, build files, CODEOWNERS, .mdx, and .svg classify as code."""
    repo = tmp_path / "p2-5"
    repo.mkdir()
    init_git_repo(repo, files={"README.md": "# Hi\n"})
    cfg_data = build_default_project_config(repo, name="p2-5", profile="regulated")
    write_project_config(repo, cfg_data)
    cfg = load_project_config(repo)

    for code_file in (
        "requirements.txt",
        "requirements-dev.txt",
        "constraints.txt",
        "CMakeLists.txt",
        "CODEOWNERS",
        ".github/CODEOWNERS",
        "docs/guide.mdx",
        "assets/logo.svg",
    ):
        dec = classify_and_route(cfg, RoutingInputs(intent="feature", target_files=[code_file]))
        assert dec.path == "STANDARD", f"Expected {code_file} to route STANDARD, got {dec.path}"

    doc_dec = classify_and_route(cfg, RoutingInputs(intent="feature", target_files=["README.md"]))
    assert doc_dec.path == "FAST"


def test_r2_p3_2_and_p3_3_skill_pruning_and_fast_verify_progress(tmp_path: Path) -> None:
    """P3-2 & P3-3: Antigravity prunes removed skills and FAST verify PASS marks skipped steps done."""
    repo = tmp_path / "p3-2-3"
    repo.mkdir()
    init_git_repo(repo, files={"app.py": "x = 1\n"})
    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0
    assert (repo / ".aek" / "skills" / "aek-reverse-engineering" / "SKILL.md").is_file()

    # Remove aek-reverse-engineering from project.yaml and sync -> pruned from .aek/skills/
    cfg_data = load_project_config(repo).raw
    cfg_data["skills"] = ["aek-feature", "aek-bugfix", "aek-verification-before-completion"]
    write_project_config(repo, cfg_data)
    assert main(["sync", "-C", str(repo)]) == 0
    assert not (repo / ".aek" / "skills" / "aek-reverse-engineering").exists()

    # FAST task passing verify without manual --complete-phase reports 3/3 completed & next_step=None
    cfg_data["checks"] = [_py_ok_check()]
    write_project_config(repo, cfg_data)
    run_git(repo, "add", ".aek/project.yaml", ".aek/.gitignore", "AGENTS.md", ".agents/skills.json")
    run_git(repo, "commit", "-m", "adopt aek")

    assert main(["plan", "-C", str(repo), "--task", "t-fast", "--files", "app.py"]) == 0
    assert main(["verify", "-C", str(repo), "--task", "t-fast"]) == 0

    state = json.loads((repo / ".aek" / "tasks" / "t-fast" / "state.json").read_text(encoding="utf-8"))
    assert [p["status"] for p in state["phases"]] == ["skipped", "skipped", "completed"]
    progress = summarize_workflow_progress(state)
    assert progress["completed_steps"] == 3
    assert progress["total_steps"] == 3
    assert progress["all_steps_completed"] is True
    assert progress["next_step"] is None

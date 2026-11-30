"""Regression tests for Gate R1 P2/P3 cleanup items and R1-RECHECK item 7 test hygiene."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aek.cli import main
from aek.core.config import (
    ConfigError,
    detect_project_checks,
    ensure_aek_gitignore,
)
from aek.core.io import quote_command_arg
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.gates import run_verify
from aek.packs.engineering.router import RoutingInputs, classify_and_route
from aek.packs.engineering.state import create_or_update_task_state
from aek.quality.gates import evidence_file_path
from aek.quality.runner import run_deterministic_check
from conftest import init_git_repo, run_git


def test_p2_replan_never_silently_downgrades_risk_or_path(tmp_path: Path) -> None:
    """Repro B2: re-running aek plan without risk flags preserves prior risk, sensitive paths, and tier."""
    init_git_repo(tmp_path, files={"src/a.py": "x = 1\n", "src/auth/sec.py": "k = 1\n"})
    cfg_data = build_default_project_config(tmp_path, name="b2", profile="rapid")
    cfg_data["sensitive_paths"] = ["src/auth/**"]
    write_project_config(tmp_path, cfg_data)

    # First plan with --security-impact and sensitive path -> DEEP
    assert (
        main(
            [
                "plan",
                "-C",
                str(tmp_path),
                "--task",
                "b2",
                "--files",
                "src/auth/sec.py",
                "--security-impact",
            ]
        )
        == 0
    )

    # Re-plan without --security-impact and with only non-sensitive src/a.py -> must NOT downgrade
    assert main(["plan", "-C", str(tmp_path), "--task", "b2", "--files", "src/a.py"]) == 0
    state = json.loads((tmp_path / ".aek" / "tasks" / "b2" / "state.json").read_text(encoding="utf-8"))
    assert state["route"]["path"] == "DEEP"
    assert state["classification"]["risk"] == "high"
    assert state["classification"]["signals"]["security_impact"] is True
    assert state["classification"]["signals"]["sensitive_paths_matched"] == ["src/auth/sec.py"]
    assert state["classification"]["signals"]["target_files"] == ["src/a.py", "src/auth/sec.py"]

    # Explicit --path FAST downgrade on an existing DEEP task is rejected
    assert (
        main(["plan", "-C", str(tmp_path), "--task", "b2", "--files", "src/a.py", "--path", "FAST"])
        == 1
    )


def test_p2_pytest_detection_uses_portable_commands_and_127_is_not_run(
    tmp_path: Path,
) -> None:
    repo_venv = tmp_path / "with-venv"
    repo_venv.mkdir()
    (repo_venv / "pyproject.toml").write_text("[project]\nname='v'\n", encoding="utf-8")
    (repo_venv / "tests").mkdir()
    if os.name == "nt":
        venv_py = repo_venv / ".venv" / "Scripts" / "python.exe"
        expected_venv_cmd = r".venv\Scripts\python.exe -m pytest -q"
        expected_default_cmd = "python -m pytest -q"
    else:
        venv_py = repo_venv / ".venv" / "bin" / "python"
        expected_venv_cmd = ".venv/bin/python -m pytest -q"
        expected_default_cmd = "python3 -m pytest -q"
    venv_py.parent.mkdir(parents=True)
    venv_py.write_text("#!/bin/sh\n", encoding="utf-8")

    checks_venv = detect_project_checks(repo_venv)
    assert len(checks_venv) == 1
    assert checks_venv[0]["command"] == expected_venv_cmd

    repo_sys = tmp_path / "no-venv"
    repo_sys.mkdir()
    (repo_sys / "pyproject.toml").write_text("[project]\nname='s'\n", encoding="utf-8")
    (repo_sys / "tests").mkdir()
    checks_sys = detect_project_checks(repo_sys)
    assert checks_sys[0]["command"] == expected_default_cmd
    assert sys.executable not in checks_sys[0]["command"]

    # Exit 127 ("command not found") maps to NOT_RUN and fails closed (exit 2)
    init_git_repo(repo_sys, files={"app.py": "x = 1\n"})
    cfg_data = build_default_project_config(repo_sys, name="missing-tool", profile="rapid")
    cfg_data["checks"] = [
        {"id": "missing", "kind": "test", "command": "aek_definitely_nonexistent_cmd_xyz_123"}
    ]
    write_project_config(repo_sys, cfg_data)
    cfg = load_project_config(repo_sys)
    inputs = RoutingInputs(intent="bugfix", target_files=["app.py"])
    state = create_or_update_task_state(repo_sys, cfg, "t-127", "Missing", inputs, classify_and_route(cfg, inputs))

    ev = run_verify(repo_sys, cfg, state)
    assert ev["deterministic"][0]["status"] == "NOT_RUN"
    assert "command not found" in (ev["deterministic"][0]["reason"] or "")
    assert ev["overall_status"] == "NOT_RUN"
    assert main(["verify", "-C", str(repo_sys), "--task", "t-127"]) == 2


def test_p2_watch_paths_uses_git_ls_files_ignoring_gitignored_dirs(tmp_path: Path) -> None:
    init_git_repo(
        tmp_path,
        files={
            ".gitignore": "build/\n*.log\n",
            "src.py": "x = 1\n",
        },
    )
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "gen.py").write_text("v = 1\n", encoding="utf-8")

    cfg_data = build_default_project_config(tmp_path, name="ls-files", profile="rapid")
    cfg_data["checks"] = [
        {
            "id": "py-check",
            "kind": "test",
            "command": f"{quote_command_arg(sys.executable)} -c \"print('ok')\"",
            "watch_paths": ["**/*.py"],
            "required": True,
        }
    ]
    write_project_config(tmp_path, cfg_data)
    cfg = load_project_config(tmp_path)
    inputs = RoutingInputs(intent="feature", target_files=["src.py"])
    state = create_or_update_task_state(tmp_path, cfg, "t-git", "Watch", inputs, classify_and_route(cfg, inputs))

    ev1 = run_verify(tmp_path, cfg, state)
    assert ev1["overall_status"] == "PASS"
    assert "build/gen.py" not in ev1["deterministic"][0]["inputs_fingerprint"]
    assert "src.py" in ev1["deterministic"][0]["inputs_fingerprint"]

    # Editing gitignored build/gen.py must NOT invalidate the cache
    (tmp_path / "build" / "gen.py").write_text("v = 2\n", encoding="utf-8")
    ev2 = run_verify(tmp_path, cfg, state)
    assert ev2["deterministic"][0]["cached"] is True

    # Non-git directory fallback still watches files cleanly
    non_git = tmp_path / "plain"
    non_git.mkdir()
    (non_git / "mod.py").write_text("y = 1\n", encoding="utf-8")
    cfg_plain_data = build_default_project_config(non_git, name="plain", profile="rapid")
    cfg_plain_data["checks"] = cfg_data["checks"]
    write_project_config(non_git, cfg_plain_data)
    cfg_plain = load_project_config(non_git)
    st_plain = create_or_update_task_state(
        non_git, cfg_plain, "t-plain", "Plain", RoutingInputs(intent="feature", target_files=["mod.py"]), classify_and_route(cfg_plain, RoutingInputs(intent="feature", target_files=["mod.py"]))
    )
    ev_plain = run_verify(non_git, cfg_plain, st_plain)
    assert "mod.py" in ev_plain["deterministic"][0]["inputs_fingerprint"]


def test_p3_eval_without_validate_exits_2() -> None:
    assert main(["eval"]) == 2


def test_p3_check_cwd_escape_rejected(tmp_path: Path) -> None:
    init_git_repo(tmp_path, files={"app.py": "x = 1\n"})
    sentinel = tmp_path.parent / "aek_cwd_escape_should_not_exist.txt"
    if sentinel.exists():
        sentinel.unlink()

    res = run_deterministic_check(
        tmp_path,
        {
            "id": "escape",
            "kind": "test",
            "cwd": "../..",
            "command": f"{quote_command_arg(sys.executable)} -c \"open('aek_cwd_escape_should_not_exist.txt','w').write('x')\"",
        },
    )
    assert res.status == "FAIL"
    assert "escapes repository root" in (res.reason or "")
    assert not sentinel.exists()

    cfg_data = build_default_project_config(tmp_path, name="cwd-bad", profile="rapid")
    cfg_data["checks"] = [
        {"id": "escape", "kind": "test", "cwd": "../..", "command": "echo hi"}
    ]
    write_project_config(tmp_path, cfg_data)
    with pytest.raises(ConfigError, match="escapes repository root"):
        load_project_config(tmp_path)
    assert main(["doctor", "-C", str(tmp_path)]) == 1


def test_p3_ensure_aek_gitignore_appends_without_clobbering_user_edits(tmp_path: Path) -> None:
    aek_dir = tmp_path / ".aek"
    aek_dir.mkdir()
    gitignore = aek_dir / ".gitignore"
    user_text = "# Keep my custom ignores\nlocal-notes.md\n\n*.tmp\n"
    gitignore.write_text(user_text, encoding="utf-8")

    assert ensure_aek_gitignore(tmp_path, commit_evidence=False) is True
    updated = gitignore.read_text(encoding="utf-8")
    assert updated.startswith(user_text)
    assert "tasks/\n" in updated
    assert "skills/\n" in updated

    # Calling again is a no-op
    assert ensure_aek_gitignore(tmp_path, commit_evidence=False) is False
    assert gitignore.read_text(encoding="utf-8") == updated


def test_r1_recheck_item7_git_commit_isolated_from_host_hooks(tmp_path: Path) -> None:
    """Fixture commits via tests.conftest never leak .build/ artifacts even if host sets global hooks."""
    repo = tmp_path / "hook-clean"
    repo.mkdir()
    init_git_repo(repo, files={"README.md": "# Hi\n"})
    status = run_git(repo, "status", "--porcelain").stdout.strip()
    assert status == ""
    assert not (repo / ".build").exists()

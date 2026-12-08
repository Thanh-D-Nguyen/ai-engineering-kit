"""Regression coverage for agent and grader execution boundaries."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from fixtures.py_textstats.build import materialize_py_textstats_fixture

from aek.cli import build_parser, main
from aek.eval.execution import DockerIsolation, runtime_env
from aek.eval.grading import collect_aek_evidence


def test_real_eval_requires_boundary_and_explicit_bypass(tmp_path: Path, capsys) -> None:
    assert build_parser().parse_args(["eval"]).permissions == "plan"
    manifest = materialize_py_textstats_fixture(tmp_path / "fixture")
    argv = ["eval", "--fixture", str(manifest), "--agent", "custom", "--agent-cmd", "exit 0"]
    assert main(argv) == 1
    assert "requires --sandbox-image" in capsys.readouterr().err
    assert main([*argv, "--allow-unisolated", "--permissions", "dangerously-skip-permissions"]) == 1
    assert "requires --allow-unsafe-permissions" in capsys.readouterr().err


def test_host_credentials_and_loader_variables_are_not_inherited() -> None:
    assert runtime_env({
        "PATH": "/bin", "HOME": "/home/operator", "PYTHONPATH": "/private",
        "AWS_SECRET_ACCESS_KEY": "sentinel", "SSH_AUTH_SOCK": "/private/agent.sock",
        "GIT_CONFIG_COUNT": "1",
    }) == {"PATH": "/bin"}


def test_linked_evidence_cannot_read_host_file(tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text('{"sentinel":true}', encoding="utf-8", newline="\n")
    workspace = tmp_path / "workspace"
    evidence = workspace / ".aek" / "tasks" / "check" / "evidence.json"
    evidence.parent.mkdir(parents=True)
    try:
        evidence.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    assert collect_aek_evidence(workspace) == (None, None)


def test_docker_confines_fixture_and_cleans_up_on_timeout(tmp_path: Path, monkeypatch) -> None:
    image = os.environ.get("AEK_TEST_DOCKER_IMAGE")
    if not image:
        pytest.skip("set AEK_TEST_DOCKER_IMAGE to a pinned local Linux image with /bin/sh")
    sandbox = DockerIsolation(image)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / ".git").mkdir()
    outside = tmp_path / "sentinel"
    outside.write_text("outside", encoding="utf-8", newline="\n")
    (workspace / "outside").symlink_to(outside)
    monkeypatch.setenv("AEK_TEST_OUTSIDE_SECRET", "not-for-the-trial")
    attempt = sandbox.run(
        'test -z "$AEK_TEST_OUTSIDE_SECRET" && ! cat outside && ! touch .git/tampered '
        '&& ! touch /outside && printf confined > result',
        workspace=workspace, timeout=15,
    )
    assert attempt.returncode == 0, attempt.stderr
    assert (workspace / "result").read_text(encoding="utf-8") == "confined"
    assert outside.read_text(encoding="utf-8") == "outside"
    before = sandbox._control("ps", "-aq", "--filter", "name=aek-eval-").stdout.splitlines()
    with pytest.raises(subprocess.TimeoutExpired):
        sandbox.run("sleep 60 & wait", workspace=workspace, timeout=2)
    after = sandbox._control("ps", "-aq", "--filter", "name=aek-eval-").stdout.splitlines()
    assert after == before


def test_sandbox_fixture_refuses_project_code_before_host_setup(tmp_path: Path) -> None:
    from conftest import init_git_repo, run_git

    from aek.eval.harness import _validate_sandbox_fixture

    init_git_repo(tmp_path, files={".aek/project.yaml": "test fixture with pre-existing AEK configuration\n"})
    head = run_git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    with pytest.raises(ValueError, match="cannot supply executable AEK project configuration"):
        _validate_sandbox_fixture(tmp_path, head)

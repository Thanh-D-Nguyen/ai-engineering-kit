"""Regression tests for post-MVP hardening round (Item 1 & Item 2)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from conftest import init_git_repo, run_git

from aek.cli import main
from aek.core.glob import is_non_code_path
from aek.core.io import quote_command_arg
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.gates import evidence_file_path
from aek.packs.engineering.git_scope import get_git_changed_files, get_git_head
from aek.packs.engineering.router import RoutingInputs, classify_and_route


def _py_ok_check(*, cid: str = "ok-test", applies_to: list[str] | None = None) -> dict[str, object]:
    spec: dict[str, object] = {
        "id": cid,
        "kind": "test",
        "command": f"{quote_command_arg(sys.executable)} -c \"print('ok')\"",
        "required": True,
    }
    if applies_to is not None:
        spec["applies_to"] = applies_to
    return spec


def _py_ok_lint() -> dict[str, object]:
    return {
        "id": "ok-lint",
        "kind": "lint",
        "command": f"{quote_command_arg(sys.executable)} -c \"print('lint')\"",
        "required": True,
    }


def test_item1_mid_task_commit_of_sensitive_path_blocks_verify_and_records_escalation(
    tmp_path: Path,
) -> None:
    """Item 1: editing and committing a sensitive_path file mid-task must still trigger sensitive_path gate."""
    repo = tmp_path / "item1-sens"
    repo.mkdir()
    init_git_repo(
        repo,
        files={
            "src/app.py": "x = 1\n",
            "src/auth/sec.py": "SECRET = 'v1'\n",
        },
    )
    cfg_data = build_default_project_config(repo, name="item1-sens", profile="standard")
    cfg_data["sensitive_paths"] = ["src/auth/**"]
    cfg_data["checks"] = [_py_ok_check(), _py_ok_lint()]
    write_project_config(repo, cfg_data)
    run_git(repo, "add", ".aek/project.yaml")
    run_git(repo, "commit", "-m", "add config")

    assert main(["plan", "-C", str(repo), "--task", "h1", "--files", "src/app.py"]) == 0
    state_before = json.loads(
        (repo / ".aek" / "tasks" / "h1" / "state.json").read_text(encoding="utf-8")
    )
    base_sha = state_before["base_commit"]
    assert state_before["route"]["path"] == "FAST"

    # Edit and COMMIT sensitive file mid-task so working tree is clean
    (repo / "src" / "auth" / "sec.py").write_text("SECRET = 'v2'\n", encoding="utf-8")
    run_git(repo, "add", "src/auth/sec.py")
    run_git(repo, "commit", "-m", "mid-task auth edit")

    # Verify must NOT return a clean PASS; sensitive_path gate must be NOT_RUN & escalation recorded
    rc = main(
        [
            "verify",
            "-C",
            str(repo),
            "--task",
            "h1",
            "--record-semantic",
            "architecture-and-requirements=PASS",
            "--notes",
            "reviewed",
        ]
    )
    assert rc == 2

    ev = json.loads(evidence_file_path(repo, "h1").read_text(encoding="utf-8"))
    assert ev["overall_status"] == "PARTIAL"
    assert ev["route_path"] == "DEEP"
    hum = {h["id"]: h for h in ev["human_decisions"]}
    assert "sensitive_path" in hum
    assert hum["sensitive_path"]["required"] is True
    assert hum["sensitive_path"]["status"] == "NOT_RUN"
    assert "src/auth/sec.py" in ev["deterministic"][0]["inputs_fingerprint"]

    state_after = json.loads(
        (repo / ".aek" / "tasks" / "h1" / "state.json").read_text(encoding="utf-8")
    )
    assert state_after["classification"]["risk"] == "high"
    assert state_after["classification"]["signals"]["sensitive_paths_matched"] == ["src/auth/sec.py"]
    assert state_after["route"]["path"] == "DEEP"
    assert any(e["trigger"] == "sensitive_path_touched" for e in state_after["escalations"])

    # Edge cases: .aek internal paths excluded; no base_commit / base_commit==HEAD / UNCOMMITTED / non-git unchanged
    cfg_data["checks"].append(_py_ok_lint())
    write_project_config(repo, cfg_data)
    run_git(repo, "add", "-f", ".aek/project.yaml")
    run_git(repo, "commit", "-m", "commit internal aek config")
    discovered = get_git_changed_files(repo, base_commit=base_sha)
    assert discovered == ["src/auth/sec.py"]
    assert all(not p.startswith(".aek") for p in discovered)

    assert get_git_changed_files(repo, base_commit=None) == []
    assert get_git_changed_files(repo, base_commit=get_git_head(repo)) == []
    assert get_git_changed_files(repo, base_commit="UNCOMMITTED") == []

    non_git = tmp_path / "non-git"
    non_git.mkdir()
    (non_git / "file.py").write_text("x = 1\n", encoding="utf-8")
    assert get_git_changed_files(non_git, base_commit="0123456789abcdef") == []


def test_item1_mid_task_commit_of_ordinary_code_file_is_discovered_by_scope_and_checks(
    tmp_path: Path,
) -> None:
    """Item 1: mid-task commit of an ordinary code file triggers escalation and scoped checks."""
    repo = tmp_path / "item1-code"
    repo.mkdir()
    init_git_repo(
        repo,
        files={
            "README.md": "# Docs\n",
            "src/extra/mod.py": "VAL = 1\n",
        },
    )
    cfg_data = build_default_project_config(repo, name="item1-code", profile="standard")
    cfg_data["policy_overrides"] = {"min_path_for_code": "STANDARD"}
    cfg_data["checks"] = [
        _py_ok_check(cid="extra-test", applies_to=["src/extra/**"]),
        _py_ok_lint(),
    ]
    write_project_config(repo, cfg_data)
    run_git(repo, "add", ".aek/project.yaml")
    run_git(repo, "commit", "-m", "add config")

    assert main(["plan", "-C", str(repo), "--task", "h2", "--files", "README.md"]) == 0
    state_before = json.loads(
        (repo / ".aek" / "tasks" / "h2" / "state.json").read_text(encoding="utf-8")
    )
    assert state_before["route"]["path"] == "FAST"

    # Edit and COMMIT ordinary code file mid-task so working tree is clean
    (repo / "src" / "extra" / "mod.py").write_text("VAL = 2\n", encoding="utf-8")
    run_git(repo, "add", "src/extra/mod.py")
    run_git(repo, "commit", "-m", "mid-task code edit")

    # Verify discovers committed change: escalates FAST->STANDARD, runs extra-test, blocks on semantic gate
    assert main(["verify", "-C", str(repo), "--task", "h2"]) == 2

    state_after = json.loads(
        (repo / ".aek" / "tasks" / "h2" / "state.json").read_text(encoding="utf-8")
    )
    assert state_after["route"]["path"] == "STANDARD"
    assert any(
        e["from_path"] == "FAST" and e["to_path"] == "STANDARD" and e["trigger"] == "scope_expansion"
        for e in state_after["escalations"]
    )

    ev = json.loads(evidence_file_path(repo, "h2").read_text(encoding="utf-8"))
    by_id = {d["id"]: d for d in ev["deterministic"]}
    assert by_id["extra-test"]["status"] == "PASS"
    assert "src/extra/mod.py" in by_id["extra-test"]["inputs_fingerprint"]

    # Completing semantic review reaches PASS with a fresh extra-test and scope fingerprint covering mod.py
    rc_pass = main(
        [
            "verify",
            "-C",
            str(repo),
            "--task",
            "h2",
            "--record-semantic",
            "architecture-and-requirements=PASS",
            "--notes",
            "ok",
        ]
    )
    assert rc_pass == 0
    ev2 = json.loads(evidence_file_path(repo, "h2").read_text(encoding="utf-8"))
    assert ev2["overall_status"] == "PASS"
    by_id2 = {d["id"]: d for d in ev2["deterministic"]}
    assert by_id2["extra-test"]["cached"] is False
    assert "src/extra/mod.py" in ev2["semantic"][0]["inputs_fingerprint"]


def test_item2_nested_requirements_files_classify_as_code_and_plain_docs_txt_stays_non_code(
    tmp_path: Path,
) -> None:
    """Item 2: nested requirements/* and requirements*.txt classify as code; docs/*.txt stay non-code."""
    repo = tmp_path / "item2-reqs"
    repo.mkdir()
    init_git_repo(repo, files={"README.md": "# Hi\n"})
    cfg_data = build_default_project_config(repo, name="item2-reqs", profile="regulated")
    write_project_config(repo, cfg_data)
    cfg = load_project_config(repo)

    for code_file in (
        "requirements/base.txt",
        "requirements/dev.txt",
        "requirements/prod.txt",
        "services/api/requirements/base.txt",
        "services/api/requirements-dev.txt",
        "pkg/sub/requirements.txt",
        "Requirements/Prod.txt",
    ):
        assert is_non_code_path(code_file) is False, f"Expected {code_file} to classify as code"
        dec = classify_and_route(cfg, RoutingInputs(intent="feature", target_files=[code_file]))
        assert dec.path == "STANDARD", f"Expected {code_file} to route STANDARD, got {dec.path}"

    for doc_file in ("docs/notes.txt", "README.md"):
        assert is_non_code_path(doc_file) is True, f"Expected {doc_file} to classify as non-code"
        dec = classify_and_route(cfg, RoutingInputs(intent="feature", target_files=[doc_file]))
        assert dec.path == "FAST", f"Expected {doc_file} to route FAST, got {dec.path}"


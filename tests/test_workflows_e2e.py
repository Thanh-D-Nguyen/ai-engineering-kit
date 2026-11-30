"""End-to-end workflow tests for feature, bugfix, and reverse-engineering + progressive disclosure."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from aek.adapters.base import bundled_skill_text
from aek.cli import main
from aek.core.io import quote_command_arg
from conftest import init_git_repo, run_git


def _setup_python_fixture(repo: Path, *, calc_impl: str, test_body: str, profile: str = "standard") -> None:
    init_git_repo(
        repo,
        files={
            "pyproject.toml": (
                "[project]\nname = 'wf-fixture'\nversion = '0.1.0'\n\n"
                "[tool.pytest.ini_options]\npythonpath = ['.']\n"
            ),
            "calc.py": calc_impl,
            "tests/test_calc.py": test_body,
        },
    )
    assert main(["init", "-C", str(repo), "--profile", profile]) == 0
    # Ensure check uses quoted sys.executable -m pytest (already auto-detected, verify explicitly)
    run_git(repo, "add", ".aek/.gitignore", ".aek/project.yaml", "AGENTS.md", ".agents/skills.json")
    run_git(repo, "commit", "-m", "adopt aek")


def test_feature_workflow_e2e(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "feat-repo"
    repo.mkdir()
    _setup_python_fixture(
        repo,
        calc_impl="def add(a: int, b: int) -> int:\n    return a + b\n",
        test_body="from calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        profile="rapid",
    )

    capsys.readouterr()
    assert (
        main(
            [
                "plan",
                "-C",
                str(repo),
                "--task",
                "feat-mul",
                "--intent",
                "feature",
                "--files",
                "calc.py",
                "tests/test_calc.py",
                "--json",
            ]
        )
        == 0
    )
    plan_out = json.loads(capsys.readouterr().out)
    assert plan_out["route"]["path"] == "FAST"
    assert plan_out["route"]["selected_skills"] == [
        "aek-feature",
        "aek-verification-before-completion",
    ]
    assert [p["id"] for p in plan_out["phases"]] == ["inspect", "modify", "verify"]
    assert plan_out["phases"][0]["read_only"] is True
    assert "target_files_inspected" in plan_out["phases"][0]["required_evidence"]

    # Record step evidence on inspect and modify
    assert (
        main(
            [
                "status",
                "-C",
                str(repo),
                "--task",
                "feat-mul",
                "--complete-phase",
                "inspect",
                "--evidence",
                "calc.py:1",
            ]
        )
        == 0
    )

    (repo / "calc.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n\n\ndef mul(a: int, b: int) -> int:\n    return a * b\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import add, mul\n\ndef test_add():\n    assert add(1, 2) == 3\n\ndef test_mul():\n    assert mul(3, 4) == 12\n",
        encoding="utf-8",
    )
    assert (
        main(
            [
                "status",
                "-C",
                str(repo),
                "--task",
                "feat-mul",
                "--complete-phase",
                "modify",
                "--evidence",
                "tests/test_calc.py:5",
            ]
        )
        == 0
    )

    capsys.readouterr()
    assert main(["verify", "-C", str(repo), "--task", "feat-mul", "--json"]) == 0
    ev_out = json.loads(capsys.readouterr().out)
    assert ev_out["overall_status"] == "PASS"
    assert "pytest -q" in ev_out["deterministic"][0]["command"]
    assert str(sys.executable) not in ev_out["deterministic"][0]["command"]

    capsys.readouterr()
    assert main(["status", "-C", str(repo), "--task", "feat-mul", "--json"]) == 0
    st_out = json.loads(capsys.readouterr().out)
    assert st_out["workflow_progress"]["workflow"] == "feature"
    assert st_out["workflow_progress"]["completed_steps"] == 3
    assert st_out["workflow_progress"]["total_steps"] == 3
    assert st_out["workflow_progress"]["all_steps_completed"] is True
    assert st_out["workflow_progress"]["steps"][0]["evidence"] == ["calc.py:1"]


def test_bugfix_workflow_e2e(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "bug-repo"
    repo.mkdir()
    _setup_python_fixture(
        repo,
        calc_impl="def sub(a: int, b: int) -> int:\n    return a + b  # bug\n",
        test_body="from calc import sub\n\ndef test_sub():\n    assert sub(5, 2) == 3\n",
        profile="standard",
    )

    capsys.readouterr()
    assert (
        main(
            [
                "plan",
                "-C",
                str(repo),
                "--task",
                "bug-sub",
                "--intent",
                "bugfix",
                "--files",
                "calc.py",
                "--json",
            ]
        )
        == 0
    )
    plan_out = json.loads(capsys.readouterr().out)
    assert plan_out["route"]["path"] == "FAST"
    assert plan_out["route"]["selected_skills"] == [
        "aek-bugfix",
        "aek-systematic-debugging",
        "aek-verification-before-completion",
    ]
    assert "failing_reproduction_captured" in plan_out["phases"][0]["required_evidence"]

    # Initial verify fails deterministically (reproduction)
    assert main(["verify", "-C", str(repo), "--task", "bug-sub"]) == 1

    # Record systematic debugging evidence on inspect
    assert (
        main(
            [
                "status",
                "-C",
                str(repo),
                "--task",
                "bug-sub",
                "--complete-phase",
                "inspect",
                "--evidence",
                "reproduced:tests/test_calc.py:4",
                "--evidence",
                "root_cause:calc.py:2",
            ]
        )
        == 0
    )

    # Apply minimal root-cause fix and mark modify complete
    (repo / "calc.py").write_text(
        "def sub(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8"
    )
    assert (
        main(
            [
                "status",
                "-C",
                str(repo),
                "--task",
                "bug-sub",
                "--complete-phase",
                "modify",
                "--evidence",
                "fixed:calc.py:2",
            ]
        )
        == 0
    )

    capsys.readouterr()
    assert main(["verify", "-C", str(repo), "--task", "bug-sub", "--json"]) == 0
    ev_out = json.loads(capsys.readouterr().out)
    assert ev_out["overall_status"] == "PASS"

    capsys.readouterr()
    assert main(["status", "-C", str(repo), "--task", "bug-sub", "--json"]) == 0
    st_out = json.loads(capsys.readouterr().out)
    assert st_out["workflow_progress"]["all_steps_completed"] is True
    assert st_out["evidence_status"] == "PASS"


def test_reverse_engineering_workflow_e2e(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "re-repo"
    repo.mkdir()
    _setup_python_fixture(
        repo,
        calc_impl="def mul(a: int, b: int) -> int:\n    return a * b\n",
        test_body="from calc import mul\n\ndef test_mul():\n    assert mul(2, 4) == 8\n",
        profile="standard",
    )

    capsys.readouterr()
    assert (
        main(
            [
                "plan",
                "-C",
                str(repo),
                "--task",
                "re-calc",
                "--intent",
                "reverse-engineering",
                "--files",
                "calc.py",
                "docs/calc-map.md",
                "--json",
            ]
        )
        == 0
    )
    plan_out = json.loads(capsys.readouterr().out)
    # Reverse engineering is always >= STANDARD (never FAST)
    assert plan_out["route"]["path"] == "STANDARD"
    assert plan_out["route"]["selected_skills"] == [
        "aek-reverse-engineering",
        "aek-verification-before-completion",
    ]
    assert [p["id"] for p in plan_out["phases"]] == [
        "understand",
        "analyze",
        "plan",
        "implement",
        "verify",
    ]
    assert all(p["read_only"] is True for p in plan_out["phases"][:3])

    # Complete read-only phases with verified path:line citations
    for phase_id, ev in (
        ("understand", "entrypoint:calc.py:1"),
        ("analyze", "pure_fn:calc.py:1-2"),
        ("plan", "map_structure:docs/calc-map.md"),
    ):
        assert (
            main(
                [
                    "status",
                    "-C",
                    str(repo),
                    "--task",
                    "re-calc",
                    "--complete-phase",
                    phase_id,
                    "--evidence",
                    ev,
                ]
            )
            == 0
        )

    # Produce documentation artifact
    (repo / "docs").mkdir()
    (repo / "docs" / "calc-map.md").write_text(
        "# Calc Map\n\n- `mul(a, b)` in `calc.py:1-2` returns `a * b`.\n",
        encoding="utf-8",
    )
    assert (
        main(
            [
                "status",
                "-C",
                str(repo),
                "--task",
                "re-calc",
                "--complete-phase",
                "implement",
                "--evidence",
                "docs/calc-map.md:3",
            ]
        )
        == 0
    )

    # STANDARD requires semantic review before PASS (exit 2 -> PARTIAL)
    assert main(["verify", "-C", str(repo), "--task", "re-calc"]) == 2

    # Record semantic review citing path:line
    capsys.readouterr()
    assert (
        main(
            [
                "verify",
                "-C",
                str(repo),
                "--task",
                "re-calc",
                "--record-semantic",
                "architecture-and-requirements=PASS",
                "--evidence-ref",
                "calc.py:1-2",
                "--notes",
                "Verified docs/calc-map.md matches calc.py:1-2.",
                "--json",
            ]
        )
        == 0
    )
    ev_out = json.loads(capsys.readouterr().out)
    assert ev_out["overall_status"] == "PASS"
    assert "path:line" in ev_out["semantic"][0]["criterion"]

    capsys.readouterr()
    assert main(["status", "-C", str(repo), "--task", "re-calc", "--json"]) == 0
    st_out = json.loads(capsys.readouterr().out)
    assert st_out["workflow_progress"]["completed_steps"] == 5
    assert st_out["workflow_progress"]["all_steps_completed"] is True


def test_progressive_disclosure_and_superpowers_mit_attribution(tmp_path: Path) -> None:
    repo = tmp_path / "pd-repo"
    repo.mkdir()
    init_git_repo(repo, files={"app.py": "x = 1\n"})
    assert main(["init", "-C", str(repo), "--adapter", "antigravity", "--adapter", "claude-code"]) == 0

    # Always-on rule files stay <= 1500 bytes and never inline skill bodies
    for rule_rel in ("AGENTS.md", "CLAUDE.md"):
        text = (repo / rule_rel).read_text(encoding="utf-8")
        assert len(text.encode("utf-8")) <= 1500
        assert "Four-Stage Root-Cause Protocol" not in text
        assert "Verification-Before-Completion Gate Protocol" not in text

    # Adapted skills contain explicit MIT attribution to obra/superpowers
    for skill_name in ("aek-systematic-debugging", "aek-verification-before-completion"):
        body = bundled_skill_text(skill_name)
        assert body is not None
        assert "license: MIT" in body
        assert "obra/superpowers" in body
        assert "v7.0.2" in body
        assert "THIRD-PARTY-NOTICES.md" in body

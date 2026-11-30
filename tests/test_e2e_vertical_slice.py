"""End-to-end vertical slice test on a temporary Python repository fixture."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from aek.cli import main


def _git(repo: Path, *args: str) -> None:
    cmd = ["git", "-c", "core.hooksPath=", *args]
    if args and args[0] == "commit" and "--no-verify" not in args:
        cmd.append("--no-verify")
    subprocess.run(cmd, cwd=repo, check=True, capture_output=True, text=True)


def test_end_to_end_vertical_slice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(fake_home))

    repo = tmp_path / "sample-py-app"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "dev@example.com")
    _git(repo, "config", "user.name", "Dev")

    # Pre-existing user files that AEK must preserve
    (repo / "AGENTS.md").write_text("# Sample App Rules\n\nKeep functions pure.\n", encoding="utf-8")
    (repo / ".agents").mkdir()
    (repo / ".agents" / "skills.json").write_text(
        json.dumps({"entries": [{"path": "local/custom-skills"}]}, indent=2) + "\n",
        encoding="utf-8",
    )
    (repo / "pyproject.toml").write_text(
        "[project]\nname = 'sample-py-app'\nversion = '0.1.0'\n\n[tool.pytest.ini_options]\npythonpath = ['.']\n",
        encoding="utf-8",
    )
    (repo / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    _git(repo, "add", "AGENTS.md", ".agents/skills.json", "pyproject.toml", "calc.py", "tests/test_calc.py")
    _git(repo, "commit", "-m", "initial fixture")

    # 1. Init twice (idempotent + zero-copy)
    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0
    proj_bytes_1 = (repo / ".aek" / "project.yaml").read_bytes()
    agents_bytes_1 = (repo / "AGENTS.md").read_bytes()
    skills_bytes_1 = (repo / ".agents" / "skills.json").read_bytes()

    assert main(["init", "-C", str(repo)]) == 0
    assert (repo / ".aek" / "project.yaml").read_bytes() == proj_bytes_1
    assert (repo / "AGENTS.md").read_bytes() == agents_bytes_1
    assert (repo / ".agents" / "skills.json").read_bytes() == skills_bytes_1
    assert not (repo / ".agents" / "skills").exists()

    # Commit AEK setup files cleanly so git diff tracks task edits only
    _git(repo, "add", ".aek/.gitignore", ".aek/project.yaml", "AGENTS.md", ".agents/skills.json")
    _git(repo, "commit", "-m", "adopt aek")

    # 2. Doctor healthy
    capsys.readouterr()
    assert main(["doctor", "-C", str(repo), "--json"]) == 0
    doctor_out = json.loads(capsys.readouterr().out)
    assert doctor_out["healthy"] is True
    assert doctor_out["adapters"][0]["adapter"] == "antigravity"
    assert doctor_out["adapters"][0]["verification_status"] == "VERIFIED"
    assert "skills/" in (repo / ".aek" / ".gitignore").read_text(encoding="utf-8")
    assert (repo / ".aek" / "skills" / "aek-bugfix" / "SKILL.md").is_file()

    # 3. Plan localized bugfix -> FAST path + aek-bugfix skill + file pointers
    capsys.readouterr()
    assert (
        main(
            [
                "plan",
                "-C",
                str(repo),
                "--task",
                "fix-add",
                "--intent",
                "bugfix",
                "--files",
                "calc.py",
                "--complete-phase",
                "inspect",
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
    pointer_paths = [p["path"] for p in plan_out["context_manifest"]["pointers"]]
    assert "calc.py" in pointer_paths
    assert "tests/test_calc.py" in pointer_paths

    # 4. Initial verify before fix -> deterministic pytest FAILS (exit 1)
    assert main(["verify", "-C", str(repo), "--task", "fix-add"]) == 1

    # 5. Apply fix and verify -> PASS (exit 0)
    (repo / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b  # fixed\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["verify", "-C", str(repo), "--task", "fix-add", "--json"]) == 0
    ev_out = json.loads(capsys.readouterr().out)
    assert ev_out["overall_status"] == "PASS"
    assert ev_out["deterministic"][0]["status"] == "PASS"

    # 6. Status shows valid state and non-stale evidence
    capsys.readouterr()
    assert main(["status", "-C", str(repo), "--task", "fix-add", "--json"]) == 0
    st1 = json.loads(capsys.readouterr().out)
    assert st1["evidence_status"] == "PASS"
    assert st1["evidence_stale"] is False

    # 7. Edit watched file -> live SHA-256 invalidation detected by status
    (repo / "calc.py").write_text(
        "def add(a: int, b: int) -> int:\n    # updated\n    return a + b\n", encoding="utf-8"
    )
    capsys.readouterr()
    assert main(["status", "-C", str(repo), "--task", "fix-add", "--json"]) == 0
    st2 = json.loads(capsys.readouterr().out)
    assert st2["evidence_stale"] is True
    assert st2["evidence_status"] == "PARTIAL"

    # 8. Re-verify clears staleness and passes again
    assert main(["verify", "-C", str(repo), "--task", "fix-add"]) == 0

    # 9. Clean removal preserves user AGENTS.md and custom skills.json entry
    assert main(["sync", "-C", str(repo), "--remove"]) == 0
    assert "Keep functions pure." in (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert "<!-- aek:begin -->" not in (repo / "AGENTS.md").read_text(encoding="utf-8")
    final_skills = json.loads((repo / ".agents" / "skills.json").read_text(encoding="utf-8"))
    assert final_skills["entries"] == [{"path": "local/custom-skills"}]

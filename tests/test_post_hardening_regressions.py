"""Regression tests for the post-hardening fix round (P0-2, P1-1, P2-1, P2-2)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import init_git_repo, run_git

from aek.adapters.base import merge_managed_block, remove_managed_block
from aek.cli import main
from aek.core.config import detect_project_checks
from aek.core.io import quote_command_arg
from aek.packs.engineering.config import load_project_config
from aek.packs.engineering.gates import evidence_file_path
from aek.quality.runner import _classify_check_result, run_deterministic_check


def test_p0_2_detect_project_checks_omits_watch_paths(tmp_path: Path) -> None:
    """Auto-detected checks must omit watch_paths so they use the safe git-diff fallback."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n[tool.ruff]\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "go.mod").write_text("module example.com/demo\n", encoding="utf-8")
    (tmp_path / "Cargo.toml").write_text("[package]\nname='demo'\nversion='0.1.0'\n", encoding="utf-8")

    checks = detect_project_checks(tmp_path)
    by_id = {c["id"]: c for c in checks}
    assert {"pytest", "ruff", "go-test", "cargo-test"}.issubset(by_id)
    for check in checks:
        assert "watch_paths" not in check


def test_p0_2_auto_detected_pytest_invalidates_on_unwatched_data_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reviewer repro: auto-detected pytest invalidates cache when tests/expected.txt changes."""
    # Ensure auto-detected `python3`/`python` resolves to the active test interpreter with pytest.
    bin_dir = str(Path(sys.executable).parent)
    monkeypatch.setenv("PATH", bin_dir + os.pathsep + os.environ.get("PATH", ""))

    repo = tmp_path / "p0-2-repro"
    repo.mkdir()
    init_git_repo(
        repo,
        files={
            "pyproject.toml": "[project]\nname = 'repro'\nversion = '0.1.0'\n",
            "tests/expected.txt": "42\n",
            "tests/test_data.py": (
                "from pathlib import Path\n\n"
                "def test_expected_value() -> None:\n"
                "    assert Path(__file__).with_name('expected.txt').read_text(encoding='utf-8').strip() == '42'\n"
            ),
        },
    )

    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0
    cfg = load_project_config(repo)
    pytest_checks = [c for c in cfg.checks if c["id"] == "pytest"]
    assert len(pytest_checks) == 1
    assert "watch_paths" not in pytest_checks[0]

    run_git(repo, "add", ".aek/project.yaml", ".aek/.gitignore", "AGENTS.md", ".agents/skills.json")
    run_git(repo, "commit", "-m", "chore: adopt aek")

    assert main(["plan", "-C", str(repo), "--task", "t-data", "--intent", "bugfix", "--files", "tests/test_data.py"]) == 0
    assert main(["verify", "-C", str(repo), "--task", "t-data"]) == 0

    ev1 = json.loads(evidence_file_path(repo, "t-data").read_text(encoding="utf-8"))
    assert ev1["overall_status"] == "PASS"
    fp1 = ev1["deterministic"][0]["inputs_fingerprint"]
    assert "aek:git_head" in fp1
    assert "aek:git_diff" in fp1

    # Mutate non-Python test data file so raw pytest fails
    (repo / "tests" / "expected.txt").write_text("99\n", encoding="utf-8")
    raw = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"], cwd=repo, capture_output=True, text=True, check=False,
    )
    assert raw.returncode != 0

    # `aek verify` WITHOUT --no-cache must rerun pytest and report FAIL
    assert main(["verify", "-C", str(repo), "--task", "t-data"]) == 1
    ev2 = json.loads(evidence_file_path(repo, "t-data").read_text(encoding="utf-8"))
    assert ev2["overall_status"] == "FAIL"
    assert ev2["deterministic"][0]["status"] == "FAIL"
    assert ev2["deterministic"][0]["cached"] is False


def test_p1_1_crlf_managed_files_round_trip_byte_exact(tmp_path: Path) -> None:
    """CRLF managed files must survive init/sync/doctor/sync --remove byte-exact on every OS."""
    repo = tmp_path / "p1-1-crlf"
    repo.mkdir()
    orig_agents_bytes = b"# Team rules\r\nUse tabs.\r\n"
    (repo / "AGENTS.md").write_bytes(orig_agents_bytes)

    skills_dir = repo / ".agents"
    skills_dir.mkdir()
    skills_text_crlf = (
        json.dumps({"entries": [{"path": "tools/custom"}]}, indent=2) + "\n"
    ).replace("\n", "\r\n")
    orig_skills_bytes = skills_text_crlf.encode("utf-8")
    (skills_dir / "skills.json").write_bytes(orig_skills_bytes)

    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0

    synced_agents = (repo / "AGENTS.md").read_bytes()
    assert b"<!-- aek:begin -->\r\n" in synced_agents
    assert b"\n" not in synced_agents.replace(b"\r\n", b"")

    synced_skills = (skills_dir / "skills.json").read_bytes()
    assert b"\r\n" in synced_skills
    assert b"\n" not in synced_skills.replace(b"\r\n", b"")

    assert main(["doctor", "-C", str(repo)]) == 0
    assert main(["sync", "-C", str(repo)]) == 0
    assert (repo / "AGENTS.md").read_bytes() == synced_agents
    assert (skills_dir / "skills.json").read_bytes() == synced_skills

    assert main(["sync", "-C", str(repo), "--remove"]) == 0
    assert (repo / "AGENTS.md").read_bytes() == orig_agents_bytes
    assert (skills_dir / "skills.json").read_bytes() == orig_skills_bytes


def test_p1_1_crlf_preserved_with_surrounding_user_text() -> None:
    """CRLF line endings are preserved when AEK block sits between user sections."""
    existing = "# Top\r\n<!-- aek:begin -->\r\nold\r\n<!-- aek:end -->\r\n# Bottom\r\n"
    merged, changed = merge_managed_block(existing, "<!-- aek:begin -->\nnew\n<!-- aek:end -->")
    assert changed is True
    assert "\n" not in merged.replace("\r\n", "")
    assert merged == "# Top\r\n<!-- aek:begin -->\r\nnew\r\n<!-- aek:end -->\r\n# Bottom\r\n"

    removed, rem_changed = remove_managed_block(merged)
    assert rem_changed is True
    assert removed == "# Top\r\n\r\n# Bottom\r\n"


def test_p2_1_timeout_kills_whole_process_tree(tmp_path: Path) -> None:
    """Timeout must kill child processes spawned under the shell, not leave orphans."""
    cmd = (
        f"echo start && {quote_command_arg(sys.executable)} -c "
        "\"import pathlib, time; time.sleep(6); pathlib.Path('marker.txt').write_text('leaked', encoding='utf-8')\""
    )
    t0 = time.monotonic()
    res = run_deterministic_check(
        tmp_path,
        {
            "id": "timeout-tree",
            "kind": "test",
            "command": cmd,
            "timeout_seconds": 2,
        },
    )
    assert res.status == "FAIL"
    assert res.exit_code is None
    assert "Timed out after 2s" in (res.reason or "")

    remaining = 7.0 - (time.monotonic() - t0)
    if remaining > 0:
        time.sleep(remaining)
    assert not (tmp_path / "marker.txt").exists()


def test_p2_2_windows_command_not_found_maps_to_not_run() -> None:
    """Windows cmd.exe exit 1 with 'is not recognized...' maps to NOT_RUN; POSIX keeps 126/127."""
    win_stderr = (
        "'aek_missing_cmd' is not recognized as an internal or external command,\r\n"
        "operable program or batch file.\r\n"
    )
    assert _classify_check_result("aek_missing_cmd", 1, "", win_stderr, is_windows=True) == (
        "NOT_RUN",
        "command not found (exit code 1)",
    )
    assert _classify_check_result("aek_missing_cmd", 9009, "", "", is_windows=True) == (
        "NOT_RUN",
        "command not found (exit code 9009)",
    )
    assert _classify_check_result("pytest -q", 1, "1 failed\n", "", is_windows=True) == (
        "FAIL",
        "Exited with code 1",
    )

    # POSIX keeps 126/127 behavior and does not misclassify exit 1
    assert _classify_check_result("aek_missing_cmd", 127, "", "", is_windows=False) == (
        "NOT_RUN",
        "command not found (exit code 127)",
    )
    assert _classify_check_result("aek_missing_cmd", 126, "", "", is_windows=False) == (
        "NOT_RUN",
        "command not found (exit code 126)",
    )
    assert _classify_check_result("aek_missing_cmd", 1, "", win_stderr, is_windows=False) == (
        "FAIL",
        "Exited with code 1",
    )

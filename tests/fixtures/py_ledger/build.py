"""Helper to materialize the isolated ``py_ledger`` Git eval fixture on disk."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import yaml

FIXTURE_TEMPLATE_DIR = Path(__file__).resolve().parent
_DETERMINISTIC_DATE = "2026-01-01T00:00:00+00:00"


def _run_git(cwd: Path, *args: str) -> str:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_DATE"] = _DETERMINISTIC_DATE
    env["GIT_COMMITTER_DATE"] = _DETERMINISTIC_DATE
    cmd = ["git", "-c", "core.hooksPath=", *args]
    if args and args[0] == "commit" and "--no-verify" not in args:
        cmd.append("--no-verify")
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return proc.stdout.strip()


def materialize_py_ledger_fixture(dest_dir: Path) -> Path:
    """Create a pinned Git fixture and ``eval-fixture.yaml`` inside ``dest_dir``."""
    target = dest_dir.resolve()
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)

    repo_dir = target / "repo"
    shutil.copytree(FIXTURE_TEMPLATE_DIR / "source", repo_dir)
    _run_git(repo_dir, "init")
    _run_git(repo_dir, "config", "user.email", "fixture@aek.local")
    _run_git(repo_dir, "config", "user.name", "AEK Fixture")
    _run_git(
        repo_dir,
        "add",
        "pyproject.toml",
        "ledger/__init__.py",
        "ledger/parser.py",
        "ledger/calculator.py",
        "ledger/cli.py",
        "tests/test_ledger.py",
    )
    _run_git(repo_dir, "commit", "-m", "initial py-ledger fixture")
    base_commit = _run_git(repo_dir, "rev-parse", "HEAD")

    hidden_dir = target / "hidden_tests"
    hidden_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(FIXTURE_TEMPLATE_DIR / "hidden_tests" / "test_acceptance.py", hidden_dir / "test_acceptance.py")
    shutil.copy2(FIXTURE_TEMPLATE_DIR / "prompt.txt", target / "prompt.txt")

    manifest_path = target / "eval-fixture.yaml"
    manifest = {
        "fixture_name": "py-ledger",
        "repo_path": "repo",
        "base_commit": base_commit,
        "default_adapter": "antigravity",
        "default_profile": "rapid",
        "tasks": [
            {
                "task_id": "multi-currency-ledger-report",
                "prompt_file": "prompt.txt",
                "regression_command": "{python} -m pytest -q tests/test_ledger.py",
                "acceptance_command": "{python} -m pytest -q tests/test_acceptance_hidden.py",
                "hidden_acceptance_files": [
                    {
                        "source": "hidden_tests/test_acceptance.py",
                        "dest": "tests/test_acceptance_hidden.py",
                    }
                ],
                "expected_files": [
                    "ledger/__init__.py",
                    "ledger/parser.py",
                    "ledger/calculator.py",
                    "ledger/cli.py",
                    "tests/test_ledger.py",
                    "tests/*.py",
                ],
                "grader_timeout_seconds": 60,
            }
        ],
    }
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    return manifest_path

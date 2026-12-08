"""Behavioral checks for deterministic verification cache boundaries."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from conftest import init_git_repo

from aek.cli import main
from aek.core.io import quote_command_arg
from aek.packs.engineering.config import (
    build_default_project_config,
    write_project_config,
)


def test_undeclared_environment_dependency_cannot_return_cached_pass(tmp_path: Path, monkeypatch) -> None:
    init_git_repo(tmp_path, files={"app.py": "pass\n"})
    config = build_default_project_config(tmp_path, name="cache-env", profile="rapid")
    config["checks"] = [{
        "id": "env", "kind": "test",
        "command": f'''{quote_command_arg(sys.executable)} -c "import os; assert os.getenv('AEK_CACHE_PROBE') == 'ok'"''',
    }]
    write_project_config(tmp_path, config)
    assert main(["plan", "-C", str(tmp_path), "--task", "cache", "--files", "app.py"]) == 0
    verify = ["verify", "-C", str(tmp_path), "--task", "cache"]
    monkeypatch.setenv("AEK_CACHE_PROBE", "ok")
    assert main(verify) == 0
    monkeypatch.setenv("AEK_CACHE_PROBE", "different")
    assert main(verify) == 1
    assert main([*verify, "--no-cache"]) == 1


def test_declared_cache_tracks_environment_lockfiles_runtime_and_strict_mode(
    tmp_path: Path, monkeypatch,
) -> None:
    init_git_repo(tmp_path, files={"app.py": "pass\n", "requirements.lock": "version=1\n", "tools.version": "1\n"})
    config = build_default_project_config(tmp_path, name="cache-inputs", profile="rapid")
    config["checks"] = [{
        "id": "env", "kind": "test", "watch_paths": ["app.py"],
        "cache_toolchain": [sys.executable, "./tools.version"], "cache_env": ["AEK_CACHE_PROBE"],
        "command": f'''{quote_command_arg(sys.executable)} -c "import os; print(os.getenv('AEK_CACHE_PROBE'), os.getenv('AEK_TEST_SECRET_TOKEN'))"''',
    }]
    write_project_config(tmp_path, config)
    assert main(["plan", "-C", str(tmp_path), "--task", "cache", "--files", "app.py"]) == 0
    verify = ["verify", "-C", str(tmp_path), "--task", "cache"]
    evidence = tmp_path / ".aek" / "tasks" / "cache" / "evidence.json"

    def verify_cache(*flags: str, cached: bool) -> None:
        assert main([*verify, *flags]) == 0
        raw = evidence.read_text(encoding="utf-8")
        assert "synthetic-sensitive-value" not in raw
        assert "synthetic-inferred-token" not in raw
        assert json.loads(raw)["deterministic"][0]["cached"] is cached

    monkeypatch.setenv("AEK_TEST_SECRET_TOKEN", "synthetic-inferred-token")
    monkeypatch.setenv("AEK_CACHE_PROBE", "synthetic-sensitive-value")
    verify_cache(cached=False)
    verify_cache(cached=True)
    verify_cache("--strict", cached=False)
    monkeypatch.setenv("AEK_CACHE_PROBE", "new")
    verify_cache(cached=False)
    (tmp_path / "tools.version").write_text("2\n", encoding="utf-8", newline="\n")
    verify_cache(cached=False)
    (tmp_path / "requirements.lock").write_text("version=2\n", encoding="utf-8", newline="\n")
    verify_cache(cached=False)
    verify_cache(cached=True)
    stored = json.loads(evidence.read_text(encoding="utf-8"))
    del stored["deterministic"][0]["inputs_fingerprint"]["aek:cache_format"]
    evidence.write_text(json.dumps(stored), encoding="utf-8", newline="\n")
    verify_cache(cached=False)


@pytest.mark.skipif(os.name != "posix", reason="executable bits require POSIX semantics")
def test_watched_file_mode_change_invalidates_cached_pass(tmp_path: Path) -> None:
    init_git_repo(tmp_path, files={"app.py": "pass\n"})
    script = tmp_path / "app.py"
    script.chmod(0o755)
    config = build_default_project_config(tmp_path, name="cache-mode", profile="rapid")
    config["checks"] = [{
        "id": "mode", "kind": "test", "watch_paths": ["app.py"],
        "cache_toolchain": [sys.executable],
        "command": f'''{quote_command_arg(sys.executable)} -c "import os; assert os.access('app.py', os.X_OK)"''',
    }]
    write_project_config(tmp_path, config)
    assert main(["plan", "-C", str(tmp_path), "--task", "cache", "--files", "app.py"]) == 0
    verify = ["verify", "-C", str(tmp_path), "--task", "cache"]
    assert main(verify) == 0
    script.chmod(0o644)
    assert main(verify) == 1

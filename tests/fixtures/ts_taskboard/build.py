"""Helper to materialize the isolated ``ts_taskboard`` Git eval fixture on disk."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import yaml

from aek.core.io import quote_command_arg

FIXTURE_TEMPLATE_DIR = Path(__file__).resolve().parent
_DETERMINISTIC_DATE = "2026-01-01T00:00:00+00:00"
_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)")


def _parse_semver(raw: str) -> tuple[int, int, int] | None:
    match = _SEMVER_RE.match(raw.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _supports_native_ts(version: tuple[int, int, int]) -> bool:
    """Return True for Node.js versions with unflagged native TypeScript type-stripping."""
    return (22, 18, 0) <= version < (23, 0, 0) or version >= (23, 6, 0)


def _probe_node_version(executable: Path | str) -> tuple[int, int, int] | None:
    try:
        proc = subprocess.run(
            [str(executable), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return _parse_semver(proc.stdout)


def _real_user_homes() -> list[Path]:
    """Return candidate user home dirs, including OS passwd home when HOME is isolated in tests."""
    homes: list[Path] = []
    seen: set[Path] = set()

    def _add(raw: str | None) -> None:
        if not raw:
            return
        candidate = Path(raw)
        if candidate.is_dir() and candidate not in seen:
            seen.add(candidate)
            homes.append(candidate)

    _add(os.environ.get("HOME"))
    if os.name != "nt":
        try:
            import pwd

            _add(pwd.getpwuid(os.getuid()).pw_dir)
        except (ImportError, KeyError, OSError):
            pass
    else:
        _add(os.environ.get("USERPROFILE"))
        drive = os.environ.get("HOMEDRIVE", "")
        homepath = os.environ.get("HOMEPATH", "")
        if drive and homepath:
            _add(drive + homepath)
    return homes


def _iter_sorted_version_dirs(parent: Path) -> list[Path]:
    if not parent.is_dir():
        return []
    try:
        children = [p for p in parent.iterdir() if p.is_dir()]
    except OSError:
        return []
    return sorted(
        children,
        key=lambda p: (_parse_semver(p.name) or (0, 0, 0), p.name),
        reverse=True,
    )


def _iter_node_candidates() -> list[Path]:
    """Collect candidate Node.js executables in deterministic priority order."""
    is_win = os.name == "nt"
    node_name = "node.exe" if is_win else "node"
    candidates: list[Path] = []
    seen_keys: set[Path] = set()

    def _add(path: Path) -> None:
        if not path.is_file():
            return
        if not is_win and not os.access(path, os.X_OK):
            return
        try:
            key = path.resolve()
        except OSError:
            key = path
        if key not in seen_keys:
            seen_keys.add(key)
            candidates.append(path)

    which_node = shutil.which("node")
    if which_node:
        _add(Path(which_node))

    fnm_multi = os.environ.get("FNM_MULTISHELL_PATH")
    if fnm_multi:
        _add(Path(fnm_multi) / (node_name if is_win else f"bin/{node_name}"))

    homes = _real_user_homes()

    fnm_dirs: list[Path] = []
    if os.environ.get("FNM_DIR"):
        fnm_dirs.append(Path(os.environ["FNM_DIR"]))
    for home in homes:
        fnm_dirs.append(home / "Library" / "Application Support" / "fnm")
        xdg_data = os.environ.get("XDG_DATA_HOME")
        if xdg_data:
            fnm_dirs.append(Path(xdg_data) / "fnm")
        fnm_dirs.append(home / ".local" / "share" / "fnm")
        fnm_dirs.append(home / ".fnm")
    if is_win:
        for env_key in ("APPDATA", "LOCALAPPDATA"):
            if os.environ.get(env_key):
                fnm_dirs.append(Path(os.environ[env_key]) / "fnm")

    for fnm_dir in fnm_dirs:
        if not fnm_dir.is_dir():
            continue
        default_bin = fnm_dir / "aliases" / "default"
        _add(default_bin / (node_name if is_win else f"bin/{node_name}"))
        for ver_dir in _iter_sorted_version_dirs(fnm_dir / "node-versions"):
            inst = ver_dir / "installation"
            _add(inst / (node_name if is_win else f"bin/{node_name}"))

    nvm_dirs: list[Path] = []
    if os.environ.get("NVM_DIR"):
        nvm_dirs.append(Path(os.environ["NVM_DIR"]))
    if is_win and os.environ.get("NVM_HOME"):
        nvm_dirs.append(Path(os.environ["NVM_HOME"]))
    for home in homes:
        nvm_dirs.append(home / ".nvm")
    for nvm_dir in nvm_dirs:
        for ver_dir in _iter_sorted_version_dirs(nvm_dir / "versions" / "node"):
            _add(ver_dir / "bin" / node_name)
        if is_win:
            for ver_dir in _iter_sorted_version_dirs(nvm_dir):
                _add(ver_dir / node_name)

    volta_dirs: list[Path] = []
    if os.environ.get("VOLTA_HOME"):
        volta_dirs.append(Path(os.environ["VOLTA_HOME"]))
    for home in homes:
        volta_dirs.append(home / ".volta")
    for volta_dir in volta_dirs:
        _add(volta_dir / "bin" / node_name)

    if not is_win:
        for home in homes:
            _add(home / ".local" / "share" / "mise" / "shims" / node_name)
            _add(home / ".asdf" / "shims" / node_name)
            _add(home / ".nodenv" / "shims" / node_name)
        for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
            _add(Path(prefix) / node_name)
    else:
        for env_key in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(env_key):
                _add(Path(os.environ[env_key]) / "nodejs" / node_name)

    return candidates


def _resolve_node_executable() -> str:
    """Resolve a Node.js executable, preferring versions with native TypeScript execution."""
    fallback: str | None = None
    for candidate in _iter_node_candidates():
        version = _probe_node_version(candidate)
        if version is None:
            continue
        if _supports_native_ts(version):
            return str(candidate)
        if fallback is None:
            fallback = str(candidate)
    return fallback or "node"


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


def materialize_ts_taskboard_fixture(dest_dir: Path) -> Path:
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
        "package.json",
        "tsconfig.json",
        "src/types.ts",
        "src/store.ts",
        "src/service.ts",
        "src/cli.ts",
        "tests/taskboard.test.ts",
    )
    _run_git(repo_dir, "commit", "-m", "initial ts-taskboard fixture")
    base_commit = _run_git(repo_dir, "rev-parse", "HEAD")

    hidden_dir = target / "hidden_tests"
    hidden_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(FIXTURE_TEMPLATE_DIR / "hidden_tests" / "acceptance.test.ts", hidden_dir / "acceptance.test.ts")
    shutil.copy2(FIXTURE_TEMPLATE_DIR / "prompt.txt", target / "prompt.txt")

    node_cmd = quote_command_arg(_resolve_node_executable())
    manifest_path = target / "eval-fixture.yaml"
    manifest = {
        "fixture_name": "ts-taskboard",
        "repo_path": "repo",
        "base_commit": base_commit,
        "default_adapter": "antigravity",
        "default_profile": "rapid",
        "tasks": [
            {
                "task_id": "dependency-graph-and-scheduling",
                "prompt_file": "prompt.txt",
                "regression_command": f'{node_cmd} --test "tests/*.test.ts"',
                "acceptance_command": f"{node_cmd} --test tests/acceptance.hidden.test.ts",
                "hidden_acceptance_files": [
                    {
                        "source": "hidden_tests/acceptance.test.ts",
                        "dest": "tests/acceptance.hidden.test.ts",
                    }
                ],
                "expected_files": [
                    "src/types.ts",
                    "src/store.ts",
                    "src/service.ts",
                    "src/cli.ts",
                    "tests/taskboard.test.ts",
                    "tests/*.test.ts",
                ],
                "grader_timeout_seconds": 60,
            }
        ],
    }
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    return manifest_path

"""Process boundaries for evaluation. Docker trials never inherit host credentials."""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

_RUNTIME_ENV = {
    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL", "LC_CTYPE",
}


def runtime_env(source: dict[str, str]) -> dict[str, str]:
    return {key: value for key, value in source.items() if key.upper() in _RUNTIME_ENV}


def isolated_git_env() -> dict[str, str]:
    env = runtime_env(dict(os.environ))
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def run_git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run bounded Git plumbing without ambient configuration or hooks."""
    return subprocess.run(
        ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", *args],
        cwd=cwd, env=isolated_git_env(), capture_output=True, encoding="utf-8",
        errors="replace", timeout=60, check=check,
    )


def run_local(
    command: str | Sequence[str], *, workspace: Path, env: dict[str, str], timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Run operator-trusted commands, cleaning up their process group on POSIX."""
    with subprocess.Popen(
        command, shell=isinstance(command, str), cwd=workspace, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace", start_new_session=sys.platform != "win32",
    ) as child:
        try:
            out, err = child.communicate(timeout=timeout)
        finally:
            if sys.platform != "win32":
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            elif child.poll() is None:
                subprocess.run(
                    ["taskkill", "/pid", str(child.pid), "/t", "/f"],
                    env=runtime_env(dict(os.environ)), capture_output=True, timeout=10, check=False,
                )
                child.kill()
        return subprocess.CompletedProcess(command, child.returncode, out, err)


class TrialLaunchError(RuntimeError):
    """Docker could not launch a trial. Cleanup still applies."""


class DockerIsolation:
    """A fresh offline Linux container per invocation on a trusted local Docker engine."""

    workspace = "/trial"
    prompt = "/aek-prompt"
    path = "/aek-bin:/usr/local/bin:/usr/bin:/bin"

    def __init__(self, image: str) -> None:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
            raise ValueError("--sandbox-image requires an immutable local Docker image ID (sha256:…).")
        executable = shutil.which("docker")
        if not executable:
            raise ValueError("REAL eval isolation requires a local Docker CLI and daemon.")
        self.image = image
        self.env = {**runtime_env(dict(os.environ)), "HOME": str(Path.home())}
        endpoint = subprocess.run(
            [executable, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            env=self.env, capture_output=True, encoding="utf-8", timeout=10, check=False,
        )
        host = endpoint.stdout.strip()
        if endpoint.returncode or not host.startswith(("unix:///", "npipe:////./pipe/")):
            raise ValueError("REAL eval isolation requires a local Docker socket.")
        self.docker = [executable, "--host", host]
        info = self._control("image", "inspect", "--format", "{{.Os}} {{.Id}}", image)
        if info.returncode or info.stdout.strip() != f"linux {image}":
            raise ValueError("REAL eval isolation requires the pinned Linux image on the local Docker daemon.")

    def _control(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*self.docker, *argv], env=self.env, capture_output=True, encoding="utf-8",
            timeout=15, check=False,
        )

    def run(
        self, command: str | Sequence[str], *, workspace: Path, timeout: int,
        env: dict[str, str] | None = None, prompt: Path | None = None,
        source: Path | None = None, shim: Path | None = None, readonly: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        name = "aek-eval-" + uuid4().hex
        uid = os.getuid() if hasattr(os, "getuid") else 1000
        gid = os.getgid() if hasattr(os, "getgid") else 1000
        args = [
            "--name", name, "--pull", "never", "--network", "none", "--read-only",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "128",
            "--user", f"{uid}:{gid}", "--workdir", self.workspace,
            "--tmpfs", "/tmp:rw,nosuid,nodev,mode=1777,size=256m",
            "--env", "HOME=/tmp", "--env", f"PATH={self.path}", "--entrypoint", "/bin/sh",
        ]
        mounts = [(workspace, self.workspace, readonly), (workspace / ".git", f"{self.workspace}/.git", True)]
        for local, remote in ((prompt, self.prompt), (source, "/aek-source"), (shim, "/aek-bin")):
            if local is not None:
                mounts.append((local, remote, True))
        for local, remote, mount_readonly in mounts:
            resolved = str(local.resolve(strict=True))
            if any(char in resolved for char in ',\r\n"'):
                raise ValueError("Trial bind mount path contains unsupported characters.")
            mount = f"type=bind,source={resolved},target={remote}"
            args.extend(["--mount", f"{mount},readonly" if mount_readonly else mount])
        for key, value in (env or {}).items():
            args.extend(["--env", f"{key}={value}"])
        argv = (
            ["-c", command] if isinstance(command, str)
            else ["-c", 'exec "$@"', "aek-eval", *command]
        )
        try:
            created = self._control("create", *args, self.image, *argv)
            if created.returncode:
                raise TrialLaunchError("Docker could not create the isolated trial.")
            proc = run_local(
                [*self.docker, "start", "--attach", name],
                workspace=workspace, env=self.env, timeout=timeout,
            )
            if proc.returncode == 125:
                raise TrialLaunchError("Docker could not start the isolated trial.")
            return proc
        finally:
            cleanup = self._control("rm", "-f", "-v", name)
            if cleanup.returncode and "No such container" not in cleanup.stderr:
                raise ValueError("Docker could not confirm trial cleanup; inspect the local daemon.")

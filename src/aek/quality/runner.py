"""Cross-platform subprocess runner for configured deterministic checks."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aek.core.io import redact_secrets

MAX_OUTPUT_TAIL_BYTES = 4096
_CMD_NOT_FOUND_CODES = frozenset({126, 127})
_PYTHON_MOD_FLAG_RE = re.compile(r"(?:^|\s)-m\s+([A-Za-z_][A-Za-z0-9_.]*)")
_SENSITIVE_ENV_NAME = re.compile(r"(?:^|_)(?:TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_KEY|PRIVATE_KEY)(?:_|$)", re.IGNORECASE)
_NO_MODULE_NAMED_RE = re.compile(r"^\s*[^\n]+:\s*No module named\s+([A-Za-z_][A-Za-z0-9_.-]*)\s*$")
_WIN_CMD_NOT_FOUND_RE = re.compile(
    r"is not recognized as an internal or external command",
    re.IGNORECASE,
)


def _classify_check_result(
    command: str,
    rc: int,
    stdout: str,
    stderr: str,
    *,
    is_windows: bool | None = None,
) -> tuple[str, str | None]:
    """Classify a deterministic check return code and output into ``(status, reason)``."""
    win = (os.name == "nt") if is_windows is None else is_windows
    if rc == 0:
        return "PASS", None
    if rc in _CMD_NOT_FOUND_CODES or (
        win and (rc == 9009 or (rc == 1 and _WIN_CMD_NOT_FOUND_RE.search(stderr)))
    ):
        return "NOT_RUN", f"command not found (exit code {rc})"

    missing_mod: str | None = None
    if rc == 1 and not stdout.strip():
        m_flag = _PYTHON_MOD_FLAG_RE.search(command)
        no_mod = _NO_MODULE_NAMED_RE.match(stderr.strip())
        if m_flag and no_mod and no_mod.group(1).split(".", 1)[0] == m_flag.group(1).split(".", 1)[0]:
            missing_mod = no_mod.group(1)
    if missing_mod is not None:
        return "NOT_RUN", f"Python module '{missing_mod}' not installed (No module named {missing_mod})"
    return "FAIL", f"Exited with code {rc}"


def validate_check_cwd(repo_root: Path, rel_cwd: str | None) -> Path:
    """Resolve a check's ``cwd`` and reject paths outside ``repo_root``."""
    root = repo_root.resolve()
    if not rel_cwd:
        return root
    workdir = (root / rel_cwd).resolve()
    try:
        workdir.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Check cwd escapes repository root: '{rel_cwd}'") from exc
    return workdir


@dataclass(frozen=True)
class DeterministicRunResult:
    """Captured execution output of a single deterministic check."""

    status: str
    exit_code: int | None
    duration_ms: int
    executed_at: str
    output_tail: str | None
    reason: str | None
    stdout: str | None = None


def redact_check_text(text: str, check_spec: dict[str, Any]) -> str:
    declared = set(check_spec.get("cache_env", []))
    values = {
        value for name, value in os.environ.items()
        if value and (name in declared or (len(value) >= 4 and _SENSITIVE_ENV_NAME.search(name)))
    }
    for value in sorted(values, key=len, reverse=True):
        text = text.replace(value, "[REDACTED]")
    return redact_secrets(text)


def _truncate_output_tail(stdout: str, stderr: str, check_spec: dict[str, Any]) -> str | None:
    combined = stdout
    if stderr:
        combined = f"{stdout}\n{stderr}" if stdout else stderr
    combined = redact_check_text(combined.strip(), check_spec)
    if not combined:
        return None

    tail = combined[-MAX_OUTPUT_TAIL_BYTES:]
    encoded = tail.encode("utf-8", errors="replace")
    while len(encoded) > MAX_OUTPUT_TAIL_BYTES:
        tail = tail[len(tail) // 8 or 1 :]
        encoded = tail.encode("utf-8", errors="replace")
    return tail


def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    """Terminate the subprocess and any child processes it spawned."""
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            proc.kill()
        return

    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        proc.kill()


def run_deterministic_check(
    repo_root: Path, check_spec: dict[str, Any], *, input_text: str | None = None,
) -> DeterministicRunResult:
    """Execute ``check_spec['command']`` synchronously and capture bounded output."""
    rel_cwd = check_spec.get("cwd")
    timeout = int(check_spec.get("timeout_seconds", 120))
    executed_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")

    try:
        workdir = validate_check_cwd(repo_root, rel_cwd)
    except ValueError as exc:
        return DeterministicRunResult(
            status="FAIL",
            exit_code=None,
            duration_ms=0,
            executed_at=executed_at,
            output_tail=None,
            reason=str(exc),
        )

    if not workdir.is_dir():
        return DeterministicRunResult(
            status="FAIL",
            exit_code=None,
            duration_ms=0,
            executed_at=executed_at,
            output_tail=None,
            reason=f"Working directory does not exist: {workdir}",
        )

    start = time.monotonic()
    try:
        if sys.platform == "win32":
            proc = subprocess.Popen(
                check_spec["command"],
                shell=True,
                cwd=str(workdir),
                stdin=subprocess.PIPE if input_text is not None else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        else:
            proc = subprocess.Popen(
                check_spec["command"],
                shell=True,
                cwd=str(workdir),
                stdin=subprocess.PIPE if input_text is not None else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
            )
    except OSError as exc:
        duration_ms = max(0, int((time.monotonic() - start) * 1000))
        return DeterministicRunResult(
            status="FAIL",
            exit_code=None,
            duration_ms=duration_ms,
            executed_at=executed_at,
            output_tail=None,
            reason=f"Execution failed: {exc}",
        )

    try:
        stdout, stderr = proc.communicate(input=input_text, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _terminate_process_tree(proc)
        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        duration_ms = max(0, int((time.monotonic() - start) * 1000))
        return DeterministicRunResult(
            status="FAIL",
            exit_code=None,
            duration_ms=duration_ms,
            executed_at=executed_at,
            output_tail=_truncate_output_tail(out, err, check_spec),
            reason=f"Timed out after {timeout}s",
        )

    duration_ms = max(0, int((time.monotonic() - start) * 1000))
    tail = _truncate_output_tail(stdout or "", stderr or "", check_spec)
    rc = int(proc.returncode)
    status, reason = _classify_check_result(
        check_spec["command"],
        rc,
        stdout or "",
        stderr or "",
    )
    return DeterministicRunResult(
        status=status,
        exit_code=rc,
        duration_ms=duration_ms,
        executed_at=executed_at,
        output_tail=tail,
        reason=reason,
        stdout=(
            stdout if input_text is not None and len(stdout.encode("utf-8")) <= MAX_OUTPUT_TAIL_BYTES else None
        ),
    )

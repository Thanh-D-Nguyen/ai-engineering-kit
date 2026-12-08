"""Agent CLI runners for controlled A/B evaluation trials."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from aek.core.io import quote_command_arg
from aek.eval.execution import DockerIsolation, run_local, runtime_env

VALID_PERMISSION_MODES = ("dangerously-skip-permissions", "accept-edits", "plan")


def _validate_cli_arg_value(label: str, value: str) -> str:
    cleaned = value.strip()
    if not cleaned or "\x00" in value or cleaned.startswith("-"):
        raise ValueError(f"Invalid {label} '{value}': must be non-empty and must not start with '-'.")
    return cleaned


@dataclass(frozen=True)
class AgentRunRequest:
    """Parameters passed identically across paired arms to an agent runner."""

    workspace: Path
    prompt: str
    arm: str
    model_id: str
    reasoning_effort: str | None
    tool_permissions: str
    timeout_seconds: int
    max_turns: int | None
    env: dict[str, str]
    budget_limit_usd: float | None = None
    isolation: DockerIsolation | None = None
    source: Path | None = None
    shim: Path | None = None
    allow_unisolated: bool = False
    allow_unsafe_permissions: bool = False

    def execute(
        self, command: str | list[str], *, env: dict[str, str] | None = None, prompt: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if self.tool_permissions == "dangerously-skip-permissions" and not self.allow_unsafe_permissions:
            raise ValueError("Permission bypass requires explicit authorization.")
        if self.isolation:
            return self.isolation.run(
                command, workspace=self.workspace, timeout=self.timeout_seconds,
                env=env, prompt=prompt, source=self.source, shim=self.shim,
            )
        if not self.allow_unisolated:
            raise ValueError("Agent execution requires an isolation boundary.")
        return run_local(
            command, workspace=self.workspace, timeout=self.timeout_seconds,
            env={**runtime_env(self.env), **(env or {})},
        )


@dataclass(frozen=True)
class AgentRunResult:
    """Observed execution output and honest telemetry from an agent invocation."""

    exit_code: int | None
    timed_out: bool
    wall_clock_seconds: float
    transcript_text: str
    raw_stdout: str
    raw_stderr: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None
    estimated_cost_usd: float | None = None
    human_interventions: int = 0
    num_turns: int | None = None
    error: str | None = None


class AgentRunner(Protocol):
    """Uniform runner contract for live agent CLIs and test runners."""

    name: str

    def is_available(self) -> bool:
        """Return True when the underlying agent CLI can be invoked."""

    def detect_version(self) -> str | None:
        """Return detected CLI version string, or ``None`` if unavailable."""

    def run(self, request: AgentRunRequest) -> AgentRunResult:
        """Execute one trial inside ``request.workspace`` and capture real telemetry."""


def _opt_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    return None


def _opt_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        val = float(value)
        return val if val >= 0.0 else None
    return None


def _parse_json_object(raw_stdout: str) -> dict[str, Any] | None:
    text = raw_stdout.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    # Fallback: check last JSON line if extra non-JSON output preceded it.
    for line in reversed(text.splitlines()):
        candidate = line.strip()
        if candidate.startswith("{") and candidate.endswith("}"):
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    return None


def _detect_cli_version(executable: str) -> str | None:
    if not shutil.which(executable):
        return None
    try:
        proc = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = (proc.stdout or proc.stderr or "").strip()
    return out.splitlines()[0].strip() if out else None


def parse_antigravity_output(
    raw_stdout: str,
    raw_stderr: str,
    *,
    exit_code: int | None,
    wall_clock_seconds: float,
    timed_out: bool,
) -> AgentRunResult:
    """Parse ``agy --output-format json`` output without fabricating missing telemetry."""
    payload = _parse_json_object(raw_stdout)
    if payload is None:
        return AgentRunResult(
            exit_code=exit_code,
            timed_out=timed_out,
            wall_clock_seconds=round(wall_clock_seconds, 3),
            transcript_text=(raw_stdout or raw_stderr or "").strip(),
            raw_stdout=raw_stdout,
            raw_stderr=raw_stderr,
            error="Timed out" if timed_out else (None if exit_code == 0 else f"exit_code={exit_code}"),
        )

    raw_usage = payload.get("usage")
    usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
    transcript = str(payload.get("response") or "").strip()
    if not transcript and raw_stderr.strip():
        transcript = raw_stderr.strip()

    status = str(payload.get("status") or "").upper()
    err_msg: str | None = None
    if timed_out:
        err_msg = "Timed out"
    elif status and status != "SUCCESS":
        err_msg = f"agy status={status}"
    elif exit_code not in (None, 0):
        err_msg = f"exit_code={exit_code}"

    # agy does not expose USD cost -> strictly None (anti-fabrication).
    return AgentRunResult(
        exit_code=exit_code,
        timed_out=timed_out,
        wall_clock_seconds=round(wall_clock_seconds, 3),
        transcript_text=transcript,
        raw_stdout=raw_stdout,
        raw_stderr=raw_stderr,
        input_tokens=_opt_int(usage.get("input_tokens")),
        output_tokens=_opt_int(usage.get("output_tokens")),
        cached_tokens=_opt_int(usage.get("cache_read_tokens")),
        estimated_cost_usd=None,
        human_interventions=0,
        num_turns=_opt_int(payload.get("num_turns")),
        error=err_msg,
    )


class AntigravityRunner:
    """Runner for Antigravity ``agy`` CLI in print JSON mode."""

    name = "antigravity"

    def is_available(self) -> bool:
        return shutil.which("agy") is not None

    def detect_version(self) -> str | None:
        return _detect_cli_version("agy")

    def build_command(self, request: AgentRunRequest) -> list[str]:
        if request.max_turns is not None:
            raise ValueError(
                "AntigravityRunner does not support max_turns; omit --max-turns for --agent antigravity."
            )
        if request.budget_limit_usd is not None:
            raise ValueError(
                "AntigravityRunner does not support budget_limit_usd; omit --budget-limit-usd for --agent antigravity."
            )
        model_id = _validate_cli_arg_value("model_id", request.model_id)
        cmd = [
            "agy",
            "--output-format",
            "json",
            "--model",
            model_id,
            "--print-timeout",
            f"{request.timeout_seconds}s",
        ]
        if request.reasoning_effort:
            cmd.extend(["--effort", _validate_cli_arg_value("reasoning_effort", request.reasoning_effort)])

        if request.tool_permissions == "dangerously-skip-permissions":
            cmd.extend(["--mode", "auto", "--dangerously-skip-permissions"])
        elif request.tool_permissions == "accept-edits":
            cmd.extend(["--mode", "accept-edits"])
        elif request.tool_permissions == "plan":
            cmd.extend(["--mode", "plan"])
        else:
            raise ValueError(f"Unsupported tool_permissions '{request.tool_permissions}'.")

        # Attach prompt via `--print=<prompt>` so agy never misparses adjacent flags.
        cmd.append(f"--print={request.prompt}")
        return cmd

    def run(self, request: AgentRunRequest) -> AgentRunResult:
        cmd = self.build_command(request)
        start = time.monotonic()
        try:
            proc = request.execute(cmd)
            elapsed = time.monotonic() - start
            return parse_antigravity_output(
                proc.stdout or "",
                proc.stderr or "",
                exit_code=int(proc.returncode),
                wall_clock_seconds=elapsed,
                timed_out=False,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = time.monotonic() - start
            out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            return parse_antigravity_output(
                out,
                err,
                exit_code=None,
                wall_clock_seconds=elapsed,
                timed_out=True,
            )


class ClaudeCodeRunner:
    """Runner for Claude Code ``claude`` CLI in headless print JSON mode."""

    name = "claude-code"

    def is_available(self) -> bool:
        return shutil.which("claude") is not None

    def detect_version(self) -> str | None:
        return _detect_cli_version("claude")

    def build_command(self, request: AgentRunRequest) -> list[str]:
        if request.reasoning_effort is not None:
            raise ValueError(
                "ClaudeCodeRunner does not support reasoning_effort; omit --effort for --agent claude-code."
            )
        if request.budget_limit_usd is not None:
            raise ValueError(
                "ClaudeCodeRunner does not support budget_limit_usd; omit --budget-limit-usd for --agent claude-code."
            )
        model_id = _validate_cli_arg_value("model_id", request.model_id)
        cmd = [
            "claude",
            "-p",
            "--output-format",
            "json",
            "--model",
            model_id,
            "--no-session-persistence",
        ]
        if request.max_turns is not None:
            cmd.extend(["--max-turns", str(request.max_turns)])
        if request.tool_permissions == "dangerously-skip-permissions":
            cmd.append("--dangerously-skip-permissions")
        elif request.tool_permissions == "accept-edits":
            cmd.extend(["--permission-mode", "acceptEdits"])
        elif request.tool_permissions == "plan":
            cmd.extend(["--permission-mode", "plan"])
        else:
            raise ValueError(f"Unsupported tool_permissions '{request.tool_permissions}'.")
        cmd.extend(["--", request.prompt])
        return cmd

    def run(self, request: AgentRunRequest) -> AgentRunResult:
        cmd = self.build_command(request)
        start = time.monotonic()
        try:
            proc = request.execute(cmd)
            elapsed = time.monotonic() - start
            raw_out = proc.stdout or ""
            raw_err = proc.stderr or ""
            payload = _parse_json_object(raw_out)
            if payload is None:
                return AgentRunResult(
                    exit_code=int(proc.returncode),
                    timed_out=False,
                    wall_clock_seconds=round(elapsed, 3),
                    transcript_text=(raw_out or raw_err).strip(),
                    raw_stdout=raw_out,
                    raw_stderr=raw_err,
                    error=None if proc.returncode == 0 else f"exit_code={proc.returncode}",
                )
            raw_usage = payload.get("usage")
            usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
            return AgentRunResult(
                exit_code=int(proc.returncode),
                timed_out=False,
                wall_clock_seconds=round(elapsed, 3),
                transcript_text=str(payload.get("result") or payload.get("response") or "").strip(),
                raw_stdout=raw_out,
                raw_stderr=raw_err,
                input_tokens=_opt_int(usage.get("input_tokens")),
                output_tokens=_opt_int(usage.get("output_tokens")),
                cached_tokens=_opt_int(usage.get("cache_read_input_tokens")),
                estimated_cost_usd=_opt_float(payload.get("total_cost_usd")),
                human_interventions=0,
                num_turns=_opt_int(payload.get("num_turns")),
                error=None if proc.returncode == 0 else f"exit_code={proc.returncode}",
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = time.monotonic() - start
            out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            return AgentRunResult(
                exit_code=None,
                timed_out=True,
                wall_clock_seconds=round(elapsed, 3),
                transcript_text=(out or err).strip(),
                raw_stdout=out,
                raw_stderr=err,
                error="Timed out",
            )


class CommandAgentRunner:
    """Runner executing a caller-provided command template (for custom agents & integration tests)."""

    name = "custom"

    def __init__(self, command_template: str) -> None:
        if not command_template.strip():
            raise ValueError("Custom agent command template must be non-empty.")
        self.command_template = command_template

    def is_available(self) -> bool:
        return True

    def detect_version(self) -> str | None:
        return "custom"

    def run(self, request: AgentRunRequest) -> AgentRunResult:
        fd, prompt_path_str = tempfile.mkstemp(prefix="aek-eval-prompt-", suffix=".txt")
        prompt_file = Path(prompt_path_str)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(request.prompt)

            work_arg = request.isolation.workspace if request.isolation else str(request.workspace)
            prompt_arg = request.isolation.prompt if request.isolation else str(prompt_file)
            placeholders = {"{workspace}": work_arg, "{prompt_file}": prompt_arg}
            rendered_cmd = re.sub(
                r"\{(?:prompt_file|workspace)\}",
                lambda match: quote_command_arg(placeholders[match[0]]) if not request.isolation else placeholders[match[0]],
                self.command_template,
            )
            env = {
                "AEK_EVAL_WORKSPACE": work_arg,
                "AEK_EVAL_PROMPT_FILE": prompt_arg,
                "AEK_EVAL_ARM": request.arm,
                "AEK_EVAL_MODEL_ID": request.model_id,
                "AEK_EVAL_TIMEOUT": str(request.timeout_seconds),
            }

            start = time.monotonic()
            try:
                proc = request.execute(rendered_cmd, env=env, prompt=prompt_file)
                elapsed = time.monotonic() - start
                raw_out = proc.stdout or ""
                raw_err = proc.stderr or ""
                payload = _parse_json_object(raw_out)
                if payload is not None:
                    raw_usage = payload.get("usage")
                    usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
                    transcript = str(
                        payload.get("transcript")
                        or payload.get("response")
                        or payload.get("result")
                        or ""
                    ).strip()
                    return AgentRunResult(
                        exit_code=int(proc.returncode),
                        timed_out=False,
                        wall_clock_seconds=round(elapsed, 3),
                        transcript_text=transcript,
                        raw_stdout=raw_out,
                        raw_stderr=raw_err,
                        input_tokens=_opt_int(usage.get("input_tokens")),
                        output_tokens=_opt_int(usage.get("output_tokens")),
                        cached_tokens=_opt_int(usage.get("cached_tokens")),
                        estimated_cost_usd=_opt_float(usage.get("estimated_cost_usd")),
                        human_interventions=_opt_int(payload.get("human_interventions")) or 0,
                        num_turns=_opt_int(payload.get("num_turns")),
                        error=None if proc.returncode == 0 else f"exit_code={proc.returncode}",
                    )
                return AgentRunResult(
                    exit_code=int(proc.returncode),
                    timed_out=False,
                    wall_clock_seconds=round(elapsed, 3),
                    transcript_text=(raw_out or raw_err).strip(),
                    raw_stdout=raw_out,
                    raw_stderr=raw_err,
                    error=None if proc.returncode == 0 else f"exit_code={proc.returncode}",
                )
            except subprocess.TimeoutExpired as exc:
                elapsed = time.monotonic() - start
                out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                return AgentRunResult(
                    exit_code=None,
                    timed_out=True,
                    wall_clock_seconds=round(elapsed, 3),
                    transcript_text=(out or err).strip(),
                    raw_stdout=out,
                    raw_stderr=err,
                    error="Timed out",
                )
        finally:
            try:
                prompt_file.unlink()
            except OSError:
                pass


def validate_runner_controls(runner: AgentRunner, controls: Any) -> None:
    """Reject held-constant control flags that the selected runner CLI cannot enforce."""
    if isinstance(runner, AntigravityRunner):
        if getattr(controls, "max_turns", None) is not None:
            raise ValueError(
                "AntigravityRunner does not support max_turns; omit --max-turns for --agent antigravity."
            )
        if getattr(controls, "budget_limit_usd", None) is not None:
            raise ValueError(
                "AntigravityRunner does not support budget_limit_usd; omit --budget-limit-usd for --agent antigravity."
            )
    elif isinstance(runner, ClaudeCodeRunner):
        if getattr(controls, "reasoning_effort", None) is not None:
            raise ValueError(
                "ClaudeCodeRunner does not support reasoning_effort; omit --effort for --agent claude-code."
            )
        if getattr(controls, "budget_limit_usd", None) is not None:
            raise ValueError(
                "ClaudeCodeRunner does not support budget_limit_usd; omit --budget-limit-usd for --agent claude-code."
            )


def get_runner(agent_name: str, agent_cmd: str | None = None) -> AgentRunner:
    """Resolve an ``AgentRunner`` for ``agent_name``."""
    if agent_name == "antigravity":
        return AntigravityRunner()
    if agent_name == "claude-code":
        return ClaudeCodeRunner()
    if agent_name == "custom":
        if not agent_cmd:
            raise ValueError("--agent custom requires --agent-cmd <command_template>.")
        return CommandAgentRunner(agent_cmd)
    raise ValueError(
        f"Unsupported eval agent '{agent_name}'. Supported: antigravity, claude-code, custom."
    )

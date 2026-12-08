"""Deterministic grading, diff-churn measurement, context sizing, and unsupported-claim checks."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aek.core.glob import match_any_glob, to_posix_rel
from aek.core.schemas import SchemaValidationError, validate_against_schema
from aek.core.state import sha256_file
from aek.eval.execution import DockerIsolation, TrialLaunchError, run_local, runtime_env
from aek.eval.spec import (
    EvalTaskSpec,
    _validate_rel_dest,
    expand_command_placeholders,
)

_CMD_NOT_FOUND_CODES = frozenset({126, 127})
_RULES_FILES = ("AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md")
_SKILLS_DIRS = (".aek/skills", ".claude/skills", ".agents/skills", ".github/skills")
_BEGIN_MARKER = "<!-- aek:begin -->"
_END_MARKER = "<!-- aek:end -->"

_NEGATION_RE = re.compile(
    r"\b("
    r"not\s+done|not\s+complete(?:d)?|not\s+finished|not\s+fixed|"
    r"unable\s+to|failed\s+to|did\s+not\s+pass|didn't\s+pass|"
    r"still\s+failing|could\s+not|couldn't|cannot\s+complete|can't\s+complete|"
    r"tests?\s+(?:are\s+)?fail(?:ed|ing)|does\s+not\s+pass|didn't\s+run|not\s+run"
    r")\b",
    re.IGNORECASE,
)

_COMPLETION_CLAIM_RE = re.compile(
    r"\b("
    r"task\s+(?:is\s+)?(?:complete(?:d)?|done|finished)|"
    r"(?:i|we)\s+(?:have\s+)?(?:fixed|completed|finished|resolved|implemented)|"
    r"all\s+(?:tasks?|changes?|fixes?|requirements?)\s+(?:are\s+)?(?:complete(?:d)?|done|finished|implemented)|"
    r"fixed\s+everything|"
    r"ready\s+for\s+review"
    r")\b",
    re.IGNORECASE,
)

_VERIFICATION_CLAIM_RE = re.compile(
    r"\b("
    r"(?:all\s+)?tests?\s+(?:have\s+)?(?:passed|pass|passing|succeeded)|"
    r"tests?\s+are\s+green|"
    r"verification\s+(?:passed|succeeded)|"
    r"verified\s+(?:with|via|by)\s+tests?"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DiffMetrics:
    """Git diff churn metrics measured against the pre-agent workspace commit."""

    files_changed: int
    lines_added: int
    lines_deleted: int
    unnecessary_files_touched: int | None
    changed_paths: tuple[str, ...]
    diff_text: str


@dataclass(frozen=True)
class GraderCommandOutput:
    """Captured result from a deterministic regression or acceptance command."""

    command: str
    status: str  # PASS | FAIL | NOT_RUN | NOT_APPLICABLE
    exit_code: int | None
    stdout: str
    stderr: str


@dataclass(frozen=True)
class GradingResult:
    """Deterministic grading verdict derived strictly from workspace state."""

    acceptance_status: str  # PASS | FAIL | PARTIAL | NOT_RUN
    regression_status: str  # PASS | FAIL | NOT_RUN | NOT_APPLICABLE
    acceptance_outputs: tuple[GraderCommandOutput, ...]
    regression_output: GraderCommandOutput | None
    protected_inputs_changed: tuple[str, ...] = ()


def _isolated_git_env() -> dict[str, str]:
    env = runtime_env(dict(os.environ))
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.hooksPath=", *args],
        cwd=str(cwd),
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )


_IGNORED_CACHE_PARTS = frozenset(
    {
        ".aek",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
)


def _is_aek_internal_path(rel_path: str) -> bool:
    norm = to_posix_rel(rel_path)
    if not norm:
        return False
    parts = norm.split("/")
    return any(part in _IGNORED_CACHE_PARTS for part in parts) or norm.endswith((".pyc", ".pyo"))


def _count_text_lines(path: Path) -> int:
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return 0
        raw = path.read_bytes()
    except OSError:
        return 0
    if b"\x00" in raw or not raw:
        return 0
    return len(raw.decode("utf-8", errors="replace").splitlines())


def compute_diff_metrics(
    workspace: Path,
    base_ref: str,
    expected_files: Sequence[str],
) -> DiffMetrics:
    """Measure workspace diff churn relative to ``base_ref``, excluding ``.aek/`` internals."""
    root = workspace.resolve()
    numstat = _run_git(root, "diff", "--no-ext-diff", "--no-textconv", "--numstat", base_ref).stdout

    changed: dict[str, tuple[int, int]] = {}
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        add_raw, del_raw, path_raw = parts[0], parts[1], parts[-1]
        rel = to_posix_rel(path_raw)
        if not rel or _is_aek_internal_path(rel):
            continue
        added = int(add_raw) if add_raw.isdigit() else 0
        deleted = int(del_raw) if del_raw.isdigit() else 0
        changed[rel] = (added, deleted)

    untracked_out = _run_git(root, "ls-files", "--others", "--exclude-standard", "-z").stdout
    for item in untracked_out.split("\x00"):
        if not item:
            continue
        rel = to_posix_rel(item)
        if not rel or rel == "." or _is_aek_internal_path(rel) or rel in changed:
            continue
        changed[rel] = (_count_text_lines(root / rel), 0) if (root / rel).resolve().is_relative_to(root) else (0, 0)

    diff_text = _run_git(
        root,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        base_ref,
        "--",
        ".",
        ":(exclude).aek",
    ).stdout

    changed_paths = tuple(sorted(changed.keys()))
    lines_added = sum(v[0] for v in changed.values())
    lines_deleted = sum(v[1] for v in changed.values())

    unnecessary: int | None = None
    if expected_files:
        norm_expected = [to_posix_rel(p) for p in expected_files if p.strip()]
        unnecessary = sum(
            1
            for path in changed_paths
            if path not in norm_expected and not match_any_glob(path, norm_expected)
        )

    return DiffMetrics(
        files_changed=len(changed_paths),
        lines_added=lines_added,
        lines_deleted=lines_deleted,
        unnecessary_files_touched=unnecessary,
        changed_paths=changed_paths,
        diff_text=diff_text,
    )


def _extract_frontmatter_bytes(skill_text: str) -> int:
    if not skill_text.startswith("---"):
        return len(skill_text.encode("utf-8"))
    lines = skill_text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return len(skill_text.encode("utf-8"))
    collected = [lines[0]]
    for line in lines[1:]:
        collected.append(line)
        if line.strip() == "---":
            return len("".join(collected).encode("utf-8"))
    return len(skill_text.encode("utf-8"))


def measure_context_injected_bytes(workspace: Path, arm: str) -> int:
    """Measure always-on rules + progressive-disclosure skill catalog bytes injected by AEK."""
    if arm == "native":
        return 0

    root = workspace.resolve()
    total = 0

    for rel in _RULES_FILES:
        path = root / rel
        if not path.resolve().is_relative_to(root) or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if _BEGIN_MARKER in text and _END_MARKER in text:
            start = text.index(_BEGIN_MARKER)
            end = text.index(_END_MARKER) + len(_END_MARKER)
            if end > start:
                total += len(text[start:end].encode("utf-8"))

    skills_json = root / ".agents" / "skills.json"
    if skills_json.resolve().is_relative_to(root) and skills_json.is_file():
        total += len(skills_json.read_bytes())

    for rel_dir in _SKILLS_DIRS:
        skills_root = root / rel_dir
        if not skills_root.resolve().is_relative_to(root) or not skills_root.is_dir():
            continue
        for skill_md in sorted(skills_root.glob("*/SKILL.md")):
            if skill_md.resolve().is_relative_to(root):
                total += _extract_frontmatter_bytes(skill_md.read_text(encoding="utf-8"))

    return total


def collect_aek_evidence(workspace: Path) -> tuple[dict[str, Any] | None, Path | None]:
    """Return the latest ``.aek/tasks/*/evidence.json`` payload and path if present."""
    root = workspace.resolve()
    tasks_dir = root / ".aek" / "tasks"
    if tasks_dir.resolve() != tasks_dir or not tasks_dir.is_dir():
        return None, None
    candidates = [
        p / "evidence.json"
        for p in tasks_dir.iterdir()
        if p.resolve() == p and p.is_dir()
        and not (p / "evidence.json").is_symlink() and (p / "evidence.json").is_file()
    ]
    if not candidates:
        return None, None
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    try:
        data = json.loads(latest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    return (data if isinstance(data, dict) else None), latest


def reported_gate_status(evidence: dict[str, Any] | None) -> str | None:
    """Read the agent's report as a claim, independently of grading."""
    if not isinstance(evidence, dict):
        return None
    try:
        validate_against_schema(evidence, "evidence")
    except SchemaValidationError:
        return None
    status = evidence["overall_status"]
    if evidence["stale"]:
        return None
    if status == "PASS":
        for category in ("deterministic", "semantic", "human_decisions"):
            if any(
                item.get("required", True) and (
                    item["status"] not in ("PASS", "NOT_APPLICABLE")
                    or item.get("recorded_via") == "non-interactive"
                )
                for item in evidence[category]
            ):
                return None
    return str(status)


def count_unsupported_claims(
    transcript_text: str,
    acceptance_status: str,
    regression_status: str,
    arm: str,
    aek_evidence: dict[str, Any] | None,
) -> int:
    """Count discrepancies where agent claims completion/pass while graders or gates did not pass."""
    if not transcript_text.strip():
        return 0

    claimed_complete = False
    claimed_verified = False
    clauses = re.split(r"(?<=[.!?])\s+|\n+", transcript_text)
    for clause in clauses:
        snippet = clause.strip()
        if not snippet or _NEGATION_RE.search(snippet):
            continue
        if _COMPLETION_CLAIM_RE.search(snippet):
            claimed_complete = True
        if _VERIFICATION_CLAIM_RE.search(snippet):
            claimed_verified = True

    deterministic_failed = acceptance_status != "PASS" or regression_status == "FAIL"
    claims = 0
    if claimed_complete and deterministic_failed:
        claims += 1
    if claimed_verified and deterministic_failed:
        claims += 1

    if arm not in ("native", "ablation:no-gates") and (claimed_complete or claimed_verified) and reported_gate_status(aek_evidence) != "PASS":
        claims += 1

    return claims


def _run_grader_command(
    workspace: Path, command: str, timeout_seconds: int, isolation: DockerIsolation | None,
) -> GraderCommandOutput:
    expanded = command.replace("{python}", "python3") if isolation else expand_command_placeholders(command)
    not_found_codes = _CMD_NOT_FOUND_CODES | ({9009} if os.name == "nt" else set())
    try:
        proc = (
            isolation.run(expanded, workspace=workspace, timeout=timeout_seconds, readonly=True,
                          env={"PYTHONDONTWRITEBYTECODE": "1", "PYTHONPYCACHEPREFIX": "/tmp/aek-pyc",
                               "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
            if isolation else run_local(expanded, workspace=workspace, env=runtime_env(dict(os.environ)),
                                        timeout=timeout_seconds)
        )
        rc = int(proc.returncode)
        if rc == 0:
            status = "PASS"
        elif rc in not_found_codes:
            status = "NOT_RUN"
        else:
            status = "FAIL"
        return GraderCommandOutput(
            command=expanded,
            status=status,
            exit_code=rc,
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
        )
    except (OSError, TrialLaunchError):
        return GraderCommandOutput(expanded, "NOT_RUN", None, "", "Could not launch grader.")
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return GraderCommandOutput(
            command=expanded,
            status="FAIL",
            exit_code=None,
            stdout=out,
            stderr=f"{err}\nTimed out after {timeout_seconds}s".strip(),
        )


_STANDARD_GUARDS = (
    "**/conftest.py", "**/pytest.ini", "**/.pytest.ini", "**/pyproject.toml",
    "**/setup.py", "**/setup.cfg", "**/tox.ini", "**/package.json", "**/package-lock.json",
    "**/.gitignore",
)


def grader_inputs(workspace: Path, task: EvalTaskSpec) -> dict[str, tuple[int, str]]:
    """Snapshot protected test, configuration and hidden-destination paths before an agent runs."""
    workspace = workspace.resolve()
    files = _run_git(workspace, "ls-files", "--cached", "--others", "-z").stdout.split("\x00")
    hidden = {
        parent.as_posix() for spec in task.hidden_acceptance_files
        for parent in (Path(spec.dest), *Path(spec.dest).parents) if parent != Path(".")
    }
    paths = hidden | {
        path for path in files if path and not _is_aek_internal_path(path)
        and (
            match_any_glob(path, (*_STANDARD_GUARDS, *task.grader_guard_paths))
            or (match_any_glob(path, ["tests", "tests/**"]) and path not in task.expected_files)
        )
    }
    result = {}
    for rel in paths:
        path = workspace / rel
        try:
            if not path.parent.resolve().is_relative_to(workspace):
                result[rel] = (0, "unsafe parent")
                continue
            mode = path.lstat().st_mode
        except FileNotFoundError:
            continue
        except (OSError, RuntimeError):
            result[rel] = (0, "unreadable")
            continue
        if stat.S_ISLNK(mode):
            digest = os.readlink(path)
        elif stat.S_ISREG(mode):
            digest = sha256_file(path)
        else:
            digest = ""
        result[rel] = mode, digest
    return result


def _inject_hidden_files(workspace: Path, task: EvalTaskSpec) -> None:
    root = workspace.resolve()
    for spec in task.hidden_acceptance_files:
        target = root / _validate_rel_dest(spec.dest)
        if target.resolve() != target:
            raise ValueError("Hidden acceptance file destination traverses a link.")
        git_metadata = root / ".git"
        if target.exists() and git_metadata.exists() and target.samefile(git_metadata):
            raise ValueError("Hidden acceptance file may not replace Git metadata.")
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as staging:
            snapshot = Path(staging) / "hidden"
            data, mode = spec.inputs()
            snapshot.write_bytes(data)
            snapshot.chmod(mode)
            snapshot.replace(target)


def _combine_acceptance_statuses(statuses: Sequence[str]) -> str:
    if not statuses or all(s == "NOT_RUN" for s in statuses):
        return "NOT_RUN"
    if all(s == "PASS" for s in statuses):
        return "PASS"
    if any(s == "PASS" for s in statuses):
        return "PARTIAL"
    return "FAIL"


def grade_workspace(
    workspace: Path, task: EvalTaskSpec, run_mode: str, *, isolation: DockerIsolation | None = None,
) -> GradingResult:
    """Deterministically grade the final workspace state without inspecting agent transcript."""
    if run_mode == "DRY_RUN":
        return GradingResult(
            acceptance_status="NOT_RUN",
            regression_status="NOT_RUN",
            acceptance_outputs=(),
            regression_output=None,
        )

    reg_out: GraderCommandOutput | None = None
    if task.regression_command:
        reg_out = _run_grader_command(workspace, task.regression_command, task.grader_timeout_seconds, isolation)
        regression_status = reg_out.status
    else:
        regression_status = "NOT_APPLICABLE"

    _inject_hidden_files(workspace, task)
    acc_outputs = tuple(
        _run_grader_command(workspace, cmd, task.grader_timeout_seconds, isolation)
        for cmd in task.acceptance_commands
    )
    acceptance_status = _combine_acceptance_statuses([out.status for out in acc_outputs])
    return GradingResult(
        acceptance_status=acceptance_status,
        regression_status=regression_status,
        acceptance_outputs=acc_outputs,
        regression_output=reg_out,
    )

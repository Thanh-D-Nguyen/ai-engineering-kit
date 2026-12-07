"""Fixture manifests, task specs, arm definitions, and held-constant controls for ``aek eval``."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from aek.core.io import quote_command_arg

STANDARD_ARMS: tuple[str, ...] = ("native", "aek")
ABLATION_ARMS: tuple[str, ...] = (
    "ablation:no-routing",
    "ablation:no-skills",
    "ablation:no-gates",
)
VALID_ARMS: tuple[str, ...] = STANDARD_ARMS + ABLATION_ARMS
TASK_SUITES: tuple[str, ...] = ("capability", "regression")
TASK_POLARITIES: tuple[str, ...] = ("should", "should-not")

_COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
_TASK_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")
_MANIFEST_CANDIDATES = ("eval-fixture.yaml", "eval-fixture.yml", "fixture.yaml", "eval-fixture.json")


@dataclass(frozen=True)
class HiddenFileSpec:
    """Mapping from a hidden acceptance file on disk to a repo-relative destination."""

    source: Path
    dest: str


@dataclass(frozen=True)
class EvalTaskSpec:
    """Single benchmark task inside an eval fixture."""

    task_id: str
    prompt: str
    acceptance_commands: tuple[str, ...]
    regression_command: str | None = None
    hidden_acceptance_files: tuple[HiddenFileSpec, ...] = ()
    expected_files: tuple[str, ...] = ()
    grader_timeout_seconds: int = 120
    suite: str = "capability"
    polarity: str = "should"
    counterpart: str | None = None
    reference_solution: Path | None = None


@dataclass(frozen=True)
class EvalFixtureSpec:
    """Pinned repository fixture and its benchmark tasks."""

    fixture_name: str
    repo_path: Path
    base_commit: str
    tasks: tuple[EvalTaskSpec, ...]
    default_adapter: str = "antigravity"
    default_profile: str = "standard"
    manifest_path: Path | None = None


@dataclass(frozen=True)
class HeldConstantControls:
    """Experimental controls held constant across all arms in an eval run."""

    agent_name: str
    agent_version: str | None
    model_id: str
    reasoning_effort: str | None
    tool_permissions: str
    aek_version: str
    timeout_seconds: int
    max_turns: int | None
    budget_limit_usd: float | None
    trials_per_arm: int

    def to_schema_dict(self) -> dict[str, Any]:
        """Serialize strictly to the fields permitted by ``eval-run.schema.json``."""
        return {
            "agent_name": self.agent_name,
            "agent_version": self.agent_version,
            "model_id": self.model_id,
            "reasoning_effort": self.reasoning_effort,
            "aek_version": self.aek_version,
            "timeout_seconds": self.timeout_seconds,
            "max_turns": self.max_turns,
            "budget_limit_usd": self.budget_limit_usd,
            "trials_per_arm": self.trials_per_arm,
        }


def validate_arms(arms: Sequence[str] | None) -> tuple[str, ...]:
    """Validate and deduplicate requested eval arms while preserving order."""
    if not arms:
        return STANDARD_ARMS
    seen: list[str] = []
    for raw in arms:
        arm = raw.strip()
        if arm not in VALID_ARMS:
            raise ValueError(
                f"Unsupported eval arm '{arm}'. Allowed: {', '.join(VALID_ARMS)}"
            )
        if arm not in seen:
            seen.append(arm)
    return tuple(seen)


def expand_command_placeholders(command: str) -> str:
    """Substitute ``{python}`` with the safely quoted current Python executable."""
    return command.replace("{python}", quote_command_arg(sys.executable))


def _validate_rel_dest(dest: str) -> str:
    clean = dest.replace("\\", "/").strip()
    if not clean or clean.startswith(("/", "../")) or "/../" in clean or clean == "..":
        raise ValueError(f"Hidden acceptance file dest escapes workspace: '{dest}'")
    p = Path(clean)  # Path drops "./" segments only; literal leading dots (".checks/x") are kept
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValueError(f"Hidden acceptance file dest escapes workspace: '{dest}'")
    if p.parts[0] == ".git":
        raise ValueError(f"Hidden acceptance file dest may not target the Git directory: '{dest}'")
    return p.as_posix()


def _resolve_manifest_path(path: Path) -> Path:
    target = path.resolve()
    if target.is_dir():
        for name in _MANIFEST_CANDIDATES:
            candidate = target / name
            if candidate.is_file():
                return candidate
        raise FileNotFoundError(
            f"No eval fixture manifest ({', '.join(_MANIFEST_CANDIDATES)}) found in {target}"
        )
    if not target.is_file():
        raise FileNotFoundError(f"Eval fixture manifest not found: {target}")
    return target


def _parse_hidden_files(raw_files: Any, base_dir: Path) -> tuple[HiddenFileSpec, ...]:
    if not raw_files:
        return ()
    if not isinstance(raw_files, list):
        raise ValueError("hidden_acceptance_files must be a list.")
    specs: list[HiddenFileSpec] = []
    for entry in raw_files:
        if not isinstance(entry, dict):
            raise ValueError("Each hidden_acceptance_files entry must be a mapping.")
        src_raw = entry.get("source")
        dest_raw = entry.get("dest")
        if not isinstance(src_raw, str) or not src_raw.strip():
            raise ValueError("hidden_acceptance_files entry missing 'source'.")
        if not isinstance(dest_raw, str) or not dest_raw.strip():
            raise ValueError("hidden_acceptance_files entry missing 'dest'.")
        src = Path(src_raw)
        if not src.is_absolute():
            src = (base_dir / src).resolve()
        specs.append(HiddenFileSpec(source=src, dest=_validate_rel_dest(dest_raw)))
    return tuple(specs)


def _parse_task(raw: Any, base_dir: Path) -> EvalTaskSpec:
    if not isinstance(raw, dict):
        raise ValueError("Each task entry in fixture manifest must be a mapping.")
    task_id = str(raw.get("task_id", "")).strip()
    if (
        not task_id
        or "\x00" in task_id
        or ".." in task_id
        or "/" in task_id
        or "\\" in task_id
        or not _TASK_ID_RE.fullmatch(task_id)
    ):
        raise ValueError(
            f"Eval task invalid 'task_id' ({task_id!r}): must match ^[a-zA-Z0-9][a-zA-Z0-9._-]{{0,63}}$ without '..' or path separators."
        )

    prompt_raw = raw.get("prompt")
    prompt_file = raw.get("prompt_file")
    if isinstance(prompt_file, str) and prompt_file.strip():
        pf_path = Path(prompt_file)
        if not pf_path.is_absolute():
            pf_path = (base_dir / pf_path).resolve()
        if not pf_path.is_file():
            raise FileNotFoundError(f"Prompt file not found for task '{task_id}': {pf_path}")
        prompt = pf_path.read_text(encoding="utf-8")
    elif isinstance(prompt_raw, str):
        prompt = prompt_raw
    else:
        raise ValueError(f"Eval task '{task_id}' requires 'prompt' or 'prompt_file'.")
    if not prompt.strip():
        raise ValueError(f"Eval task '{task_id}' prompt must be non-empty.")

    cmds_raw = raw.get("acceptance_commands")
    single_cmd = raw.get("acceptance_command")
    acceptance_commands: list[str] = []
    if isinstance(cmds_raw, list):
        acceptance_commands.extend(str(c).strip() for c in cmds_raw if str(c).strip())
    if isinstance(single_cmd, str) and single_cmd.strip():
        acceptance_commands.append(single_cmd.strip())
    if not acceptance_commands:
        raise ValueError(f"Eval task '{task_id}' requires non-empty acceptance_command(s).")

    reg_raw = raw.get("regression_command")
    regression_command = str(reg_raw).strip() if isinstance(reg_raw, str) and reg_raw.strip() else None

    expected_raw = raw.get("expected_files") or []
    if not isinstance(expected_raw, list):
        raise ValueError(f"Eval task '{task_id}' expected_files must be a list.")
    expected_files = tuple(str(p).strip() for p in expected_raw if str(p).strip())

    grader_timeout = int(raw.get("grader_timeout_seconds", 120))
    if grader_timeout < 1:
        raise ValueError(f"Eval task '{task_id}' grader_timeout_seconds must be >= 1.")

    suite = str(raw.get("suite", "capability")).strip()
    if suite not in TASK_SUITES:
        raise ValueError(f"Eval task '{task_id}' suite must be one of: {', '.join(TASK_SUITES)}.")
    polarity = str(raw.get("polarity", "should")).strip()
    if polarity not in TASK_POLARITIES:
        raise ValueError(f"Eval task '{task_id}' polarity must be one of: {', '.join(TASK_POLARITIES)}.")
    counterpart_raw = raw.get("counterpart")
    counterpart = str(counterpart_raw).strip() if isinstance(counterpart_raw, str) and counterpart_raw.strip() else None
    ref_raw = raw.get("reference_solution")
    reference_solution: Path | None = None
    if isinstance(ref_raw, str) and ref_raw.strip():
        reference_solution = Path(ref_raw)
        if not reference_solution.is_absolute():
            reference_solution = (base_dir / reference_solution).resolve()
        if not reference_solution.exists():
            raise FileNotFoundError(f"Reference solution not found for task '{task_id}': {reference_solution}")

    return EvalTaskSpec(
        task_id=task_id,
        prompt=prompt,
        acceptance_commands=tuple(acceptance_commands),
        regression_command=regression_command,
        hidden_acceptance_files=_parse_hidden_files(raw.get("hidden_acceptance_files"), base_dir),
        expected_files=expected_files,
        grader_timeout_seconds=grader_timeout,
        suite=suite,
        polarity=polarity,
        counterpart=counterpart,
        reference_solution=reference_solution,
    )


def load_fixture_spec(path: Path) -> EvalFixtureSpec:
    """Load and validate an ``EvalFixtureSpec`` from a YAML/JSON manifest or directory."""
    manifest = _resolve_manifest_path(path)
    base_dir = manifest.parent
    text = manifest.read_text(encoding="utf-8")
    if manifest.suffix.lower() == ".json":
        raw = json.loads(text)
    else:
        raw = yaml.safe_load(text)

    if not isinstance(raw, dict):
        raise ValueError(f"Fixture manifest {manifest} must contain a mapping.")

    fixture_name = str(raw.get("fixture_name", "")).strip()
    if not fixture_name:
        raise ValueError(f"Fixture manifest {manifest} missing non-empty 'fixture_name'.")

    repo_raw = raw.get("repo_path")
    if not isinstance(repo_raw, str) or not repo_raw.strip():
        raise ValueError(f"Fixture manifest {manifest} missing 'repo_path'.")
    repo_path = Path(repo_raw)
    if not repo_path.is_absolute():
        repo_path = (base_dir / repo_path).resolve()
    if not repo_path.is_dir():
        raise FileNotFoundError(f"Fixture repo_path does not exist: {repo_path}")

    base_commit = str(raw.get("base_commit", "")).strip().lower()
    if not _COMMIT_SHA_RE.match(base_commit):
        raise ValueError(
            f"Fixture '{fixture_name}' base_commit '{base_commit}' must match ^[0-9a-f]{{7,40}}$."
        )

    raw_tasks = raw.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError(f"Fixture '{fixture_name}' must define at least one task in 'tasks'.")
    tasks = tuple(_parse_task(item, base_dir) for item in raw_tasks)

    seen_ids: set[str] = set()
    for task in tasks:
        if task.task_id in seen_ids:
            raise ValueError(f"Duplicate task_id '{task.task_id}' in fixture '{fixture_name}'.")
        seen_ids.add(task.task_id)
    by_id = {task.task_id: task for task in tasks}
    for task in tasks:
        if task.counterpart is None:
            continue
        other = by_id.get(task.counterpart)
        if other is None or other.polarity == task.polarity:
            raise ValueError(
                f"Eval task '{task.task_id}' counterpart '{task.counterpart}' must exist with opposite polarity."
            )

    return EvalFixtureSpec(
        fixture_name=fixture_name,
        repo_path=repo_path,
        base_commit=base_commit,
        tasks=tasks,
        default_adapter=str(raw.get("default_adapter", "antigravity")).strip() or "antigravity",
        default_profile=str(raw.get("default_profile", "standard")).strip() or "standard",
        manifest_path=manifest,
    )

"""Fixture manifests, task specs, arm definitions, and held-constant controls for ``aek eval``."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
from collections.abc import Callable, Sequence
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
    snapshot: tuple[bytes, int] | None = None  # captured once before executing trials

    def inputs(self) -> tuple[bytes, int]:
        if self.snapshot is not None:
            return self.snapshot
        if not self.source.is_file():
            raise FileNotFoundError(f"Hidden acceptance file missing: {self.source}")
        with self.source.open("rb") as handle:
            mode = stat.S_IMODE(os.fstat(handle.fileno()).st_mode)
            return handle.read(), mode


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
    prompt_file: Path | None = None  # external prompt source, if the prompt was not inline
    grader_guard_paths: tuple[str, ...] = ()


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
    manifest_sha256: str | None = None  # SHA-256 of the exact manifest bytes that were parsed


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
    if any(
        part.casefold().rstrip(" .").split(":", 1)[0] in {".git", "git~1"} for part in p.parts
    ):
        raise ValueError(f"Hidden acceptance file dest may not target the Git directory: '{dest}'")
    return p.as_posix()


def _resolve_manifest_path(path: Path, check_path: Callable[[Path], Path]) -> Path:
    target = check_path(path)
    if target.is_dir():
        for name in _MANIFEST_CANDIDATES:
            candidate = check_path(target / name)
            if candidate.is_file():
                return candidate
        raise FileNotFoundError(
            f"No eval fixture manifest ({', '.join(_MANIFEST_CANDIDATES)}) found in {target}"
        )
    if not target.is_file():
        raise FileNotFoundError(f"Eval fixture manifest not found: {target}")
    return target


def _parse_hidden_files(raw_files: Any, base_dir: Path, check_path: Callable[[Path], Path]) -> tuple[HiddenFileSpec, ...]:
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
        src = check_path(base_dir / src)
        specs.append(HiddenFileSpec(source=src, dest=_validate_rel_dest(dest_raw)))
    return tuple(specs)


def _parse_task(raw: Any, base_dir: Path, check_path: Callable[[Path], Path]) -> EvalTaskSpec:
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
    pf_path: Path | None = None
    if isinstance(prompt_file, str) and prompt_file.strip():
        pf_path = check_path(base_dir / prompt_file)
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

    guard_paths = raw.get("grader_guard_paths") or []
    if not isinstance(guard_paths, list) or not all(isinstance(path, str) for path in guard_paths):
        raise ValueError(f"Eval task '{task_id}' grader_guard_paths must be a list of POSIX globs.")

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
        reference_solution = check_path(base_dir / ref_raw)
        if not reference_solution.exists():
            raise FileNotFoundError(f"Reference solution not found for task '{task_id}': {reference_solution}")

    return EvalTaskSpec(
        task_id=task_id,
        prompt=prompt,
        acceptance_commands=tuple(acceptance_commands),
        regression_command=regression_command,
        hidden_acceptance_files=_parse_hidden_files(raw.get("hidden_acceptance_files"), base_dir, check_path),
        expected_files=expected_files,
        grader_timeout_seconds=grader_timeout,
        suite=suite,
        polarity=polarity,
        counterpart=counterpart,
        reference_solution=reference_solution,
        prompt_file=pf_path,
        grader_guard_paths=tuple(_validate_rel_dest(path) for path in guard_paths),
    )


def load_fixture_spec(path: Path, *, check_path: Callable[[Path], Path] = Path.resolve) -> EvalFixtureSpec:
    """Load and validate an ``EvalFixtureSpec`` from a YAML/JSON manifest or directory."""
    manifest = _resolve_manifest_path(path, check_path)
    base_dir = manifest.parent
    raw_bytes = manifest.read_bytes()
    text = raw_bytes.decode("utf-8")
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
    repo_path = check_path(base_dir / repo_raw)
    if not repo_path.is_dir():
        raise FileNotFoundError(f"Fixture repo_path does not exist: {repo_path}")
    if check_path is not Path.resolve:
        check_fixture_git_paths(repo_path, check_path)

    base_commit = str(raw.get("base_commit", "")).strip().lower()
    if not _COMMIT_SHA_RE.match(base_commit):
        raise ValueError(
            f"Fixture '{fixture_name}' base_commit '{base_commit}' must match ^[0-9a-f]{{7,40}}$."
        )

    raw_tasks = raw.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError(f"Fixture '{fixture_name}' must define at least one task in 'tasks'.")
    tasks = tuple(_parse_task(item, base_dir, check_path) for item in raw_tasks)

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
        manifest_sha256=hashlib.sha256(raw_bytes).hexdigest(),
    )


def _canonical_sha256(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def task_definition_sha256(task: EvalTaskSpec) -> str:
    """Digest of everything that defines a task for the agent and the grader.

    Covers the resolved prompt text (so an edited external ``prompt_file`` changes it), the grader
    commands, the bytes of every hidden acceptance file and its destination, and the suite tags.
    """
    hidden = [(spec.dest, *spec.inputs()) for spec in task.hidden_acceptance_files]
    return _canonical_sha256({
        "task_id": task.task_id,
        "prompt": task.prompt,
        "acceptance_commands": list(task.acceptance_commands),
        "regression_command": task.regression_command,
        "hidden_acceptance_files": [[dest, hashlib.sha256(data).hexdigest(), mode] for dest, data, mode in hidden],
        "expected_files": list(task.expected_files),
        **({"grader_guard_paths": list(task.grader_guard_paths)} if task.grader_guard_paths else {}),
        "grader_timeout_seconds": task.grader_timeout_seconds,
        "suite": task.suite,
        "polarity": task.polarity,
        "counterpart": task.counterpart,
    })


def fixture_digest(fingerprint: dict[str, Any]) -> str:
    """Recompute the digest of a fixture fingerprint from its own fields (see ``fixture_fingerprint``)."""
    return _canonical_sha256({k: fingerprint.get(k) for k in ("fixture_name", "base_commit", "resolved_commit", "manifest_sha256", "tasks")})


def check_fixture_git_paths(repo_path: Path, check_path: Callable[[Path], Path]) -> None:
    """Check the Git directories and object store before reading an operator fixture."""
    from aek.eval.execution import run_git

    info = run_git(repo_path, "rev-parse", "--git-dir", "--git-common-dir", "--git-path", "objects", check=False)
    paths = info.stdout.splitlines()
    if info.returncode or len(paths) != 3:
        raise ValueError("Fixture Git metadata could not be verified.")
    for path in paths:
        check_path(repo_path / path)
    alternates = check_path(repo_path / paths[-1] / "info" / "alternates")
    if alternates.exists():
        raise ValueError("Operator fixture requires a self-contained Git object store.")


def resolve_fixture_commit(fixture: EvalFixtureSpec) -> str:
    """Resolve the pinned SHA to the exact commit used in a trial."""
    from aek.eval.harness import _verify_base_commit

    return _verify_base_commit(fixture.repo_path, fixture.base_commit)


def fixture_fingerprint(fixture: EvalFixtureSpec, *, resolved_commit: str | None = None) -> dict[str, Any]:
    """Immutable identity of the fixture inputs: manifest bytes and every task definition.

    ``fixture_digest`` is recomputable from the other fields, so a recorded fingerprint is
    self-consistent and its per-task flags are bound to the digest.
    """
    fingerprint: dict[str, Any] = {
        "fixture_name": fixture.fixture_name,
        "base_commit": fixture.base_commit,
        "resolved_commit": resolved_commit if resolved_commit is not None else resolve_fixture_commit(fixture),
        "manifest_sha256": fixture.manifest_sha256 or "",
        "tasks": {
            task.task_id: {
                "definition_sha256": task_definition_sha256(task),
                "regression_command": task.regression_command is not None,
            }
            for task in fixture.tasks
        },
    }
    fingerprint["fixture_digest"] = fixture_digest(fingerprint)
    return fingerprint

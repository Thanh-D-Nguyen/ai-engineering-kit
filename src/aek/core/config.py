"""Canonical project configuration loading, auto-detection, and persistence."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from aek.core.io import atomic_write_text, ensure_repo_contained_path
from aek.core.policy import (
    PolicyDowngradeError,
    PolicyResolver,
    compute_policy_overrides_digest,
)
from aek.core.schemas import validate_against_schema
from aek.quality.runner import validate_check_cwd

DEFAULT_ADAPTERS = ["antigravity"]


class ConfigError(RuntimeError):
    """Raised when ``.aek/project.yaml`` is missing, unreadable, or invalid."""


@dataclass(frozen=True)
class ProjectConfig:
    """Validated canonical AEK configuration for a repository."""

    repo_root: Path
    raw: dict[str, Any]
    project_name: str
    profile: str
    effective_policy: dict[str, Any]
    sensitive_paths: list[str]
    workflows: list[str]
    skills: list[str]
    max_pointer_files: int
    ignore_paths: list[str]
    checks: list[dict[str, Any]]
    not_applicable_kinds: list[str]
    adapters: list[str]
    policy_overrides: dict[str, Any]
    check_waiver: dict[str, Any] | None
    policy_overrides_digest: str | None

    @property
    def config_path(self) -> Path:
        return self.repo_root / ".aek" / "project.yaml"


def project_config_path(repo_root: Path) -> Path:
    """Return the canonical ``.aek/project.yaml`` path."""
    return ensure_repo_contained_path(
        repo_root, repo_root.resolve() / ".aek" / "project.yaml", label=".aek/project.yaml"
    )


def load_project_config(
    repo_root: Path,
    *,
    policy_resolver: PolicyResolver | None = None,
    default_workflows: Sequence[str] | None = None,
    default_skills: Sequence[str] | None = None,
) -> ProjectConfig:
    """Load and schema-validate ``.aek/project.yaml`` from ``repo_root``."""
    root = repo_root.resolve()
    cfg_path = project_config_path(root)
    if not cfg_path.is_file():
        raise ConfigError(f"AEK is not initialized in {root} (missing {cfg_path}). Run 'aek init'.")

    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Failed to parse {cfg_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError(f"{cfg_path} must contain a YAML mapping.")

    validate_against_schema(raw, "project")

    if policy_resolver is None or default_workflows is None or default_skills is None:
        from aek.packs import get_default_pack

        pack = get_default_pack()
        if policy_resolver is None:
            policy_resolver = pack.resolve_policy
        if default_workflows is None:
            default_workflows = pack.default_workflows
        if default_skills is None:
            default_skills = pack.default_skills

    profile = str(raw["profile"])
    overrides = dict(raw.get("policy_overrides") or {})
    waiver = raw.get("check_waiver")
    try:
        effective_policy = policy_resolver(profile, overrides, check_waiver=waiver)
    except PolicyDowngradeError as exc:
        raise ConfigError(str(exc)) from exc
    overrides_digest = compute_policy_overrides_digest(overrides, waiver)

    context_cfg = raw.get("context") or {}
    checks: list[dict[str, Any]] = []
    for item in raw.get("checks", []):
        spec = dict(item)
        spec.setdefault("timeout_seconds", 120)
        spec.setdefault("required", True)
        try:
            validate_check_cwd(root, spec.get("cwd"))
        except ValueError as exc:
            raise ConfigError(f"Invalid check '{spec.get('id', '?')}': {exc}") from exc
        checks.append(spec)

    return ProjectConfig(
        repo_root=root,
        raw=raw,
        project_name=str(raw["project"]["name"]),
        profile=profile,
        effective_policy=effective_policy,
        sensitive_paths=list(raw.get("sensitive_paths", [])),
        workflows=list(raw.get("workflows", default_workflows)),
        skills=list(raw.get("skills", default_skills)),
        max_pointer_files=int(context_cfg.get("max_pointer_files", 12)),
        ignore_paths=list(context_cfg.get("ignore_paths", [])),
        checks=checks,
        not_applicable_kinds=list(raw.get("not_applicable_kinds", [])),
        adapters=list(raw.get("adapters", DEFAULT_ADAPTERS)),
        policy_overrides=overrides,
        check_waiver=waiver,
        policy_overrides_digest=overrides_digest,
    )


def _detect_python_executable(repo_root: Path) -> str:
    """Return portable relative ``.venv`` Python command if present, else ``python3`` / ``python``."""
    root = repo_root.resolve()
    if os.name == "nt":
        candidates = (
            (root / ".venv" / "Scripts" / "python.exe", r".venv\Scripts\python.exe"),
            (root / ".venv" / "bin" / "python", ".venv/bin/python"),
            (root / ".venv" / "bin" / "python3", ".venv/bin/python3"),
        )
    else:
        candidates = (
            (root / ".venv" / "bin" / "python", ".venv/bin/python"),
            (root / ".venv" / "bin" / "python3", ".venv/bin/python3"),
            (root / ".venv" / "Scripts" / "python.exe", r".venv\Scripts\python.exe"),
        )
    for candidate, rel_cmd in candidates:
        if candidate.is_file():
            return rel_cmd
    return "python" if os.name == "nt" else "python3"


def detect_project_checks(repo_root: Path) -> list[dict[str, Any]]:
    """Perform light, non-invasive auto-detection of test/lint commands."""
    root = repo_root.resolve()
    checks: list[dict[str, Any]] = []

    pyproject = root / "pyproject.toml"
    has_python = (
        pyproject.is_file()
        or (root / "setup.py").is_file()
        or (root / "pytest.ini").is_file()
    )
    if has_python:
        pyproject_text = pyproject.read_text(encoding="utf-8", errors="replace") if pyproject.is_file() else ""
        if (root / "tests").is_dir() or "pytest" in pyproject_text or (root / "pytest.ini").is_file():
            py_exe = _detect_python_executable(root)
            checks.append(
                {
                    "id": "pytest",
                    "kind": "test",
                    "command": f"{py_exe} -m pytest -q",
                    "required": True,
                }
            )
        if "[tool.ruff]" in pyproject_text or (root / "ruff.toml").is_file():
            checks.append(
                {
                    "id": "ruff",
                    "kind": "lint",
                    "command": "ruff check .",
                    "required": True,
                }
            )

    pkg_json = root / "package.json"
    if pkg_json.is_file():
        try:
            pkg_data = json.loads(pkg_json.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pkg_data = {}
        scripts = pkg_data.get("scripts") if isinstance(pkg_data, dict) else None
        if isinstance(scripts, dict):
            test_cmd = scripts.get("test")
            if isinstance(test_cmd, str) and test_cmd.strip() and "no test specified" not in test_cmd.lower():
                checks.append(
                    {
                        "id": "npm-test",
                        "kind": "test",
                        "command": "npm test",
                        "required": True,
                    }
                )
            lint_cmd = scripts.get("lint")
            if isinstance(lint_cmd, str) and lint_cmd.strip():
                checks.append(
                    {
                        "id": "npm-lint",
                        "kind": "lint",
                        "command": "npm run lint",
                        "required": True,
                    }
                )
            type_cmd = scripts.get("typecheck")
            if isinstance(type_cmd, str) and type_cmd.strip():
                checks.append(
                    {
                        "id": "npm-typecheck",
                        "kind": "typecheck",
                        "command": "npm run typecheck",
                        "required": True,
                    }
                )

    if (root / "go.mod").is_file():
        checks.append(
            {
                "id": "go-test",
                "kind": "test",
                "command": "go test ./...",
                "required": True,
            }
        )

    if (root / "Cargo.toml").is_file():
        checks.append(
            {
                "id": "cargo-test",
                "kind": "test",
                "command": "cargo test",
                "required": True,
            }
        )

    return checks


def build_default_project_config(
    repo_root: Path,
    name: str | None = None,
    profile: str = "standard",
    adapters: list[str] | None = None,
    *,
    workflows: Sequence[str] | None = None,
    skills: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Construct a schema-valid canonical ``.aek/project.yaml`` dictionary."""
    root = repo_root.resolve()
    project_name = (name or root.name or "project").strip()[:128]
    selected_adapters = list(adapters) if adapters else list(DEFAULT_ADAPTERS)
    checks = detect_project_checks(root)

    if workflows is None or skills is None:
        from aek.packs import get_default_pack

        pack = get_default_pack()
        if workflows is None:
            workflows = pack.default_workflows
        if skills is None:
            skills = pack.default_skills

    config_data: dict[str, Any] = {
        "schema_version": "1.0",
        "project": {"name": project_name},
        "profile": profile,
        "sensitive_paths": [],
        "workflows": list(workflows),
        "skills": list(skills),
        "context": {
            "max_pointer_files": 12,
            "ignore_paths": [],
        },
        "checks": checks,
        "not_applicable_kinds": [],
        "adapters": selected_adapters,
    }
    validate_against_schema(config_data, "project")
    return config_data


def write_project_config(repo_root: Path, data: dict[str, Any]) -> Path:
    """Validate and atomically write ``.aek/project.yaml``."""
    validate_against_schema(data, "project")
    cfg_path = project_config_path(repo_root)
    rendered = yaml.safe_dump(data, sort_keys=False, allow_unicode=False)
    atomic_write_text(cfg_path, rendered)
    return cfg_path


def ensure_aek_gitignore(repo_root: Path, commit_evidence: bool) -> bool:
    """Append missing ``skills/`` or ``tasks/`` entries to ``.aek/.gitignore`` without rewriting user edits."""
    gitignore_path = ensure_repo_contained_path(
        repo_root, repo_root.resolve() / ".aek" / ".gitignore", label=".aek/.gitignore"
    )
    required = ["skills/"] if commit_evidence else ["tasks/", "skills/"]

    if not gitignore_path.is_file():
        atomic_write_text(gitignore_path, "\n".join(required) + "\n")
        return True

    existing_text = gitignore_path.read_text(encoding="utf-8")
    present = {line.strip() for line in existing_text.splitlines()}
    missing = [entry for entry in required if entry not in present]
    if not missing:
        return False

    prefix = existing_text
    if prefix and not prefix.endswith("\n"):
        prefix += "\n"
    updated = prefix + "\n".join(missing) + "\n"
    atomic_write_text(gitignore_path, updated)
    return True

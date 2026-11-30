"""Engineering pack configuration validation, defaults, and loader wrappers."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from aek.core.config import ProjectConfig
from aek.core.config import (
    build_default_project_config as _base_build_default_project_config,
)
from aek.core.config import (
    load_project_config as _base_load_project_config,
)
from aek.core.config import (
    write_project_config as _base_write_project_config,
)
from aek.core.schemas import validate_against_schema
from aek.packs.engineering.profiles import resolve_effective_policy
from aek.packs.engineering.rules import engineering_rules_lines
from aek.packs.engineering.workflows import DEFAULT_SKILLS, WORKFLOW_NAMES


def validate_engineering_project_config(data: dict[str, Any]) -> None:
    """Validate ``data`` against the frozen v1 engineering ``project`` schema."""
    validate_against_schema(data, "project")


def load_project_config(repo_root: Path) -> ProjectConfig:
    """Load and validate ``.aek/project.yaml`` using engineering defaults and policy resolution."""
    cfg = _base_load_project_config(
        repo_root,
        policy_resolver=resolve_effective_policy,
        default_workflows=WORKFLOW_NAMES,
        default_skills=DEFAULT_SKILLS,
        validator=validate_engineering_project_config,
    )
    return replace(
        cfg,
        rules_lines=engineering_rules_lines(cfg.profile, cfg.project_name, cfg.skills),
    )


def build_default_project_config(
    repo_root: Path,
    name: str | None = None,
    profile: str = "standard",
    adapters: list[str] | None = None,
    *,
    workflows: Sequence[str] | None = None,
    skills: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Construct a schema-valid v1 engineering ``.aek/project.yaml`` dictionary."""
    return _base_build_default_project_config(
        repo_root,
        name=name,
        profile=profile,
        adapters=adapters,
        workflows=WORKFLOW_NAMES if workflows is None else workflows,
        skills=DEFAULT_SKILLS if skills is None else skills,
        validator=validate_engineering_project_config,
    )


def write_project_config(repo_root: Path, data: dict[str, Any]) -> Path:
    """Validate against the engineering ``project`` schema and atomically write ``.aek/project.yaml``."""
    return _base_write_project_config(
        repo_root,
        data,
        validator=validate_engineering_project_config,
    )

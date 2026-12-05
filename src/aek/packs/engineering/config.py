"""Engineering pack configuration validation, defaults, and loader wrappers."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from aek.core.config import (
    ConfigError,
    ProjectConfig,
    resolve_project_packs,
    validate_base_project_config,
    validate_pack_selection,
)
from aek.core.config import (
    build_default_project_config as _base_build_default_project_config,
)
from aek.core.config import (
    load_project_config as _base_load_project_config,
)
from aek.core.config import (
    write_project_config as _base_write_project_config,
)
from aek.core.packs import ENGINEERING_PACK_ID
from aek.core.schemas import validate_against_schema
from aek.packs.engineering.profiles import resolve_effective_policy
from aek.packs.engineering.rules import engineering_rules_lines
from aek.packs.engineering.workflows import DEFAULT_SKILLS, WORKFLOW_NAMES


def validate_engineering_project_config(data: dict[str, Any]) -> None:
    """Validate the pack selector and the remaining frozen v1 project fields."""
    if "packs" in data:
        validate_pack_selection(data["packs"])
        data = {name: value for name, value in data.items() if name != "packs"}
    validate_against_schema(data, "project")


def load_project_config(
    repo_root: Path, *, require_engineering: bool = False, for_adapters: bool = False
) -> ProjectConfig:
    """Load and validate ``.aek/project.yaml`` using engineering defaults and policy resolution."""
    engineering_enabled = True

    def validate(data: dict[str, Any]) -> None:
        nonlocal engineering_enabled
        if "packs" in data:
            validate_pack_selection(data["packs"])
            engineering_enabled = any(pack["id"] == ENGINEERING_PACK_ID for pack in data["packs"])
            if not engineering_enabled:
                if require_engineering:
                    raise ConfigError("engineering pack not enabled. Select 'aek-engineering' in packs.")
                if for_adapters:
                    validate_base_project_config(data)
                    return
            data = {name: value for name, value in data.items() if name != "packs"}
        validate_against_schema(data, "project")

    def resolve_policy(
        profile_name: str,
        policy_overrides: dict[str, Any] | None = None,
        check_waiver: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if for_adapters and not engineering_enabled:
            return dict(policy_overrides or {})
        return resolve_effective_policy(profile_name, policy_overrides, check_waiver=check_waiver)

    cfg = _base_load_project_config(
        repo_root,
        policy_resolver=resolve_policy,
        default_workflows=WORKFLOW_NAMES,
        default_skills=DEFAULT_SKILLS,
        validator=validate,
        resolve_packs=False,
    )
    if "packs" in cfg.raw:
        if not engineering_enabled:
            cfg = replace(cfg, workflows=cfg.raw.get("workflows", []), skills=cfg.raw.get("skills", []))
        return resolve_project_packs(cfg, engineering_rules=engineering_rules_lines)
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

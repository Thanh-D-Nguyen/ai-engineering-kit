"""Bundled engineering pack wrapping v1 workflows, routing, profiles, Git scope, and gates."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from aek.core.workflows import WorkflowSpec
from aek.packs.engineering.profiles import (
    BUILTIN_PROFILES,
    POLICY_PATH_ORDER,
    PolicyDowngradeError,
    load_builtin_profile,
    resolve_effective_policy,
)
from aek.packs.engineering.router import (
    PATH_ORDER,
    PATH_PHASES,
    RoutingDecision,
    RoutingInputs,
    classify_and_route,
)
from aek.packs.engineering.workflows import (
    DEFAULT_SKILLS,
    DEFAULT_WORKFLOWS,
    WORKFLOW_NAMES,
    WORKFLOWS,
    get_workflow,
    get_workflow_step,
    get_workflow_steps,
    select_workflow_skills,
)


@dataclass(frozen=True)
class EngineeringPack:
    """Internal bundled-pack descriptor for v1 engineering flows."""

    name: str = "engineering"
    workflow_names: tuple[str, ...] = WORKFLOW_NAMES
    default_workflows: tuple[str, ...] = WORKFLOW_NAMES
    default_skills: tuple[str, ...] = tuple(DEFAULT_SKILLS)
    builtin_profiles: tuple[str, ...] = BUILTIN_PROFILES
    workflows: Mapping[str, WorkflowSpec] = field(default_factory=lambda: WORKFLOWS)

    def resolve_policy(
        self,
        profile_name: str,
        policy_overrides: dict[str, Any] | None = None,
        check_waiver: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return resolve_effective_policy(profile_name, policy_overrides, check_waiver=check_waiver)


ENGINEERING_PACK = EngineeringPack()

__all__ = [
    "BUILTIN_PROFILES",
    "DEFAULT_SKILLS",
    "DEFAULT_WORKFLOWS",
    "ENGINEERING_PACK",
    "PATH_ORDER",
    "PATH_PHASES",
    "POLICY_PATH_ORDER",
    "WORKFLOWS",
    "WORKFLOW_NAMES",
    "EngineeringPack",
    "PolicyDowngradeError",
    "RoutingDecision",
    "RoutingInputs",
    "classify_and_route",
    "get_workflow",
    "get_workflow_step",
    "get_workflow_steps",
    "load_builtin_profile",
    "resolve_effective_policy",
    "select_workflow_skills",
]

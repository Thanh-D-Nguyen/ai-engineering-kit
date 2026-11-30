"""Bundled engineering pack wrapping v1 workflows, routing, profiles, Git scope, and gates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
    WORKFLOW_NAMES,
    WORKFLOWS,
    get_workflow,
    get_workflow_steps,
    select_workflow_skills,
)


@dataclass(frozen=True)
class EngineeringPack:
    """Internal bundled-pack descriptor for v1 engineering flows."""

    default_workflows: tuple[str, ...] = WORKFLOW_NAMES
    default_skills: tuple[str, ...] = DEFAULT_SKILLS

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
    "get_workflow_steps",
    "load_builtin_profile",
    "resolve_effective_policy",
    "select_workflow_skills",
]

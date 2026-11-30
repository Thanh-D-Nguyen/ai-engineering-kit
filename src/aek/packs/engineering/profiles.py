"""Built-in engineering governance profiles and raise-only policy resolution."""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from typing import Any

import yaml

from aek.core.policy import (
    PolicyDowngradeError,
    PolicySchema,
    apply_policy_overrides,
)

BUILTIN_PROFILES = ("rapid", "standard", "regulated")
POLICY_PATH_ORDER: dict[str, int] = {"FAST": 0, "STANDARD": 1, "DEEP": 2}

ENGINEERING_POLICY_SCHEMA = PolicySchema(
    ordered_enums={"min_path_for_code": POLICY_PATH_ORDER},
    upper_bounded_ints=frozenset({"fast_path_max_files"}),
    raise_only_bools=frozenset({"require_all_policy_kinds_configured", "commit_evidence"}),
    raise_only_lists=frozenset(
        {"required_check_kinds", "require_semantic_review_on", "require_human_decision_on"}
    ),
)

__all__ = [
    "BUILTIN_PROFILES",
    "ENGINEERING_POLICY_SCHEMA",
    "POLICY_PATH_ORDER",
    "PolicyDowngradeError",
    "load_builtin_profile",
    "resolve_effective_policy",
]


@lru_cache(maxsize=4)
def load_builtin_profile(name: str) -> dict[str, Any]:
    """Load a built-in governance profile YAML from ``aek.assets/profiles``."""
    if name not in BUILTIN_PROFILES:
        raise ValueError(f"Unknown profile '{name}'. Expected one of: {', '.join(BUILTIN_PROFILES)}")
    profile_ref = resources.files("aek.assets").joinpath("profiles", f"{name}.yaml")
    data = yaml.safe_load(profile_ref.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Corrupt built-in profile '{name}'")
    return data


def resolve_effective_policy(
    profile_name: str,
    policy_overrides: dict[str, Any] | None = None,
    check_waiver: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge raise-only ``policy_overrides`` onto the selected built-in profile unless waived."""
    base_policy = load_builtin_profile(profile_name)
    return apply_policy_overrides(
        base_policy,
        policy_overrides,
        schema=ENGINEERING_POLICY_SCHEMA,
        profile_label=f"Profile '{profile_name}'",
        check_waiver=check_waiver,
    )

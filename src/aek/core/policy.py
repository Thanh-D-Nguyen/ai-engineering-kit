"""Pack-agnostic declarative policy override and waiver resolution."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Protocol


class PolicyDowngradeError(ValueError):
    """Raised when ``policy_overrides`` lowers a profile policy without a ``check_waiver``."""


@dataclass(frozen=True)
class PolicySchema:
    """Schema describing raise-only merge semantics for policy override keys."""

    ordered_enums: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    upper_bounded_ints: frozenset[str] = frozenset()
    raise_only_bools: frozenset[str] = frozenset()
    raise_only_lists: frozenset[str] = frozenset()


class PolicyResolver(Protocol):
    """Callable resolving effective policy from a profile name, overrides, and waiver."""

    def __call__(
        self,
        profile_name: str,
        policy_overrides: dict[str, Any] | None = None,
        check_waiver: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


def compute_policy_overrides_digest(
    policy_overrides: dict[str, Any] | None,
    check_waiver: dict[str, Any] | None = None,
) -> str | None:
    """Return canonical SHA-256 digest of ``policy_overrides`` and ``check_waiver``, or ``None``."""
    if not policy_overrides and not check_waiver:
        return None
    payload = json.dumps(
        {
            "policy_overrides": policy_overrides or {},
            "check_waiver": check_waiver,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def valid_waived_keys(check_waiver: dict[str, Any] | None) -> set[str]:
    """Return the set of explicitly waived policy keys when ``check_waiver`` is well-formed."""
    if not isinstance(check_waiver, dict):
        return set()
    for required_field in ("decision", "rationale", "approver", "decided_at"):
        val = check_waiver.get(required_field)
        if not isinstance(val, str) or not val.strip():
            return set()
    keys = check_waiver.get("waived_keys")
    if not isinstance(keys, list) or not keys:
        return set()
    return {str(k) for k in keys}


def apply_policy_overrides(
    base_policy: Mapping[str, Any],
    policy_overrides: Mapping[str, Any] | None = None,
    *,
    schema: PolicySchema,
    profile_label: str = "profile",
    check_waiver: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge raise-only ``policy_overrides`` onto ``base_policy`` using ``schema`` unless waived."""
    effective = deepcopy(dict(base_policy))
    if not policy_overrides:
        return effective

    waived_keys = valid_waived_keys(check_waiver)
    downgrades: list[str] = []

    for key, value in policy_overrides.items():
        if key in schema.ordered_enums:
            order_map = schema.ordered_enums[key]
            base_tier = str(effective[key])
            over_tier = str(value)
            if order_map[over_tier] < order_map[base_tier]:
                if key in waived_keys:
                    effective[key] = over_tier
                else:
                    downgrades.append(f"{key} ({base_tier} -> {over_tier})")
            else:
                effective[key] = over_tier
        elif key in schema.upper_bounded_ints:
            base_max = int(effective[key])
            over_max = int(value)
            if over_max > base_max:
                if key in waived_keys:
                    effective[key] = over_max
                else:
                    downgrades.append(f"{key} ({base_max} -> {over_max})")
            else:
                effective[key] = min(base_max, over_max)
        elif key in schema.raise_only_bools:
            base_bool = bool(effective[key])
            over_bool = bool(value)
            if base_bool and not over_bool:
                if key in waived_keys:
                    effective[key] = False
                else:
                    downgrades.append(f"{key} (True -> False)")
            else:
                effective[key] = base_bool or over_bool
        elif key in schema.raise_only_lists:
            base_list = list(effective[key])
            override_list = list(value)
            base_set = set(base_list)
            override_set = set(override_list)
            if key in waived_keys:
                effective[key] = list(dict.fromkeys(override_list))
            elif base_set and override_set < base_set:
                missing = sorted(base_set - override_set)
                downgrades.append(f"{key} (drops {missing})")
            else:
                effective[key] = list(dict.fromkeys([*base_list, *override_list]))
        else:
            raise ValueError(f"Unknown policy_overrides key: '{key}'")

    if downgrades:
        raise PolicyDowngradeError(
            f"{profile_label} policy_overrides cannot downgrade without a recorded check_waiver: "
            f"{'; '.join(downgrades)}"
        )

    return effective

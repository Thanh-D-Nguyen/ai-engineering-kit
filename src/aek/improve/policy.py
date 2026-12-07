"""Improvement-loop policy: protected paths, proposal allowlist, edit budget, and gate thresholds."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

IMPROVE_DIR = Path(".aek") / "improve"
POLICY_FILE = IMPROVE_DIR / "policy.yaml"

# Never editable by a proposal, regardless of policy configuration: Base core, validators,
# approval logic, eval graders/harness, the loop itself, schemas, tests, CI, held-out data,
# and the loop's own state (policy, memory, held-out lock, decisions).
PROTECTED_GLOBS: tuple[str, ...] = (
    "src/aek/core/**",
    "src/aek/quality/**",
    "src/aek/eval/**",
    "src/aek/improve/**",
    "src/aek/adapters/**",
    "src/aek/cli.py",
    "src/aek/__init__.py",
    "src/aek/__main__.py",
    "src/aek/assets/schemas/**",
    "src/aek/packs/*/*.py",
    "**/*.py",
    "**/*.schema.json",
    "**/pack.yaml",
    "**/allowed_signers",
    "**/approvers.yaml",
    "**/*verifier*",
    "**/*grader*",
    "**/held-out/**",
    "**/heldout/**",
    "**/eval-fixture.*",
    "tests/**",
    ".github/**",
    ".aek/**",
    ".git/**",
    "pyproject.toml",
)

# Default allowlist: pack/skill/template/prompt content only.
DEFAULT_ALLOW_GLOBS: tuple[str, ...] = (
    "src/aek/assets/skills/**/*.md",
    "src/aek/packs/*/skills/**/*.md",
    "**/templates/**",
    "**/prompts/**",
)


@lru_cache(maxsize=256)
def _compile(pattern: str, ignore_case: bool) -> re.Pattern[str]:
    # Local strict matcher: unlike ``aek.core.glob`` it keeps leading dots (``.aek/**``).
    out = ["^"]
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    out.append("$")
    return re.compile("".join(out), re.IGNORECASE if ignore_case else 0)


def glob_match(rel_path: str, pattern: str, *, ignore_case: bool = False) -> bool:
    """Match a normalized POSIX repo-relative path; slash-free patterns also match the basename."""
    regex = _compile(pattern, ignore_case)
    if regex.match(rel_path):
        return True
    return "/" not in pattern and bool(regex.match(rel_path.rsplit("/", 1)[-1]))


@dataclass(frozen=True)
class EditBudget:
    """Per-proposal edit budget for one annealing round."""

    round: int
    max_files: int
    max_changed_lines: int


@dataclass(frozen=True)
class ImprovePolicy:
    """Loop thresholds. Protected globs are fixed; the allowlist can only be narrowed."""

    allow_globs: tuple[str, ...] = DEFAULT_ALLOW_GLOBS
    base_max_files: int = 3
    base_max_changed_lines: int = 120
    anneal_factor: float = 0.5
    min_max_files: int = 1
    min_max_changed_lines: int = 20
    max_component_tokens: int = 6000
    max_token_growth: int = 1500
    min_noise_floor: float = 0.05
    heldout_tolerance: float = 0.0
    pass_k: tuple[int, ...] = (1, 3)
    arm: str = "aek"
    approval_verifier: str | None = None
    protected_globs: tuple[str, ...] = field(default=PROTECTED_GLOBS)

    def is_protected(self, rel_path: str) -> bool:
        return any(glob_match(rel_path, g, ignore_case=True) for g in self.protected_globs)

    def is_allowed(self, rel_path: str) -> bool:
        if self.is_protected(rel_path):
            return False
        return any(glob_match(rel_path, g) for g in self.allow_globs)

    def budget_for_round(self, round_no: int) -> EditBudget:
        """Annealed budget: shrinks geometrically per consecutive round on the same target."""
        if round_no < 1:
            raise ValueError("round must be >= 1")
        scale = self.anneal_factor ** (round_no - 1)
        return EditBudget(
            round=round_no,
            max_files=max(self.min_max_files, math.floor(self.base_max_files * scale)),
            max_changed_lines=max(self.min_max_changed_lines, math.floor(self.base_max_changed_lines * scale)),
        )


_INT_KEYS = (
    "base_max_files", "base_max_changed_lines", "min_max_files", "min_max_changed_lines",
    "max_component_tokens", "max_token_growth",
)
_FLOAT_KEYS = ("anneal_factor", "min_noise_floor", "heldout_tolerance")


def _policy_from_mapping(raw: dict[str, Any]) -> ImprovePolicy:
    kwargs: dict[str, Any] = {}
    unknown = set(raw) - set(_INT_KEYS) - set(_FLOAT_KEYS) - {"allow_globs", "pass_k", "arm", "approval_verifier"}
    if unknown:
        raise ValueError(f"Unknown improve policy key(s): {', '.join(sorted(unknown))}")
    for key in _INT_KEYS:
        if key in raw:
            value = raw[key]
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"Improve policy '{key}' must be an integer >= 1.")
            kwargs[key] = value
    for key in _FLOAT_KEYS:
        if key in raw:
            value = raw[key]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Improve policy '{key}' must be a number >= 0.")
            kwargs[key] = float(value)
    if "anneal_factor" in kwargs and not 0 < kwargs["anneal_factor"] <= 1:
        raise ValueError("Improve policy 'anneal_factor' must be in (0, 1].")
    if "allow_globs" in raw:
        globs = raw["allow_globs"]
        if not isinstance(globs, list) or not all(isinstance(g, str) and g.strip() for g in globs):
            raise ValueError("Improve policy 'allow_globs' must be a list of non-empty strings.")
        kwargs["allow_globs"] = tuple(g.strip() for g in globs)
    if "pass_k" in raw:
        ks = raw["pass_k"]
        if not isinstance(ks, list) or not ks or not all(isinstance(k, int) and k >= 1 for k in ks):
            raise ValueError("Improve policy 'pass_k' must be a non-empty list of integers >= 1.")
        kwargs["pass_k"] = tuple(ks)
    for key in ("arm", "approval_verifier"):
        if key in raw and raw[key] is not None:
            if not isinstance(raw[key], str) or not raw[key].strip():
                raise ValueError(f"Improve policy '{key}' must be a non-empty string.")
            kwargs[key] = raw[key].strip()
    return ImprovePolicy(**kwargs)


def load_policy(repo_root: Path) -> ImprovePolicy:
    """Load ``.aek/improve/policy.yaml`` (itself a protected path) or return defaults."""
    path = repo_root / POLICY_FILE
    if not path.is_file():
        return ImprovePolicy()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{POLICY_FILE.as_posix()} must contain a mapping.")
    return _policy_from_mapping(raw)

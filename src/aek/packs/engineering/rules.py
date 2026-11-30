"""Engineering pack managed-block template and renderer for adapter rules files."""

from __future__ import annotations

from collections.abc import Sequence

from aek.adapters.base import render_agents_block as _base_render_agents_block
from aek.core.config import ProjectConfig


def engineering_rules_lines(
    profile: str,
    project_name: str,
    skills: Sequence[str],
) -> tuple[str, ...]:
    """Return the frozen v1 engineering managed-block body lines."""
    skills_str = ", ".join(skills) if skills else "none"
    return (
        f"## AEK Harness (profile: `{profile}` | project: `{project_name}`)",
        "",
        "- **Before editing:** run `aek plan --intent <feature|bugfix|reverse-engineering> --files <paths>` in parallel with reading target files (not as a separate turn); on a `FAST` route, skip loading skill docs and skip `aek status` phase bookkeeping.",
        f"- **Selected skills:** {skills_str} (load selectively on `STANDARD`/`DEEP` tasks or complex debugging; skip on simple `FAST` edits).",
        "- **Verification rule (non-negotiable):** run `aek verify` once after final edits (it executes configured test/lint checks directly — do not run a separate test command before it or `aek status` after a passing `aek verify`). `NOT_RUN`, `PARTIAL`, or `FAIL` on any required gate never counts as `PASS`.",
        "- **Resume/drift check:** run `aek status` only when resuming an existing task or inspecting scope escalations.",
    )


def render_agents_block(config: ProjectConfig, *, newline: str = "\n") -> str:
    """Render the strictly <=1.5 KB engineering AEK managed block for ``AGENTS.md``."""
    return _base_render_agents_block(
        config,
        newline=newline,
        rules_lines=engineering_rules_lines(config.profile, config.project_name, config.skills),
    )

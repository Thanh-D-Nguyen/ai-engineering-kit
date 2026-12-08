"""Adapter protocol, capability matrix, and conflict-safe ManagedFile helpers."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Protocol

from aek.core.config import ProjectConfig
from aek.core.io import (
    atomic_write_text,
    detect_line_ending,
    ensure_repo_contained_path,
    read_text_preserve_newlines,
)

BEGIN_MARKER = "<!-- aek:begin -->"
END_MARKER = "<!-- aek:end -->"
MANAGED_SKILL_MARKER = "<!-- aek:managed-skill -->"
MAX_AGENTS_BLOCK_BYTES = 1500
_SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class ConflictError(RuntimeError):
    """Raised when managed file markers or JSON configurations are malformed."""


@dataclass(frozen=True)
class PlannedFileOp:
    """Single dry-run file operation planned by an adapter."""

    path: str
    action: str  # create | update | noop | remove | stage
    details: str


@dataclass
class SyncReport:
    """Result summary produced by ``apply_sync`` or ``remove_sync``."""

    adapter: str
    changed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Diagnostic:
    """Single diagnostic entry emitted by ``doctor_check``."""

    level: str  # ok | warn | error
    component: str
    message: str


@dataclass(frozen=True)
class CapabilityMatrix:
    """Explicit adapter support and verification status declaration."""

    adapter: str
    rules: str  # supported | partial | unsupported
    skills: str
    hooks: str
    verification_status: str  # VERIFIED | UNVERIFIED
    notes: str
    workflow: str = "supported"  # shared aek plan / aek run CLI, invoked through rules
    quality_gates: str = "supported"  # shared aek verify CLI, invoked through rules


class RulesBlockRenderer(Protocol):
    """Callable rendering a delimited rules block for an adapter."""

    def __call__(self, config: ProjectConfig, *, newline: str = "\n") -> str: ...


class Adapter(Protocol):
    """Narrow Agent Adapter interface implemented by every AEK adapter."""

    name: str

    def plan_sync(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> list[PlannedFileOp]:
        """Compute planned file operations without mutating disk."""

    def apply_sync(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> SyncReport:
        """Apply adapter projections idempotently and conflict-safely."""

    def remove_sync(self, repo_root: Path) -> SyncReport:
        """Remove only AEK-managed blocks/entries without touching user content."""

    def doctor_check(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> list[Diagnostic]:
        """Inspect adapter installation, drift, and budget caps."""

    def capabilities(self) -> CapabilityMatrix:
        """Return explicit capability and verification matrix."""


def _default_rules_lines(config: ProjectConfig) -> tuple[str, ...]:
    workflows_str = ", ".join(config.workflows) if config.workflows else "none"
    skills_str = ", ".join(config.skills) if config.skills else "none"
    return (
        f"## AEK Harness (profile: `{config.profile}` | project: `{config.project_name}`)",
        "",
        f"- **Configured workflows:** {workflows_str}.",
        f"- **Selected skills:** {skills_str}.",
        "- **Verification rule (non-negotiable):** run configured verification gates before completion; `NOT_RUN`, `PARTIAL`, or `FAIL` on any required gate never counts as `PASS`.",
    )


def render_agents_block(
    config: ProjectConfig,
    *,
    newline: str = "\n",
    rules_lines: Sequence[str] | None = None,
    rules_renderer: RulesBlockRenderer | None = None,
) -> str:
    """Render the strictly <=1.5 KB AEK managed block for ``AGENTS.md``."""
    if rules_renderer is not None:
        block = rules_renderer(config, newline=newline)
    else:
        resolved_lines = (
            rules_lines
            if rules_lines is not None
            else (
                config.rules_lines
                if config.rules_lines is not None
                else _default_rules_lines(config)
            )
        )
        lines = [BEGIN_MARKER, *resolved_lines, END_MARKER]
        block = newline.join(lines)
    size = len(block.encode("utf-8"))
    if size > MAX_AGENTS_BLOCK_BYTES:
        raise ValueError(
            f"Rendered AGENTS.md AEK block is {size} bytes, exceeding {MAX_AGENTS_BLOCK_BYTES}-byte cap."
        )
    return block


def _validate_markers(text: str, file_label: str) -> tuple[int, int] | None:
    begin_count = text.count(BEGIN_MARKER)
    end_count = text.count(END_MARKER)

    if begin_count == 0 and end_count == 0:
        return None
    if begin_count != 1 or end_count != 1:
        raise ConflictError(
            f"Malformed AEK markers in {file_label}: found {begin_count} begin and {end_count} end markers."
        )
    start = text.index(BEGIN_MARKER)
    end = text.index(END_MARKER) + len(END_MARKER)
    if end <= start:
        raise ConflictError(f"Malformed AEK markers in {file_label}: end marker precedes begin marker.")
    return start, end


def merge_managed_block(existing: str | None, block: str, file_label: str = "AGENTS.md") -> tuple[str, bool]:
    """Insert or replace only the AEK delimited block, preserving all surrounding user text."""
    if existing is None:
        eol = detect_line_ending(block)
        return f"{block}{eol}", True

    eol = detect_line_ending(existing)
    rendered_block = block.replace("\r\n", "\n").replace("\n", eol)

    span = _validate_markers(existing, file_label)
    if span is None:
        if not existing.strip():
            new_text = f"{rendered_block}{eol}"
        else:
            if existing.endswith((eol + eol, "\n\n")):
                sep = ""
            elif existing.endswith((eol, "\n")):
                sep = eol
            else:
                sep = eol + eol
            new_text = f"{existing}{sep}{rendered_block}{eol}"
        return new_text, new_text != existing

    start, end = span
    new_text = f"{existing[:start]}{rendered_block}{existing[end:]}"
    if not new_text.endswith(("\r\n", "\n")):
        new_text += eol
    return new_text, new_text != existing


def remove_managed_block(existing: str, file_label: str = "AGENTS.md") -> tuple[str | None, bool]:
    """Remove only the AEK delimited block, preserving user text untouched."""
    span = _validate_markers(existing, file_label)
    if span is None:
        return existing, False

    eol = detect_line_ending(existing)
    start, end = span
    before = existing[:start].rstrip("\r\n")
    after = existing[end:].lstrip("\r\n")

    if not before and not after:
        return None, True
    if before and after:
        return f"{before}{eol}{eol}{after}", True
    if before:
        return f"{before}{eol}", True
    return after, True


def bundled_skill_text(skill_name: str) -> str | None:
    """Read a bundled ``SKILL.md`` from ``aek.assets/skills`` or return ``None`` if absent."""
    if not isinstance(skill_name, str) or not _SKILL_NAME_RE.fullmatch(skill_name):
        return None
    skill_ref = resources.files("aek.assets").joinpath("skills", skill_name, "SKILL.md")
    try:
        return skill_ref.read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError, OSError):
        return None


def _rendered_managed_skill(skill_name: str) -> str | None:
    raw = bundled_skill_text(skill_name)
    if raw is None:
        return None
    stripped = raw.rstrip("\n")
    return f"{stripped}\n\n{MANAGED_SKILL_MARKER}\n"


def _prune_empty_parents(start_dir: Path, stop_at: Path) -> None:
    cur = start_dir
    stop = stop_at.resolve()
    while cur.resolve() != stop:
        if cur.is_dir() and not any(cur.iterdir()):
            cur.rmdir()
            cur = cur.parent
        else:
            break


def plan_managed_rules_file(
    repo_root: Path,
    rel_path: str,
    config: ProjectConfig,
    *,
    rules_lines: Sequence[str] | None = None,
    rules_renderer: RulesBlockRenderer | None = None,
) -> PlannedFileOp:
    """Compute a dry-run op for a delimited AEK rules block in ``rel_path``."""
    rules_path = ensure_repo_contained_path(repo_root, rel_path, label=rel_path)
    existing = read_text_preserve_newlines(rules_path) if rules_path.is_file() else None
    eol = detect_line_ending(existing)
    block = render_agents_block(
        config,
        newline=eol,
        rules_lines=rules_lines,
        rules_renderer=rules_renderer,
    )
    _, changed = merge_managed_block(existing, block, str(rules_path))
    return PlannedFileOp(
        path=rel_path,
        action="create" if existing is None else ("update" if changed else "noop"),
        details="AEK managed block (<=1.5 KB)",
    )


def prepare_managed_rules_write(
    repo_root: Path,
    rel_path: str,
    config: ProjectConfig,
    *,
    rules_lines: Sequence[str] | None = None,
    rules_renderer: RulesBlockRenderer | None = None,
) -> tuple[Path, str, bool]:
    """Validate markers and compute merged rules file text without mutating disk."""
    rules_path = ensure_repo_contained_path(repo_root, rel_path, label=rel_path)
    existing = read_text_preserve_newlines(rules_path) if rules_path.is_file() else None
    eol = detect_line_ending(existing)
    block = render_agents_block(
        config,
        newline=eol,
        rules_lines=rules_lines,
        rules_renderer=rules_renderer,
    )
    new_text, changed = merge_managed_block(existing, block, str(rules_path))
    return rules_path, new_text, changed


def commit_managed_rules_write(
    rules_path: Path, rel_path: str, new_text: str, changed: bool, report: SyncReport
) -> None:
    """Write a prepared rules file update and record on ``report``."""
    if changed:
        atomic_write_text(rules_path, new_text)
        report.changed.append(rel_path)
    else:
        report.unchanged.append(rel_path)


def remove_managed_rules_file(repo_root: Path, rel_path: str, report: SyncReport) -> None:
    """Remove only the AEK delimited block from ``rel_path`` and prune empty parent dirs."""
    root = repo_root.resolve()
    rules_path = ensure_repo_contained_path(root, rel_path, label=rel_path)
    if not rules_path.is_file():
        return
    cleaned, changed = remove_managed_block(read_text_preserve_newlines(rules_path), str(rules_path))
    if not changed:
        return
    if cleaned is None:
        rules_path.unlink()
        report.removed.append(rel_path)
        _prune_empty_parents(rules_path.parent, root)
    else:
        atomic_write_text(rules_path, cleaned)
        report.changed.append(rel_path)


def doctor_managed_rules_file(
    repo_root: Path,
    rel_path: str,
    config: ProjectConfig,
    component_prefix: str,
    *,
    rules_lines: Sequence[str] | None = None,
    rules_renderer: RulesBlockRenderer | None = None,
) -> list[Diagnostic]:
    """Check presence, marker integrity, byte cap, and drift of ``rel_path``."""
    component = f"{component_prefix}:{rel_path}"
    try:
        rules_path = ensure_repo_contained_path(repo_root, rel_path, label=rel_path)
    except ValueError as exc:
        return [Diagnostic("error", component, str(exc))]
    if not rules_path.is_file():
        return [Diagnostic("error", component, f"{rel_path} missing; run 'aek sync'.")]

    text = read_text_preserve_newlines(rules_path)
    eol = detect_line_ending(text)
    try:
        expected_block = render_agents_block(
            config,
            newline=eol,
            rules_lines=rules_lines,
            rules_renderer=rules_renderer,
        )
        span = _validate_markers(text, str(rules_path))
    except ConflictError as exc:
        return [Diagnostic("error", component, str(exc))]

    if span is None:
        return [Diagnostic("error", component, f"Missing AEK markers in {rel_path}; run 'aek sync'.")]

    start, end = span
    actual_block = text[start:end]
    byte_len = len(actual_block.encode("utf-8"))
    if byte_len > MAX_AGENTS_BLOCK_BYTES:
        return [
            Diagnostic(
                "error",
                component,
                f"AEK block is {byte_len} bytes (> {MAX_AGENTS_BLOCK_BYTES} byte cap).",
            )
        ]
    if actual_block != expected_block:
        return [
            Diagnostic(
                "warn",
                component,
                f"AEK block in {rel_path} has drifted from .aek/project.yaml; run 'aek sync'.",
            )
        ]
    return [
        Diagnostic(
            "ok",
            component,
            f"Managed block valid ({byte_len} bytes <= {MAX_AGENTS_BLOCK_BYTES}).",
        )
    ]


def validate_staged_skills_writable(
    repo_root: Path, skills_dir_rel: str, skill_names: list[str]
) -> None:
    """Abort with ``ConflictError`` before writing if a user-owned skill collides or escapes repo."""
    root = repo_root.resolve()
    ensure_repo_contained_path(root, skills_dir_rel, label=skills_dir_rel)
    for skill_name in skill_names:
        if _rendered_managed_skill(skill_name) is None:
            continue
        rel_target = f"{skills_dir_rel}/{skill_name}/SKILL.md"
        target = ensure_repo_contained_path(root, rel_target, label=rel_target)
        if target.is_file():
            existing = target.read_text(encoding="utf-8")
            if MANAGED_SKILL_MARKER not in existing:
                raise ConflictError(
                    f"Refusing to overwrite user-owned skill at {target} "
                    f"(missing '{MANAGED_SKILL_MARKER}')."
                )


def plan_staged_skills(
    repo_root: Path, skills_dir_rel: str, skill_names: list[str]
) -> list[PlannedFileOp]:
    """Compute dry-run ops for conflict-safe skill directory projection."""
    root = repo_root.resolve()
    ensure_repo_contained_path(root, skills_dir_rel, label=skills_dir_rel)
    ops: list[PlannedFileOp] = []
    for skill_name in skill_names:
        rendered = _rendered_managed_skill(skill_name)
        if rendered is None:
            continue
        rel_target = f"{skills_dir_rel}/{skill_name}/SKILL.md"
        target = ensure_repo_contained_path(root, rel_target, label=rel_target)
        if not target.is_file():
            action = "stage"
        else:
            existing = target.read_text(encoding="utf-8")
            if MANAGED_SKILL_MARKER not in existing:
                raise ConflictError(
                    f"Refusing to overwrite user-owned skill at {target} "
                    f"(missing '{MANAGED_SKILL_MARKER}')."
                )
            action = "noop" if existing == rendered else "update"
        ops.append(
            PlannedFileOp(
                path=rel_target,
                action=action,
                details=f"AEK-managed skill projection for {skill_name}",
            )
        )
    return ops


def apply_staged_skills(
    repo_root: Path, skills_dir_rel: str, skill_names: list[str], report: SyncReport
) -> None:
    """Write selected AEK-managed skills and prune stale AEK-managed skills only."""
    import shutil

    root = repo_root.resolve()
    skills_root = ensure_repo_contained_path(root, skills_dir_rel, label=skills_dir_rel)
    validate_staged_skills_writable(root, skills_dir_rel, skill_names)

    wanted = set(skill_names)
    if skills_root.is_dir():
        for child in sorted(skills_root.iterdir()):
            skill_md = child / "SKILL.md"
            if (
                not child.is_symlink()
                and child.is_dir()
                and child.name not in wanted
                and skill_md.is_file()
                and MANAGED_SKILL_MARKER in skill_md.read_text(encoding="utf-8")
            ):
                contained_child = ensure_repo_contained_path(
                    root, child, label=f"{skills_dir_rel}/{child.name}"
                )
                shutil.rmtree(contained_child)
                report.removed.append(f"{skills_dir_rel}/{child.name}")

    for skill_name in skill_names:
        rendered = _rendered_managed_skill(skill_name)
        if rendered is None:
            continue
        rel_target = f"{skills_dir_rel}/{skill_name}/SKILL.md"
        target = ensure_repo_contained_path(root, rel_target, label=rel_target)
        if target.is_file() and target.read_text(encoding="utf-8") == rendered:
            report.unchanged.append(rel_target)
        else:
            atomic_write_text(target, rendered)
            report.changed.append(rel_target)


def remove_staged_skills(repo_root: Path, skills_dir_rel: str, report: SyncReport) -> None:
    """Remove only AEK-managed skill directories inside ``skills_dir_rel``."""
    import shutil

    root = repo_root.resolve()
    skills_root = ensure_repo_contained_path(root, skills_dir_rel, label=skills_dir_rel)
    if not skills_root.is_dir():
        return
    for child in sorted(skills_root.iterdir()):
        skill_md = child / "SKILL.md"
        if (
            not child.is_symlink()
            and child.is_dir()
            and skill_md.is_file()
            and MANAGED_SKILL_MARKER in skill_md.read_text(encoding="utf-8")
        ):
            contained_child = ensure_repo_contained_path(
                root, child, label=f"{skills_dir_rel}/{child.name}"
            )
            shutil.rmtree(contained_child)
            report.removed.append(f"{skills_dir_rel}/{child.name}")
    _prune_empty_parents(skills_root, root)


def doctor_staged_skills(
    repo_root: Path,
    skills_dir_rel: str,
    skill_names: list[str],
    component_prefix: str,
    *,
    live_verified: bool,
    agent_label: str,
) -> list[Diagnostic]:
    """Inspect projected skill files in ``skills_dir_rel`` and surface UNVERIFIED status honestly."""
    root = repo_root.resolve()
    diags: list[Diagnostic] = []
    try:
        ensure_repo_contained_path(root, skills_dir_rel, label=skills_dir_rel)
    except ValueError as exc:
        return [Diagnostic("error", f"{component_prefix}:skills", str(exc))]

    for skill_name in skill_names:
        comp = f"{component_prefix}:skill:{skill_name}"
        rel_target = f"{skills_dir_rel}/{skill_name}/SKILL.md"
        try:
            skill_md = ensure_repo_contained_path(root, rel_target, label=rel_target)
        except ValueError as exc:
            diags.append(Diagnostic("error", comp, str(exc)))
            continue
        if not skill_md.is_file():
            diags.append(
                Diagnostic("error", comp, f"Missing projected skill at {skill_md}; run 'aek sync'.")
            )
            continue
        content = skill_md.read_text(encoding="utf-8")
        if f"name: {skill_name}" not in content:
            diags.append(
                Diagnostic("error", comp, f"Skill frontmatter missing 'name: {skill_name}' in {skill_md}.")
            )
        elif live_verified:
            diags.append(Diagnostic("ok", comp, f"Projected at {skill_md}."))
        else:
            diags.append(
                Diagnostic(
                    "warn",
                    comp,
                    f"Projected at {skill_md} (adapter UNVERIFIED in live {agent_label}).",
                )
            )
    return diags

"""Antigravity primary adapter: delimited AGENTS.md block + workspace-local .aek/skills staging."""

from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from aek.adapters.base import (
    CapabilityMatrix,
    ConflictError,
    Diagnostic,
    PlannedFileOp,
    RulesBlockRenderer,
    SyncReport,
    bundled_skill_text,
    commit_managed_rules_write,
    doctor_managed_rules_file,
    plan_managed_rules_file,
    prepare_managed_rules_write,
    remove_managed_rules_file,
)
from aek.core.config import ProjectConfig, ensure_aek_gitignore
from aek.core.io import (
    atomic_write_text,
    detect_line_ending,
    ensure_repo_contained_path,
    read_text_preserve_newlines,
)

SKILLS_ENTRY_PATH = ".aek/skills"
SKILLS_LIVE_VERIFIED: bool = True


def workspace_skills_dir(repo_root: Path) -> Path:
    """Return gitignored workspace-local AEK skills staging directory (``.aek/skills``)."""
    return ensure_repo_contained_path(
        repo_root, repo_root.resolve() / ".aek" / "skills", label=".aek/skills"
    )


def _parse_skills_json(skills_json_path: Path) -> dict[str, Any]:
    try:
        data = json.loads(skills_json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConflictError(f"Invalid JSON in {skills_json_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConflictError(f"{skills_json_path} must contain a JSON object.")
    if "entries" in data and not isinstance(data["entries"], list):
        raise ConflictError(f"{skills_json_path} field 'entries' must be a JSON array.")
    return data


def _merge_skills_json(existing_text: str | None, skill_names: list[str], label: str) -> tuple[str, bool]:
    if existing_text is None:
        data: dict[str, Any] = {}
    else:
        try:
            data = json.loads(existing_text)
        except json.JSONDecodeError as exc:
            raise ConflictError(f"Invalid JSON in {label}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConflictError(f"{label} must contain a JSON object.")

    entries = list(data.get("entries", [])) if "entries" in data else []
    if not isinstance(data.get("entries", []), list):
        raise ConflictError(f"{label} field 'entries' must be a JSON array.")

    aek_entry: dict[str, Any] = {
        "path": SKILLS_ENTRY_PATH,
        "include_only": list(skill_names),
    }

    new_entries: list[Any] = []
    replaced = False
    for entry in entries:
        if isinstance(entry, dict) and entry.get("path") == SKILLS_ENTRY_PATH:
            if not replaced:
                new_entries.append(aek_entry)
                replaced = True
        else:
            new_entries.append(entry)
    if not replaced:
        new_entries.append(aek_entry)

    data["entries"] = new_entries
    eol = detect_line_ending(existing_text)
    rendered = (json.dumps(data, indent=2) + "\n").replace("\n", eol)
    changed = existing_text != rendered
    return rendered, changed


def _remove_skills_json_entry(existing_text: str, label: str) -> tuple[str | None, bool]:
    try:
        data = json.loads(existing_text)
    except json.JSONDecodeError as exc:
        raise ConflictError(f"Invalid JSON in {label}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConflictError(f"{label} must contain a JSON object.")

    entries = data.get("entries")
    if not isinstance(entries, list):
        return existing_text, False

    filtered = [
        entry
        for entry in entries
        if not (isinstance(entry, dict) and entry.get("path") == SKILLS_ENTRY_PATH)
    ]
    if len(filtered) == len(entries):
        return existing_text, False

    if filtered:
        data["entries"] = filtered
    else:
        data.pop("entries", None)

    if not data:
        return None, True
    eol = detect_line_ending(existing_text)
    return (json.dumps(data, indent=2) + "\n").replace("\n", eol), True


class AntigravityAdapter:
    """Antigravity adapter managing AGENTS.md, .agents/skills.json, and gitignored .aek/skills."""

    name = "antigravity"

    def capabilities(self) -> CapabilityMatrix:
        if SKILLS_LIVE_VERIFIED:
            return CapabilityMatrix(
                adapter=self.name,
                rules="supported",
                skills="supported",
                hooks="unsupported",
                verification_status="VERIFIED",
                notes=(
                    "AGENTS.md rules block and workspace-local gitignored .aek/skills "
                    "(via .agents/skills.json with include_only) verified in live agy."
                ),
            )
        return CapabilityMatrix(
            adapter=self.name,
            rules="supported",
            skills="partial",
            hooks="unsupported",
            verification_status="UNVERIFIED",
            notes=(
                "AGENTS.md rules block live-verified in agy; workspace-local gitignored "
                ".aek/skills staging is configured per ADR-0005 but UNVERIFIED in live agy."
            ),
        )

    def plan_sync(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> list[PlannedFileOp]:
        root = repo_root.resolve()
        ops: list[PlannedFileOp] = []

        # 1. AGENTS.md block
        ops.append(
            plan_managed_rules_file(
                root,
                "AGENTS.md",
                config,
                rules_lines=rules_lines,
                rules_renderer=rules_renderer,
            )
        )

        # 2. .agents/skills.json
        skills_json_path = ensure_repo_contained_path(
            root, ".agents/skills.json", label=".agents/skills.json"
        )
        existing_skills_json = (
            read_text_preserve_newlines(skills_json_path) if skills_json_path.is_file() else None
        )
        _, skills_changed = _merge_skills_json(existing_skills_json, config.skills, str(skills_json_path))
        ops.append(
            PlannedFileOp(
                path=".agents/skills.json",
                action="create" if existing_skills_json is None else ("update" if skills_changed else "noop"),
                details=f"Zero-copy entry pointing to {SKILLS_ENTRY_PATH} with include_only={config.skills}",
            )
        )

        # 3. .aek/skills/<name>/SKILL.md (gitignored workspace-local)
        stage_root = workspace_skills_dir(root)
        wanted = set(config.skills)
        if stage_root.is_dir():
            for child in sorted(stage_root.iterdir()):
                if child.name not in wanted:
                    ops.append(
                        PlannedFileOp(
                            path=f".aek/skills/{child.name}",
                            action="remove",
                            details=f"Prune removed skill '{child.name}' from .aek/skills",
                        )
                    )
        for skill_name in config.skills:
            body = bundled_skill_text(skill_name)
            if body is None:
                continue
            rel_target = f".aek/skills/{skill_name}/SKILL.md"
            target = ensure_repo_contained_path(root, rel_target, label=rel_target)
            action = "noop"
            if not target.is_file():
                action = "stage"
            elif target.read_text(encoding="utf-8") != body:
                action = "update"
            ops.append(
                PlannedFileOp(
                    path=rel_target,
                    action=action,
                    details=f"Gitignored workspace-local skill staging for {skill_name}",
                )
            )

        return ops

    def apply_sync(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> SyncReport:
        root = repo_root.resolve()
        report = SyncReport(adapter=self.name)

        # Validate all target paths and existing markers/JSON before writing anything
        agents_path, new_agents, agents_changed = prepare_managed_rules_write(
            root,
            "AGENTS.md",
            config,
            rules_lines=rules_lines,
            rules_renderer=rules_renderer,
        )

        skills_json_path = ensure_repo_contained_path(
            root, ".agents/skills.json", label=".agents/skills.json"
        )
        existing_skills_json = (
            read_text_preserve_newlines(skills_json_path) if skills_json_path.is_file() else None
        )
        new_skills_json, skills_changed = _merge_skills_json(
            existing_skills_json, config.skills, str(skills_json_path)
        )
        ensure_repo_contained_path(root, ".aek/.gitignore", label=".aek/.gitignore")
        stage_root = workspace_skills_dir(root)

        staged_targets: list[tuple[str, Path, str]] = []
        for skill_name in config.skills:
            body = bundled_skill_text(skill_name)
            if body is None:
                continue
            rel_target = f".aek/skills/{skill_name}/SKILL.md"
            target = ensure_repo_contained_path(root, rel_target, label=rel_target)
            staged_targets.append((rel_target, target, body))

        wanted = set(config.skills)
        prune_entries: list[tuple[str, Path, bool]] = []
        if stage_root.is_dir():
            for child in sorted(stage_root.iterdir()):
                if child.name not in wanted:
                    rel_child = f".aek/skills/{child.name}"
                    if child.is_symlink():
                        prune_entries.append((rel_child, child, True))
                    else:
                        contained_child = ensure_repo_contained_path(root, child, label=rel_child)
                        prune_entries.append((rel_child, contained_child, False))

        commit_managed_rules_write(agents_path, "AGENTS.md", new_agents, agents_changed, report)

        if skills_changed:
            atomic_write_text(skills_json_path, new_skills_json)
            report.changed.append(".agents/skills.json")
        else:
            report.unchanged.append(".agents/skills.json")

        ensure_aek_gitignore(root, bool(config.effective_policy.get("commit_evidence", False)))
        for rel_child, child_path, is_link in prune_entries:
            if is_link or not child_path.is_dir():
                child_path.unlink()
            else:
                shutil.rmtree(child_path)
            report.removed.append(rel_child)

        for rel_target, target, body in staged_targets:
            if target.is_file() and target.read_text(encoding="utf-8") == body:
                report.unchanged.append(rel_target)
            else:
                atomic_write_text(target, body)
                report.changed.append(rel_target)

        return report

    def remove_sync(self, repo_root: Path) -> SyncReport:
        root = repo_root.resolve()
        report = SyncReport(adapter=self.name)

        remove_managed_rules_file(root, "AGENTS.md", report)

        skills_json_path = ensure_repo_contained_path(
            root, ".agents/skills.json", label=".agents/skills.json"
        )
        if skills_json_path.is_file():
            cleaned_json, changed = _remove_skills_json_entry(
                read_text_preserve_newlines(skills_json_path), str(skills_json_path)
            )
            if changed:
                if cleaned_json is None:
                    skills_json_path.unlink()
                    report.removed.append(".agents/skills.json")
                    agents_dir = ensure_repo_contained_path(root, ".agents", label=".agents")
                    if agents_dir.is_dir() and not any(agents_dir.iterdir()):
                        agents_dir.rmdir()
                else:
                    atomic_write_text(skills_json_path, cleaned_json)
                    report.changed.append(".agents/skills.json")

        stage_root = workspace_skills_dir(root)
        if stage_root.is_dir():
            shutil.rmtree(stage_root)
            report.removed.append(".aek/skills")

        return report

    def doctor_check(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> list[Diagnostic]:
        root = repo_root.resolve()
        diags: list[Diagnostic] = []

        # 1. Check AGENTS.md
        diags.extend(
            doctor_managed_rules_file(
                root,
                "AGENTS.md",
                config,
                "antigravity",
                rules_lines=rules_lines,
                rules_renderer=rules_renderer,
            )
        )

        # 2. Check .agents/skills.json
        try:
            skills_json_path = ensure_repo_contained_path(
                root, ".agents/skills.json", label=".agents/skills.json"
            )
        except ValueError as exc:
            diags.append(Diagnostic("error", "antigravity:skills.json", str(exc)))
            skills_json_path = None
        if skills_json_path is not None and not skills_json_path.is_file():
            diags.append(Diagnostic("error", "antigravity:skills.json", ".agents/skills.json missing; run 'aek sync'."))
        elif skills_json_path is not None:
            try:
                data = _parse_skills_json(skills_json_path)
                matching = [
                    e
                    for e in data.get("entries", [])
                    if isinstance(e, dict) and e.get("path") == SKILLS_ENTRY_PATH
                ]
                if not matching:
                    diags.append(
                        Diagnostic(
                            "error",
                            "antigravity:skills.json",
                            f"Missing entry for '{SKILLS_ENTRY_PATH}' in .agents/skills.json; run 'aek sync'.",
                        )
                    )
                elif matching[0].get("include_only") != list(config.skills):
                    diags.append(
                        Diagnostic(
                            "warn",
                            "antigravity:skills.json",
                            f"include_only={matching[0].get('include_only')} differs from configured skills={config.skills}; run 'aek sync'.",
                        )
                    )
                elif SKILLS_LIVE_VERIFIED:
                    diags.append(
                        Diagnostic(
                            "ok",
                            "antigravity:skills.json",
                            f"Workspace-local entry '{SKILLS_ENTRY_PATH}' valid with include_only={config.skills}.",
                        )
                    )
                else:
                    diags.append(
                        Diagnostic(
                            "warn",
                            "antigravity:skills.json",
                            f"Workspace-local entry '{SKILLS_ENTRY_PATH}' configured, but skills UNVERIFIED in agy.",
                        )
                    )
            except ConflictError as exc:
                diags.append(Diagnostic("error", "antigravity:skills.json", str(exc)))

        # 3. Check .aek/.gitignore ignores skills/
        gitignore_path = root / ".aek" / ".gitignore"
        gitignore_lines = (
            [ln.strip() for ln in gitignore_path.read_text(encoding="utf-8").splitlines()]
            if gitignore_path.is_file()
            else []
        )
        if "skills/" not in gitignore_lines:
            diags.append(
                Diagnostic(
                    "warn",
                    "antigravity:gitignore",
                    ".aek/.gitignore missing 'skills/'; run 'aek sync'.",
                )
            )

        # 4. Check gitignored workspace-local .aek/skills
        stage_root = workspace_skills_dir(root)
        for skill_name in config.skills:
            skill_md = stage_root / skill_name / "SKILL.md"
            if not skill_md.is_file():
                diags.append(
                    Diagnostic(
                        "error",
                        f"antigravity:skill:{skill_name}",
                        f"Missing staged skill at {skill_md}; run 'aek sync'.",
                    )
                )
                continue
            content = skill_md.read_text(encoding="utf-8")
            if f"name: {skill_name}" not in content:
                diags.append(
                    Diagnostic(
                        "error",
                        f"antigravity:skill:{skill_name}",
                        f"Skill frontmatter missing 'name: {skill_name}' in {skill_md}.",
                    )
                )
            elif SKILLS_LIVE_VERIFIED:
                diags.append(Diagnostic("ok", f"antigravity:skill:{skill_name}", f"Staged at {skill_md}."))
            else:
                diags.append(
                    Diagnostic(
                        "warn",
                        f"antigravity:skill:{skill_name}",
                        f"Staged at {skill_md} (skills UNVERIFIED in agy).",
                    )
                )

        return diags

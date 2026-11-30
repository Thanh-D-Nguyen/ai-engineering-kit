"""GitHub Copilot adapter: .github/copilot-instructions.md + .github/skills/<name>/SKILL.md."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from aek.adapters.base import (
    CapabilityMatrix,
    Diagnostic,
    PlannedFileOp,
    RulesBlockRenderer,
    SyncReport,
    apply_staged_skills,
    commit_managed_rules_write,
    doctor_managed_rules_file,
    doctor_staged_skills,
    plan_managed_rules_file,
    plan_staged_skills,
    prepare_managed_rules_write,
    remove_managed_rules_file,
    remove_staged_skills,
    validate_staged_skills_writable,
)
from aek.core.config import ProjectConfig

COPILOT_RULES_PATH = ".github/copilot-instructions.md"
COPILOT_SKILLS_DIR = ".github/skills"
COPILOT_LIVE_VERIFIED: bool = False
COPILOT_UNVERIFIED_REASON: str = (
    "GitHub Copilot CLI/agent not installed in this environment (no 'copilot' binary or gh extension)."
)


class CopilotAdapter:
    """GitHub Copilot adapter managing .github/copilot-instructions.md and .github/skills."""

    name = "copilot"

    def capabilities(self) -> CapabilityMatrix:
        if COPILOT_LIVE_VERIFIED:
            return CapabilityMatrix(
                adapter=self.name,
                rules="supported",
                skills="supported",
                hooks="unsupported",
                verification_status="VERIFIED",
                notes=".github/copilot-instructions.md and .github/skills verified live.",
            )
        return CapabilityMatrix(
            adapter=self.name,
            rules="supported",
            skills="supported",
            hooks="unsupported",
            verification_status="UNVERIFIED",
            notes=f"UNVERIFIED: {COPILOT_UNVERIFIED_REASON}",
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
        ops = [
            plan_managed_rules_file(
                root,
                COPILOT_RULES_PATH,
                config,
                rules_lines=rules_lines,
                rules_renderer=rules_renderer,
            )
        ]
        ops.extend(plan_staged_skills(root, COPILOT_SKILLS_DIR, config.skills))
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
        rules_path, new_text, changed = prepare_managed_rules_write(
            root,
            COPILOT_RULES_PATH,
            config,
            rules_lines=rules_lines,
            rules_renderer=rules_renderer,
        )
        validate_staged_skills_writable(root, COPILOT_SKILLS_DIR, config.skills)
        commit_managed_rules_write(rules_path, COPILOT_RULES_PATH, new_text, changed, report)
        apply_staged_skills(root, COPILOT_SKILLS_DIR, config.skills, report)
        return report

    def remove_sync(self, repo_root: Path) -> SyncReport:
        root = repo_root.resolve()
        report = SyncReport(adapter=self.name)
        remove_managed_rules_file(root, COPILOT_RULES_PATH, report)
        remove_staged_skills(root, COPILOT_SKILLS_DIR, report)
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
        diags = doctor_managed_rules_file(
            root,
            COPILOT_RULES_PATH,
            config,
            self.name,
            rules_lines=rules_lines,
            rules_renderer=rules_renderer,
        )
        diags.extend(
            doctor_staged_skills(
                root,
                COPILOT_SKILLS_DIR,
                config.skills,
                self.name,
                live_verified=COPILOT_LIVE_VERIFIED,
                agent_label="copilot",
            )
        )
        if not COPILOT_LIVE_VERIFIED:
            diags.append(
                Diagnostic(
                    "warn",
                    f"{self.name}:verification",
                    f"Copilot adapter is UNVERIFIED ({COPILOT_UNVERIFIED_REASON}).",
                )
            )
        return diags

"""Generic AGENTS.md-only fallback adapter."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from aek.adapters.base import (
    CapabilityMatrix,
    Diagnostic,
    PlannedFileOp,
    RulesBlockRenderer,
    SyncReport,
    commit_managed_rules_write,
    doctor_managed_rules_file,
    plan_managed_rules_file,
    prepare_managed_rules_write,
    remove_managed_rules_file,
)
from aek.core.config import ProjectConfig


class GenericAdapter:
    """Minimal vendor-neutral adapter managing only the delimited AGENTS.md block."""

    name = "generic"

    def capabilities(self) -> CapabilityMatrix:
        return CapabilityMatrix(
            adapter=self.name,
            rules="supported",
            skills="unsupported",
            hooks="unsupported",
            verification_status="UNVERIFIED",
            notes="Generic AGENTS.md block projection only (UNVERIFIED); skill discovery depends on target agent.",
        )

    def plan_sync(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> list[PlannedFileOp]:
        return [
            plan_managed_rules_file(
                repo_root,
                "AGENTS.md",
                config,
                rules_lines=rules_lines,
                rules_renderer=rules_renderer,
            )
        ]

    def apply_sync(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> SyncReport:
        report = SyncReport(adapter=self.name)
        rules_path, new_text, changed = prepare_managed_rules_write(
            repo_root,
            "AGENTS.md",
            config,
            rules_lines=rules_lines,
            rules_renderer=rules_renderer,
        )
        commit_managed_rules_write(rules_path, "AGENTS.md", new_text, changed, report)
        return report

    def remove_sync(self, repo_root: Path) -> SyncReport:
        report = SyncReport(adapter=self.name)
        remove_managed_rules_file(repo_root, "AGENTS.md", report)
        return report

    def doctor_check(
        self,
        config: ProjectConfig,
        repo_root: Path,
        *,
        rules_lines: Sequence[str] | None = None,
        rules_renderer: RulesBlockRenderer | None = None,
    ) -> list[Diagnostic]:
        diags = doctor_managed_rules_file(
            repo_root,
            "AGENTS.md",
            config,
            "generic",
            rules_lines=rules_lines,
            rules_renderer=rules_renderer,
        )
        diags.append(
            Diagnostic(
                "warn",
                "generic:verification",
                "Generic adapter is UNVERIFIED (rules-only fallback; skills unsupported).",
            )
        )
        return diags

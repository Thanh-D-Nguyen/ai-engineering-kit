"""Bundled engineering workflows (feature, bugfix, reverse-engineering) and skill selection."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aek.core.workflows import (
    StepSpec,
    WorkflowSpec,
    lookup_workflow,
    lookup_workflow_step,
    select_skills_for_workflow,
)
from aek.core.workflows import (
    summarize_workflow_progress as _base_summarize_workflow_progress,
)


@dataclass(frozen=True)
class EngineeringWorkflowSpec:
    """Engineering multi-tier workflow specification keyed by route path."""

    name: str
    primary_skill: str
    semantic_criterion: str
    paths: dict[str, tuple[StepSpec, ...]]

    def for_path(self, path: str) -> WorkflowSpec:
        """Materialize an ordered ``WorkflowSpec`` for route tier ``path``."""
        steps = self.paths.get(path)
        if steps is None:
            raise ValueError(f"Unsupported route path '{path}' for workflow '{self.name}'.")
        return WorkflowSpec(name=self.name, steps=steps, primary_skill=self.primary_skill)


WORKFLOW_NAMES: tuple[str, ...] = ("feature", "bugfix", "reverse-engineering")
DEFAULT_WORKFLOWS: list[str] = list(WORKFLOW_NAMES)
DEFAULT_SKILLS: list[str] = [
    "aek-feature",
    "aek-bugfix",
    "aek-reverse-engineering",
    "aek-systematic-debugging",
    "aek-verification-before-completion",
]

WORKFLOWS: dict[str, EngineeringWorkflowSpec] = {
    "feature": EngineeringWorkflowSpec(
        name="feature",
        primary_skill="aek-feature",
        semantic_criterion=(
            "Verify feature requirements, boundary contracts, edge cases, and test coverage "
            "against directly inspected modified files."
        ),
        paths={
            "FAST": (
                StepSpec(
                    id="inspect",
                    objective="Inspect target files and nearest tests without widening scope.",
                    required_evidence=("target_files_inspected",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="modify",
                    objective="Implement minimal scoped feature change and update/add tests.",
                    required_evidence=("scoped_diff_and_tests_updated",),
                    skills=("aek-feature",),
                ),
                StepSpec(
                    id="verify",
                    objective="Run deterministic checks and complete required quality gates.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-feature", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
            "STANDARD": (
                StepSpec(
                    id="understand",
                    objective="Understand existing interfaces, callers, and test coverage.",
                    required_evidence=("interfaces_and_callers_mapped",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="analyze",
                    objective="Analyze edge cases, contract changes, and impact radius.",
                    required_evidence=("impact_and_edge_cases_noted",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="plan",
                    objective="Define minimal incremental implementation and test plan.",
                    required_evidence=("implementation_plan_defined",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="implement",
                    objective="Implement feature incrementally alongside unit/integration tests.",
                    required_evidence=("feature_and_tests_implemented",),
                    skills=("aek-feature",),
                ),
                StepSpec(
                    id="verify",
                    objective="Verify deterministic checks, semantic alignment, and human approvals.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-feature", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
            "DEEP": (
                StepSpec(
                    id="discover",
                    objective="Discover affected modules, ownership boundaries, and sensitive paths.",
                    required_evidence=("module_and_risk_inventory",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="research",
                    objective="Verify external/internal contracts, schemas, and compatibility constraints.",
                    required_evidence=("contracts_and_constraints_verified",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="analyze",
                    objective="Analyze cross-boundary failure modes, security impact, and migration needs.",
                    required_evidence=("risk_and_failure_mode_analysis",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="design",
                    objective="Design modular solution preserving invariants and reversibility.",
                    required_evidence=("design_boundaries_documented",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="assess",
                    objective="Assess residual risks and surface required human decisions early.",
                    required_evidence=("risk_and_approval_readiness_checked",),
                    skills=("aek-feature",),
                    read_only=True,
                ),
                StepSpec(
                    id="implement",
                    objective="Implement changes incrementally with tests and schema/contract checks.",
                    required_evidence=("feature_and_tests_implemented",),
                    skills=("aek-feature",),
                ),
                StepSpec(
                    id="validate",
                    objective="Validate all deterministic, semantic, and human gates before completion.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-feature", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
        },
    ),
    "bugfix": EngineeringWorkflowSpec(
        name="bugfix",
        primary_skill="aek-bugfix",
        semantic_criterion=(
            "Verify root-cause isolation, absence of symptom masking, regression test coverage, "
            "and sibling-caller safety against inspected code."
        ),
        paths={
            "FAST": (
                StepSpec(
                    id="inspect",
                    objective="Reproduce failure locally and isolate exact fault line and sibling test.",
                    required_evidence=("failing_reproduction_captured", "root_cause_located"),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                    read_only=True,
                ),
                StepSpec(
                    id="modify",
                    objective="Apply minimal root-cause fix and add/update failing-then-passing regression test.",
                    required_evidence=("minimal_root_cause_fix", "regression_test_added"),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                ),
                StepSpec(
                    id="verify",
                    objective="Run fresh post-edit verification confirming failure now passes without regressions.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-bugfix", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
            "STANDARD": (
                StepSpec(
                    id="understand",
                    objective="Capture consistent reproduction trace and affected module scope.",
                    required_evidence=("reproduction_command_and_trace",),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                    read_only=True,
                ),
                StepSpec(
                    id="analyze",
                    objective="Trace data/control flow to isolate root cause vs. proximate symptom.",
                    required_evidence=("root_cause_hypothesis_verified",),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                    read_only=True,
                ),
                StepSpec(
                    id="plan",
                    objective="Plan minimal fix, regression test, and sibling-caller checks.",
                    required_evidence=("fix_and_regression_plan",),
                    skills=("aek-bugfix",),
                    read_only=True,
                ),
                StepSpec(
                    id="implement",
                    objective="Apply minimal fix at root cause and lock with regression test.",
                    required_evidence=("minimal_root_cause_fix", "regression_test_added"),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                ),
                StepSpec(
                    id="verify",
                    objective="Verify deterministic checks, semantic root-cause review, and human gates.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-bugfix", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
            "DEEP": (
                StepSpec(
                    id="discover",
                    objective="Reproduce defect and discover full blast radius across callers and sensitive paths.",
                    required_evidence=("reproduction_command_and_trace", "blast_radius_mapped"),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                    read_only=True,
                ),
                StepSpec(
                    id="research",
                    objective="Inspect historical invariants, contracts, and related regressions.",
                    required_evidence=("invariants_and_history_checked",),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                    read_only=True,
                ),
                StepSpec(
                    id="analyze",
                    objective="Isolate root cause with single-hypothesis verification before editing.",
                    required_evidence=("root_cause_hypothesis_verified",),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                    read_only=True,
                ),
                StepSpec(
                    id="design",
                    objective="Design safe, reversible fix preserving compatibility and data integrity.",
                    required_evidence=("safe_fix_and_rollback_design",),
                    skills=("aek-bugfix",),
                    read_only=True,
                ),
                StepSpec(
                    id="assess",
                    objective="Assess security/breaking/irreversible triggers for human sign-off.",
                    required_evidence=("risk_and_approval_readiness_checked",),
                    skills=("aek-bugfix",),
                    read_only=True,
                ),
                StepSpec(
                    id="implement",
                    objective="Apply minimal fix and add comprehensive regression tests.",
                    required_evidence=("minimal_root_cause_fix", "regression_test_added"),
                    skills=("aek-bugfix", "aek-systematic-debugging"),
                ),
                StepSpec(
                    id="validate",
                    objective="Validate all deterministic, semantic, and human gates post-edit.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-bugfix", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
        },
    ),
    "reverse-engineering": EngineeringWorkflowSpec(
        name="reverse-engineering",
        primary_skill="aek-reverse-engineering",
        semantic_criterion=(
            "Verify every architectural claim, symbol, and boundary in the analysis artifact "
            "cites directly observed path:line evidence and separates facts from inferences."
        ),
        paths={
            "FAST": (
                StepSpec(
                    id="inspect",
                    objective="Inspect target module files read-only and record observed symbols.",
                    required_evidence=("observed_path_line_citations",),
                    skills=("aek-reverse-engineering",),
                    read_only=True,
                ),
                StepSpec(
                    id="modify",
                    objective="Write concise evidence-backed architecture/behavior summary.",
                    required_evidence=("documented_findings_with_citations",),
                    skills=("aek-reverse-engineering",),
                ),
                StepSpec(
                    id="verify",
                    objective="Verify citations and any modified artifacts before completion.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-reverse-engineering", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
            "STANDARD": (
                StepSpec(
                    id="understand",
                    objective="Inventory manifests, entry points, and tests read-only.",
                    required_evidence=("entrypoints_and_manifests_inventoried",),
                    skills=("aek-reverse-engineering",),
                    read_only=True,
                ),
                StepSpec(
                    id="analyze",
                    objective="Trace data/control boundaries and record verified path:line citations.",
                    required_evidence=("boundaries_and_citations_recorded",),
                    skills=("aek-reverse-engineering",),
                    read_only=True,
                ),
                StepSpec(
                    id="plan",
                    objective="Structure findings separating directly observed facts from inferences.",
                    required_evidence=("facts_vs_inferences_structured",),
                    skills=("aek-reverse-engineering",),
                    read_only=True,
                ),
                StepSpec(
                    id="implement",
                    objective="Produce requested architecture/behavior documentation or map artifact.",
                    required_evidence=("documented_findings_with_citations",),
                    skills=("aek-reverse-engineering",),
                ),
                StepSpec(
                    id="verify",
                    objective="Verify semantic citation accuracy and deterministic checks.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-reverse-engineering", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
            "DEEP": (
                StepSpec(
                    id="discover",
                    objective="Discover cross-module topology, entry points, and hidden coupling read-only.",
                    required_evidence=("module_topology_mapped",),
                    skills=("aek-reverse-engineering",),
                    read_only=True,
                ),
                StepSpec(
                    id="research",
                    objective="Inspect persistence, network, auth, and config boundaries read-only.",
                    required_evidence=("external_and_security_boundaries_mapped",),
                    skills=("aek-reverse-engineering",),
                    read_only=True,
                ),
                StepSpec(
                    id="analyze",
                    objective="Trace implicit invariants, edge cases, and subtle behavioral anomalies.",
                    required_evidence=("invariants_and_citations_recorded",),
                    skills=("aek-reverse-engineering", "aek-systematic-debugging"),
                    read_only=True,
                ),
                StepSpec(
                    id="design",
                    objective="Synthesize architectural map and change-impact boundaries.",
                    required_evidence=("impact_map_synthesized",),
                    skills=("aek-reverse-engineering",),
                    read_only=True,
                ),
                StepSpec(
                    id="assess",
                    objective="Flag untested, high-risk, or uncertain runtime areas for human review.",
                    required_evidence=("uncertainty_and_risk_register",),
                    skills=("aek-reverse-engineering",),
                    read_only=True,
                ),
                StepSpec(
                    id="implement",
                    objective="Write final evidence-backed architecture/reverse-engineering artifact.",
                    required_evidence=("documented_findings_with_citations",),
                    skills=("aek-reverse-engineering",),
                ),
                StepSpec(
                    id="validate",
                    objective="Validate citations, semantic accuracy, and required gates before completion.",
                    required_evidence=("aek_verify_pass",),
                    skills=("aek-reverse-engineering", "aek-verification-before-completion"),
                    quality_gates=("deterministic", "semantic", "human"),
                ),
            ),
        },
    ),
}


def get_workflow(intent: str) -> EngineeringWorkflowSpec:
    """Return the engineering ``EngineeringWorkflowSpec`` for ``intent`` or raise ``ValueError``."""
    return lookup_workflow(WORKFLOWS, intent)


def get_workflow_steps(intent: str, path: str) -> tuple[StepSpec, ...]:
    """Return ordered ``StepSpec`` entries for ``(intent, path)``."""
    return get_workflow(intent).for_path(path).steps


def get_workflow_step(intent: str, path: str, phase_id: str) -> StepSpec | None:
    """Lookup a single ``StepSpec`` by ``phase_id``."""
    wf = get_workflow(intent).for_path(path)
    return lookup_workflow_step({intent: wf}, intent, phase_id)


def select_workflow_skills(intent: str, path: str, enabled_skills: list[str]) -> list[str]:
    """Select only the skills relevant to ``(intent, path)`` in deterministic order."""
    wf = get_workflow(intent).for_path(path)
    return select_skills_for_workflow(wf, enabled_skills)


def summarize_workflow_progress(state: Mapping[str, Any]) -> dict[str, Any]:
    """Compute v1 engineering workflow progress including ``intent`` and ``route.path``."""
    summary = _base_summarize_workflow_progress(state, workflow=state.get("intent"))
    route = state.get("route")
    route_path = route.get("path") if isinstance(route, Mapping) else None
    return {
        "workflow": summary["workflow"],
        "path": route_path,
        "completed_steps": summary["completed_steps"],
        "total_steps": summary["total_steps"],
        "all_steps_completed": summary["all_steps_completed"],
        "next_step": summary["next_step"],
        "next_step_objective": summary["next_step_objective"],
        "next_step_required_evidence": summary["next_step_required_evidence"],
        "steps": summary["steps"],
    }

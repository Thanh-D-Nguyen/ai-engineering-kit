"""Pack-agnostic workflow step contracts, lookup helpers, and progress tracking."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StepSpec:
    """Single executable step within an adaptive workflow path."""

    id: str
    objective: str
    required_evidence: tuple[str, ...]
    skills: tuple[str, ...] = ()
    quality_gates: tuple[str, ...] = ()
    read_only: bool = False


@dataclass(frozen=True)
class WorkflowSpec:
    """Declarative workflow specification keyed by route path."""

    name: str
    primary_skill: str
    semantic_criterion: str
    paths: dict[str, tuple[StepSpec, ...]]


def lookup_workflow(workflows: Mapping[str, WorkflowSpec], name: str) -> WorkflowSpec:
    """Return ``WorkflowSpec`` for ``name`` from ``workflows`` or raise ``ValueError``."""
    spec = workflows.get(name)
    if spec is None:
        supported = ", ".join(sorted(workflows))
        raise ValueError(f"Unsupported workflow '{name}'. Expected one of: {supported}")
    return spec


def lookup_workflow_steps(
    workflows: Mapping[str, WorkflowSpec],
    name: str,
    path: str,
) -> tuple[StepSpec, ...]:
    """Return ordered ``StepSpec`` entries for ``(name, path)`` from ``workflows``."""
    wf = lookup_workflow(workflows, name)
    steps = wf.paths.get(path)
    if steps is None:
        raise ValueError(f"Unsupported route path '{path}' for workflow '{name}'.")
    return steps


def lookup_workflow_step(
    workflows: Mapping[str, WorkflowSpec],
    name: str,
    path: str,
    phase_id: str,
) -> StepSpec | None:
    """Lookup a single ``StepSpec`` by ``phase_id``."""
    for step in lookup_workflow_steps(workflows, name, path):
        if step.id == phase_id:
            return step
    return None


def select_skills_for_workflow(
    wf: WorkflowSpec,
    path: str,
    enabled_skills: list[str],
) -> list[str]:
    """Select only the skills relevant to ``(wf, path)`` in deterministic order."""
    steps = wf.paths.get(path)
    if steps is None:
        raise ValueError(f"Unsupported route path '{path}' for workflow '{wf.name}'.")

    enabled_set = set(enabled_skills)
    ordered: list[str] = []

    def _add(name: str) -> None:
        if name in enabled_set and name not in ordered:
            ordered.append(name)

    _add(wf.primary_skill)
    for step in steps:
        for skill in step.skills:
            _add(skill)
    return ordered


def build_phase_record(step: StepSpec, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build or enrich a schema-valid ``state.phases[]`` record from ``StepSpec``."""
    base: dict[str, Any] = (
        dict(existing)
        if existing is not None
        else {
            "id": step.id,
            "status": "pending",
            "inputs_fingerprint": {},
            "completed_at": None,
            "invalidation_reason": None,
        }
    )
    base["objective"] = step.objective
    base["required_evidence"] = list(step.required_evidence)
    base["skills"] = list(step.skills)
    base["quality_gates"] = list(step.quality_gates)
    base["read_only"] = step.read_only
    if "evidence" not in base:
        base["evidence"] = []
    return base


def summarize_workflow_progress(state: dict[str, Any]) -> dict[str, Any]:
    """Compute concise step progress and next-step guidance from ``state``."""
    phases = state.get("phases", [])
    done_states = ("completed", "skipped")
    completed = sum(1 for p in phases if p.get("status") in done_states)
    next_phase = next((p for p in phases if p.get("status") not in done_states), None)
    return {
        "workflow": state.get("intent"),
        "path": state.get("route", {}).get("path"),
        "completed_steps": completed,
        "total_steps": len(phases),
        "all_steps_completed": bool(phases) and completed == len(phases),
        "next_step": next_phase["id"] if next_phase else None,
        "next_step_objective": next_phase.get("objective") if next_phase else None,
        "next_step_required_evidence": next_phase.get("required_evidence", []) if next_phase else [],
        "steps": [
            {
                "id": p["id"],
                "status": p["status"],
                "read_only": bool(p.get("read_only", False)),
                "required_evidence": list(p.get("required_evidence", [])),
                "evidence": list(p.get("evidence", [])),
            }
            for p in phases
        ],
    }

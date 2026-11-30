"""Pack-agnostic workflow step contracts, lookup helpers, and progress tracking."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

_W = TypeVar("_W")


@dataclass(frozen=True)
class StepSpec:
    """Single executable step within an ordered workflow."""

    id: str
    objective: str
    required_evidence: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    quality_gates: tuple[str, ...] = ()
    read_only: bool = False


@dataclass(frozen=True)
class WorkflowSpec:
    """Pack-agnostic declarative workflow specification with ordered steps."""

    name: str
    steps: tuple[StepSpec, ...]
    primary_skill: str | None = None


def lookup_workflow(workflows: Mapping[str, _W], name: str) -> _W:
    """Return workflow spec for ``name`` from ``workflows`` or raise ``ValueError``."""
    spec = workflows.get(name)
    if spec is None:
        supported = ", ".join(sorted(workflows))
        raise ValueError(f"Unsupported workflow '{name}'. Expected one of: {supported}")
    return spec


def lookup_workflow_steps(
    workflows: Mapping[str, WorkflowSpec],
    name: str,
) -> tuple[StepSpec, ...]:
    """Return ordered ``StepSpec`` entries for ``name`` from ``workflows``."""
    return lookup_workflow(workflows, name).steps


def lookup_workflow_step(
    workflows: Mapping[str, WorkflowSpec],
    name: str,
    step_id: str,
) -> StepSpec | None:
    """Lookup a single ``StepSpec`` by ``step_id``."""
    for step in lookup_workflow_steps(workflows, name):
        if step.id == step_id:
            return step
    return None


def select_skills_for_steps(
    steps: Sequence[StepSpec],
    enabled_skills: Sequence[str],
    *,
    primary_skill: str | None = None,
) -> list[str]:
    """Select only the skills referenced by ``steps`` in deterministic order."""
    enabled_set = set(enabled_skills)
    ordered: list[str] = []

    def _add(name: str | None) -> None:
        if name and name in enabled_set and name not in ordered:
            ordered.append(name)

    _add(primary_skill)
    for step in steps:
        for skill in step.skills:
            _add(skill)
    return ordered


def select_skills_for_workflow(
    wf: WorkflowSpec,
    enabled_skills: Sequence[str],
) -> list[str]:
    """Select only the skills relevant to ``wf`` in deterministic order."""
    return select_skills_for_steps(
        wf.steps,
        enabled_skills,
        primary_skill=wf.primary_skill,
    )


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


def summarize_workflow_progress(
    state: Mapping[str, Any],
    *,
    workflow: str | None = None,
    steps_key: str = "phases",
) -> dict[str, Any]:
    """Compute concise step progress and next-step guidance from ``state``."""
    phases = state.get(steps_key, [])
    done_states = ("completed", "skipped")
    completed = sum(1 for p in phases if p.get("status") in done_states)
    next_phase = next((p for p in phases if p.get("status") not in done_states), None)
    resolved_workflow = workflow if workflow is not None else state.get("workflow")
    return {
        "workflow": resolved_workflow,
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

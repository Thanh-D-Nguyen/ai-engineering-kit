"""Engineering task-state creation, phase fingerprinting, and Git-scope escalation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aek.core.config import ProjectConfig
from aek.core.context import ContextHints
from aek.core.glob import is_non_code_path, match_any_glob, resolve_repo_rel
from aek.core.io import ensure_repo_contained_path
from aek.core.schemas import validate_against_schema
from aek.core.state import (
    invalidate_stale_phases,
    load_json_state,
    mark_phase_completed,
    record_dir,
    resolve_record_id,
    save_json_state,
    sha256_repo_file,
    sha256_text,
    state_root,
    utc_now_iso,
    validate_task_id,
)
from aek.core.workflows import build_phase_record
from aek.packs.engineering.git_scope import (
    GitFilesystemContextProvider,
    get_git_changed_files,
    get_git_head,
)
from aek.packs.engineering.router import (
    PATH_ORDER,
    PATH_PHASES,
    RoutingDecision,
    RoutingInputs,
    classify_and_route,
)
from aek.packs.engineering.workflows import get_workflow_steps, select_workflow_skills

_LEVEL_ORDER: dict[str, int] = {"low": 0, "medium": 1, "high": 2}
_TASKS_BASE_DIR = ".aek/tasks"


def tasks_root(repo_root: Path) -> Path:
    """Return the repository-contained ``.aek/tasks`` directory path."""
    return state_root(repo_root, _TASKS_BASE_DIR)


def task_dir(repo_root: Path, task_id: str) -> Path:
    """Return the validated repository-contained ``.aek/tasks/<task_id>`` directory."""
    validate_task_id(task_id)
    try:
        return record_dir(repo_root, task_id, base_dir=_TASKS_BASE_DIR)
    except ValueError as exc:
        if "Record directory escapes" in str(exc):
            raise ValueError(f"Task directory escapes .aek/tasks: '{task_id}'") from exc
        raise


def task_state_path(repo_root: Path, task_id: str) -> Path:
    """Return the validated ``.aek/tasks/<task_id>/state.json`` path."""
    return ensure_repo_contained_path(
        repo_root,
        task_dir(repo_root, task_id) / "state.json",
        label=f".aek/tasks/{task_id}/state.json",
    )


def resolve_task_id(repo_root: Path, requested_id: str | None = None) -> str:
    """Resolve explicit task ID or the single/most recently updated task in ``.aek/tasks``."""
    return resolve_record_id(
        repo_root,
        requested_id,
        base_dir=_TASKS_BASE_DIR,
        filename="state.json",
        missing_dir_message="No AEK tasks exist yet. Run 'aek plan' first.",
        empty_dir_message="No AEK tasks found in .aek/tasks/. Run 'aek plan' first.",
    )


def load_task_state(repo_root: Path, task_id: str | None = None) -> dict[str, Any]:
    """Load and validate ``.aek/tasks/<id>/state.json``."""
    resolved = resolve_task_id(repo_root, task_id)
    path = task_state_path(repo_root, resolved)
    return load_json_state(
        repo_root,
        path,
        schema_name="task-state",
        not_found_message=f"Task '{resolved}' not found at {path}",
    )


def save_task_state(repo_root: Path, state: dict[str, Any]) -> Path:
    """Validate and atomically persist ``.aek/tasks/<id>/state.json``."""
    state["updated_at"] = utc_now_iso()
    validate_against_schema(state, "task-state")
    path = task_state_path(repo_root, state["task_id"])
    return save_json_state(repo_root, path, state, touch_updated_at=False)

PLANNING_PHASES = frozenset(
    {
        "inspect",
        "understand",
        "discover",
        "research",
        "analyze",
        "plan",
        "design",
        "assess",
    }
)
IMPLEMENTATION_PHASES = frozenset({"modify", "implement"})
VERIFICATION_PHASES = frozenset({"verify", "validate"})


def _config_digest(config: ProjectConfig) -> str:
    payload = json.dumps(
        {
            "profile": config.profile,
            "effective_policy": config.effective_policy,
            "sensitive_paths": sorted(config.sensitive_paths),
        },
        sort_keys=True,
    )
    return sha256_text(payload)


def compute_phase_fingerprint(
    repo_root: Path,
    config: ProjectConfig,
    state: dict[str, Any],
    phase_id: str,
) -> dict[str, str]:
    """Compute the deterministic ``inputs_fingerprint`` map for an engineering phase."""
    root = repo_root.resolve()
    planned_targets = set(state["classification"]["signals"]["target_files"])
    changed_files = set(get_git_changed_files(root, base_commit=state.get("base_commit")))
    out_of_scope_changes = sorted(changed_files - planned_targets)

    fp: dict[str, str] = {
        "aek:intent": sha256_text(state["intent"]),
        "aek:config": _config_digest(config),
    }

    if phase_id in PLANNING_PHASES:
        # Planning/discovery phases depend on declared scope + non-target manifest pointers,
        # NOT the contents of planned target files while implementing them.
        fp["aek:scope"] = sha256_text(
            json.dumps(
                {
                    "planned_targets": sorted(planned_targets),
                    "out_of_scope_changes": out_of_scope_changes,
                },
                sort_keys=True,
            )
        )
        for ptr in state["context_manifest"]["pointers"]:
            rel = ptr["path"]
            if rel not in planned_targets:
                fp[rel] = sha256_repo_file(root, rel)
        return fp

    if phase_id in IMPLEMENTATION_PHASES:
        for rel in sorted(planned_targets | changed_files):
            fp[rel] = sha256_repo_file(root, rel)
        return fp

    # VERIFICATION_PHASES ('verify', 'validate')
    for rel in sorted(planned_targets | changed_files):
        fp[rel] = sha256_repo_file(root, rel)
    return fp


def evaluate_phase_staleness(
    repo_root: Path,
    config: ProjectConfig,
    state: dict[str, Any],
) -> list[str]:
    """Recompute SHA-256 fingerprints live for completed phases; mark changed ones stale."""
    return invalidate_stale_phases(
        state,
        lambda phase_id: compute_phase_fingerprint(repo_root, config, state, phase_id),
    )


def detect_and_apply_escalations(
    repo_root: Path,
    config: ProjectConfig,
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    """Inspect live Git diff against planned scope and escalate path/risk if risk/scope grew."""
    root = repo_root.resolve()
    changed = get_git_changed_files(root, base_commit=state.get("base_commit"))
    if not changed:
        return []

    planned_targets = set(state["classification"]["signals"]["target_files"])
    all_scope = sorted(planned_targets | set(changed))
    current_path = state["route"]["path"]
    fast_max = int(config.effective_policy["fast_path_max_files"])
    min_path_for_code = str(config.effective_policy["min_path_for_code"])
    touches_code = any(not is_non_code_path(p) for p in all_scope)

    existing_sensitive = set(state["classification"]["signals"]["sensitive_paths_matched"])
    new_sensitive = [
        p
        for p in changed
        if match_any_glob(p, config.sensitive_paths, ignore_case=True)
        and p not in existing_sensitive
    ]

    target_path = current_path
    trigger: str | None = None
    details_parts: list[str] = []

    if new_sensitive:
        merged_sens = sorted(existing_sensitive | set(new_sensitive))
        state["classification"]["signals"]["sensitive_paths_matched"] = merged_sens
        state["classification"]["risk"] = "high"
        target_path = "DEEP"
        trigger = "sensitive_path_touched"
        details_parts.append(f"Modified files matched sensitive_paths: {', '.join(new_sensitive)}")

    if len(all_scope) > 8 and PATH_ORDER["DEEP"] > PATH_ORDER[target_path]:
        target_path = "DEEP"
        trigger = trigger or "scope_expansion"
        details_parts.append(f"Scope expanded to {len(all_scope)} files (>8)")
    elif len(all_scope) > fast_max and PATH_ORDER["STANDARD"] > PATH_ORDER[target_path]:
        target_path = "STANDARD"
        trigger = trigger or "scope_expansion"
        details_parts.append(f"Scope expanded to {len(all_scope)} files (fast_path_max_files={fast_max})")

    if touches_code and PATH_ORDER[min_path_for_code] > PATH_ORDER[target_path]:
        target_path = min_path_for_code
        trigger = trigger or "scope_expansion"
        details_parts.append(
            f"Code files modified; profile '{config.profile}' enforces min_path_for_code={min_path_for_code}"
        )

    if target_path == current_path and not new_sensitive:
        return []

    escalation = {
        "timestamp": utc_now_iso(),
        "from_path": current_path,
        "to_path": target_path,
        "trigger": trigger or "scope_expansion",
        "details": "; ".join(details_parts),
    }
    state.setdefault("escalations", []).append(escalation)
    state["route"]["path"] = target_path
    if target_path != current_path:
        state["route"]["rationale"] = (
            f"{state['route']['rationale']}; escalated {current_path}->{target_path} ({escalation['trigger']})"
        )
    else:
        state["route"]["rationale"] = (
            f"{state['route']['rationale']}; sensitive_path touched on {target_path} ({', '.join(new_sensitive)})"
        )

    if len(all_scope) > 8:
        state["classification"]["complexity"] = "high"
    elif len(all_scope) > fast_max and state["classification"]["complexity"] == "low":
        state["classification"]["complexity"] = "medium"

    if target_path != current_path:
        # Merge newly required phases while preserving already-completed prior phase records
        existing_by_id = {phase["id"]: phase for phase in state["phases"]}
        merged_phases: list[dict[str, Any]] = [
            build_phase_record(step, existing_by_id.get(step.id))
            for step in get_workflow_steps(state["intent"], target_path)
        ]
        state["route"]["selected_skills"] = select_workflow_skills(
            state["intent"], target_path, config.skills
        )
        state["phases"] = merged_phases
    return [escalation]


def complete_phase(
    repo_root: Path,
    config: ProjectConfig,
    state: dict[str, Any],
    phase_id: str,
    evidence: list[str] | None = None,
) -> dict[str, Any]:
    """Mark ``phase_id`` completed with a live SHA-256 ``inputs_fingerprint`` and optional evidence."""
    fp = compute_phase_fingerprint(repo_root, config, state, phase_id)
    return mark_phase_completed(state, phase_id, inputs_fingerprint=fp, evidence=evidence)


def create_or_update_task_state(
    repo_root: Path,
    config: ProjectConfig,
    task_id: str,
    title: str | None,
    inputs: RoutingInputs,
    decision: RoutingDecision,
) -> dict[str, Any]:
    """Create a new task state or resume/re-route an existing task preserving valid completed phases."""
    root = repo_root.resolve()
    validate_task_id(task_id)
    now = utc_now_iso()
    norm_targets = sorted({resolve_repo_rel(p, root) for p in inputs.target_files if p.strip()})

    state_file = task_state_path(root, task_id)
    existing: dict[str, Any] | None = None
    if state_file.is_file():
        existing = load_task_state(root, task_id)

    effective_inputs = inputs
    effective_decision = decision
    effective_targets = norm_targets

    if existing:
        stored_signals = existing["classification"]["signals"]
        if inputs.path_override is not None:
            override = inputs.path_override.upper()
            if override not in PATH_ORDER:
                raise ValueError(f"Invalid path override: {inputs.path_override}")
            if PATH_ORDER[override] < PATH_ORDER[existing["route"]["path"]]:
                raise ValueError(
                    f"Cannot downgrade existing task '{task_id}' route path from "
                    f"{existing['route']['path']} to {override}; CLI --path permits escalation only."
                )

        effective_targets = sorted(set(stored_signals.get("target_files", [])) | set(norm_targets))
        stored_unc = str(stored_signals.get("technical_uncertainty", "low"))
        merged_unc = (
            inputs.technical_uncertainty
            if _LEVEL_ORDER[inputs.technical_uncertainty] >= _LEVEL_ORDER.get(stored_unc, 0)
            else stored_unc
        )
        effective_inputs = RoutingInputs(
            intent=inputs.intent,
            target_files=effective_targets,
            technical_uncertainty=merged_unc,
            cross_boundary=bool(inputs.cross_boundary or stored_signals.get("cross_boundary", False)),
            security_impact=bool(inputs.security_impact or stored_signals.get("security_impact", False)),
            breaking_change=bool(inputs.breaking_change or stored_signals.get("breaking_change", False)),
            irreversible_change=bool(inputs.irreversible_change or stored_signals.get("irreversible_change", False)),
            architectural_redesign=bool(inputs.architectural_redesign),
            path_override=inputs.path_override,
        )
        effective_decision = classify_and_route(config, effective_inputs)
        merged_sensitive = sorted(
            set(stored_signals.get("sensitive_paths_matched", []))
            | set(effective_decision.sensitive_paths_matched)
        )
        merged_risk = (
            effective_decision.risk
            if _LEVEL_ORDER[effective_decision.risk] >= _LEVEL_ORDER[existing["classification"]["risk"]]
            else existing["classification"]["risk"]
        )
        merged_complexity = (
            effective_decision.complexity
            if _LEVEL_ORDER[effective_decision.complexity]
            >= _LEVEL_ORDER[existing["classification"]["complexity"]]
            else existing["classification"]["complexity"]
        )
        if merged_sensitive:
            merged_risk = "high"

        effective_path = (
            existing["route"]["path"]
            if PATH_ORDER[existing["route"]["path"]] > PATH_ORDER[effective_decision.path]
            else effective_decision.path
        )
        if merged_risk == "high" or merged_complexity == "high":
            effective_path = "DEEP"
        elif (
            (merged_risk == "medium" or merged_complexity == "medium")
            and PATH_ORDER[effective_path] < PATH_ORDER["STANDARD"]
        ):
            effective_path = "STANDARD"

        rationale = effective_decision.rationale
        if (
            effective_path == existing["route"]["path"]
            and PATH_ORDER[effective_decision.path] < PATH_ORDER[existing["route"]["path"]]
        ):
            rationale = f"{rationale}; preserved existing route {existing['route']['path']}"

        effective_decision = RoutingDecision(
            complexity=merged_complexity,
            risk=merged_risk,
            path=effective_path,
            phases=PATH_PHASES[effective_path],
            selected_skills=select_workflow_skills(
                effective_inputs.intent, effective_path, config.skills
            ),
            sensitive_paths_matched=merged_sensitive,
            rationale=rationale,
        )

    provider = GitFilesystemContextProvider(
        base_commit=existing["base_commit"] if existing else None
    )
    pointers = provider.discover(
        root,
        ContextHints(
            target_files=effective_targets,
            max_pointer_files=config.max_pointer_files,
            ignore_paths=config.ignore_paths,
        ),
    )

    existing_phases = {p["id"]: p for p in existing["phases"]} if existing else {}
    phases: list[dict[str, Any]] = [
        build_phase_record(step, existing_phases.get(step.id))
        for step in get_workflow_steps(effective_inputs.intent, effective_decision.path)
    ]

    escalations = list(existing.get("escalations", [])) if existing else []
    if existing and PATH_ORDER[effective_decision.path] > PATH_ORDER[existing["route"]["path"]]:
        escalations.append(
            {
                "timestamp": now,
                "from_path": existing["route"]["path"],
                "to_path": effective_decision.path,
                "trigger": "manual_override" if inputs.path_override else "scope_expansion",
                "details": effective_decision.rationale,
            }
        )

    state: dict[str, Any] = {
        "schema_version": "1.0",
        "task_id": task_id,
        "title": title or (existing.get("title") if existing else f"{effective_inputs.intent}: {task_id}"),
        "created_at": existing["created_at"] if existing else now,
        "updated_at": now,
        "base_commit": existing["base_commit"] if existing else get_git_head(root),
        "intent": effective_inputs.intent,
        "profile": config.profile,
        "classification": {
            "complexity": effective_decision.complexity,
            "risk": effective_decision.risk,
            "signals": {
                "target_files": effective_targets,
                "technical_uncertainty": effective_inputs.technical_uncertainty,
                "cross_boundary": effective_inputs.cross_boundary,
                "security_impact": effective_inputs.security_impact,
                "breaking_change": effective_inputs.breaking_change,
                "irreversible_change": effective_inputs.irreversible_change,
                "sensitive_paths_matched": effective_decision.sensitive_paths_matched,
            },
        },
        "route": {
            "path": effective_decision.path,
            "selected_skills": effective_decision.selected_skills,
            "rationale": effective_decision.rationale,
        },
        "escalations": escalations,
        "context_manifest": {
            "provider": provider.name,
            "pointers": [ptr.to_dict() for ptr in pointers],
        },
        "phases": phases,
        "latest_evidence_path": existing.get("latest_evidence_path") if existing else None,
    }

    if existing:
        evaluate_phase_staleness(root, config, state)

    save_task_state(root, state)
    return state

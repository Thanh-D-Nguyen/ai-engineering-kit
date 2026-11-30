"""Independent complexity x governance classifier and FAST/STANDARD/DEEP router."""

from __future__ import annotations

from dataclasses import dataclass

from aek.core.config import ProjectConfig
from aek.core.glob import is_non_code_path, match_any_glob, resolve_repo_rel
from aek.packs.engineering.workflows import WORKFLOW_NAMES, select_workflow_skills

PATH_ORDER: dict[str, int] = {
    "FAST": 0,
    "STANDARD": 1,
    "DEEP": 2,
}

PATH_PHASES: dict[str, tuple[str, ...]] = {
    "FAST": ("inspect", "modify", "verify"),
    "STANDARD": ("understand", "analyze", "plan", "implement", "verify"),
    "DEEP": ("discover", "research", "analyze", "design", "assess", "implement", "validate"),
}


@dataclass(frozen=True)
class RoutingInputs:
    """Signals used by ``classify_and_route`` to compute path and gates."""

    intent: str
    target_files: list[str]
    technical_uncertainty: str = "low"
    cross_boundary: bool = False
    security_impact: bool = False
    breaking_change: bool = False
    irreversible_change: bool = False
    architectural_redesign: bool = False
    path_override: str | None = None


@dataclass(frozen=True)
class RoutingDecision:
    """Result of independent complexity and governance classification."""

    complexity: str
    risk: str
    path: str
    phases: tuple[str, ...]
    selected_skills: list[str]
    sensitive_paths_matched: list[str]
    rationale: str


def classify_and_route(config: ProjectConfig, inputs: RoutingInputs) -> RoutingDecision:
    """Score complexity and governance risk independently and choose FAST/STANDARD/DEEP."""
    if inputs.intent not in WORKFLOW_NAMES:
        raise ValueError(f"Unsupported intent: {inputs.intent}")
    if inputs.intent not in config.workflows:
        raise ValueError(
            f"Workflow '{inputs.intent}' is disabled in .aek/project.yaml (enabled: {config.workflows})."
        )
    if inputs.technical_uncertainty not in ("low", "medium", "high"):
        raise ValueError(f"Invalid technical_uncertainty: {inputs.technical_uncertainty}")

    norm_targets = sorted(
        {resolve_repo_rel(p, config.repo_root) for p in inputs.target_files if p.strip()}
    )
    policy = config.effective_policy
    fast_max = int(policy["fast_path_max_files"])
    min_path_for_code = str(policy["min_path_for_code"])

    # 1. Complexity axis (independent of governance)
    if (
        len(norm_targets) > 8
        or inputs.technical_uncertainty == "high"
        or inputs.architectural_redesign
    ):
        complexity = "high"
    elif (
        len(norm_targets) > fast_max
        or inputs.cross_boundary
        or inputs.technical_uncertainty == "medium"
        or inputs.intent == "reverse-engineering"
    ):
        complexity = "medium"
    else:
        complexity = "low"

    # 2. Governance risk axis (independent of complexity)
    sensitive_matched = [
        path for path in norm_targets if match_any_glob(path, config.sensitive_paths, ignore_case=True)
    ]
    if sensitive_matched or inputs.security_impact or inputs.irreversible_change:
        risk = "high"
    elif inputs.breaking_change:
        risk = "medium"
    else:
        risk = "low"

    # 3. Combine independent axes into base path
    reasons: list[str] = [f"complexity={complexity}", f"risk={risk}"]
    if complexity == "high" or risk == "high":
        path = "DEEP"
    elif complexity == "medium" or risk == "medium":
        path = "STANDARD"
    else:
        path = "FAST"

    # 4. Enforce profile min_path_for_code floor on code-touching tasks
    touches_code = (not norm_targets) or any(not is_non_code_path(p) for p in norm_targets)
    if touches_code and PATH_ORDER[min_path_for_code] > PATH_ORDER[path]:
        reasons.append(
            f"profile '{config.profile}' enforces min_path_for_code={min_path_for_code} for code changes"
        )
        path = min_path_for_code

    # 5. Escalation-only CLI override
    if inputs.path_override is not None:
        override = inputs.path_override.upper()
        if override not in PATH_ORDER:
            raise ValueError(f"Invalid path override: {inputs.path_override}")
        if PATH_ORDER[override] < PATH_ORDER[path]:
            raise ValueError(
                f"Cannot downgrade route path from {path} to {override}; CLI --path permits escalation only."
            )
        if PATH_ORDER[override] > PATH_ORDER[path]:
            reasons.append(f"escalated via CLI --path {override}")
            path = override

    if sensitive_matched:
        reasons.append(f"sensitive_paths matched: {', '.join(sensitive_matched)}")
    if inputs.architectural_redesign:
        reasons.append("architectural redesign flagged")

    selected_skills = select_workflow_skills(inputs.intent, path, config.skills)

    return RoutingDecision(
        complexity=complexity,
        risk=risk,
        path=path,
        phases=PATH_PHASES[path],
        selected_skills=selected_skills,
        sensitive_paths_matched=sensitive_matched,
        rationale="; ".join(reasons),
    )

"""Engineering quality gate evaluation, Git/profile triggers, and ``run_verify`` orchestration."""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path
from stat import S_IMODE
from typing import Any

from aek.core.config import ProjectConfig, project_config_path
from aek.core.context import walk_repo_files
from aek.core.glob import is_non_code_path, match_any_glob, to_posix_rel
from aek.core.io import ensure_repo_contained_path
from aek.core.policy import valid_waived_keys
from aek.core.schemas import validate_against_schema
from aek.core.state import (
    diff_fingerprints,
    sha256_file,
    sha256_repo_file,
    sha256_text,
    utc_now_iso,
)
from aek.packs.engineering.git_scope import (
    get_git_changed_files,
    get_git_diff_digest,
    get_git_head,
    is_working_tree_dirty,
    list_repo_files,
)
from aek.packs.engineering.state import (
    complete_phase,
    detect_and_apply_escalations,
    save_task_state,
    task_dir,
)
from aek.packs.engineering.workflows import get_workflow
from aek.quality.gates import (
    CACHE_FORMAT,
    HumanDecisionUpdate,
    SemanticUpdate,
    aggregate_overall_status,
    execute_deterministic_check_entry,
    load_evidence_file,
    save_evidence_file,
)
from aek.quality.runner import redact_check_text, validate_check_cwd


def evidence_file_path(repo_root: Path, task_id: str) -> Path:
    """Return the repository-contained ``.aek/tasks/<task_id>/evidence.json`` path."""
    return ensure_repo_contained_path(
        repo_root,
        task_dir(repo_root, task_id) / "evidence.json",
        label=f".aek/tasks/{task_id}/evidence.json",
    )


def load_evidence(repo_root: Path, task_id: str) -> dict[str, Any] | None:
    """Load existing ``evidence.json`` if present, validating against schema."""
    path = evidence_file_path(repo_root, task_id)
    return load_evidence_file(repo_root, path, schema_name="evidence")


def save_evidence(repo_root: Path, evidence: dict[str, Any]) -> Path:
    """Validate and atomically persist ``.aek/tasks/<task_id>/evidence.json``."""
    validate_against_schema(evidence, "evidence")
    path = evidence_file_path(repo_root, evidence["task_id"])
    return save_evidence_file(repo_root, path, evidence)

HUMAN_TRIGGER_QUESTIONS: dict[str, str] = {
    "sensitive_path": "Approve changes touching configured sensitive_paths?",
    "security_impact": "Approve security-impacting changes and residual risk?",
    "breaking_change": "Approve breaking contract or interface change?",
    "irreversible_change": "Approve irreversible data, schema, or operational change?",
    "unresolved_requirement": "Resolve ambiguous requirement before proceeding?",
    "check_waiver": "Approve explicit waiver for a required quality check?",
}


_DEPENDENCY_FILES = [
    "**/*.lock", "**/package-lock.json", "**/npm-shrinkwrap.json", "**/package.json",
    "**/requirements*.txt", "**/constraints*.txt", "**/requirements/**", "**/constraints/**",
    "**/pyproject.toml", "**/setup.py", "**/setup.cfg", "**/Pipfile",
    "**/go.mod", "**/go.sum", "**/Cargo.toml", "**/Gemfile", "**/pom.xml",
    "**/pnpm-lock.yaml", "**/uv.lock", "**/gradle.lockfile", "**/gradle.properties",
    "**/build.gradle*", "**/settings.gradle*", "**/global.json", "**/packages.lock.json",
]


class _CheckFingerprints:
    """Compute a single observation of shared check inputs for this verification."""

    def __init__(self, root: Path, changed: list[str], targets: list[str]) -> None:
        self.root = root
        self.scope = set(changed) | set(targets)
        listed = list_repo_files(root)
        self.files = self.scope | set(listed if listed is not None else walk_repo_files(root))
        self.manifests = {path for path in self.files if match_any_glob(path, _DEPENDENCY_FILES)}
        self.digests: dict[Path, str] = {}
        self.env = dict(os.environ)
        self.common = {
            "aek:cache_format": CACHE_FORMAT,
            "aek:environment": sha256_text(json.dumps(self.env, sort_keys=True)),
            "aek:runtime": sha256_text(json.dumps([sys.platform, sys.version, sys.executable])),
            "aek:project_config": self.digest(project_config_path(root)),
        }

    def digest(self, path: Path) -> str:
        if path not in self.digests:
            self.digests[path] = sha256_file(path)
        return self.digests[path]

    def fingerprint(self, check: dict[str, Any]) -> dict[str, str]:
        root = self.root
        fp = {**self.common, "aek:command": sha256_text(json.dumps(check, sort_keys=True))}
        try:
            cwd = validate_check_cwd(root, check.get("cwd"))
        except ValueError:
            return fp
        fp["aek:cwd"] = sha256_text(str(cwd))
        watch = check.get("watch_paths") or []
        if watch:
            watched = {path for path in self.files if match_any_glob(path, watch)}
        else:
            watched = self.scope
            fp["aek:git_head"] = sha256_text(get_git_head(root))
            fp["aek:git_diff"] = get_git_diff_digest(root)
        for rel in sorted(watched | self.manifests):
            path = root / rel
            target = ensure_repo_contained_path(root, path)
            mode: int | None
            target_mode: int | None
            try:
                mode = S_IMODE(path.lstat().st_mode)
                target_mode = S_IMODE(target.stat().st_mode)
            except FileNotFoundError:
                mode = target_mode = None
            fp[rel] = sha256_text(json.dumps([
                target.relative_to(root).as_posix(), mode, target_mode, self.digest(target),
            ]))

        tools = check.get("cache_toolchain")
        if not tools or not watch or not watched or not cwd.is_dir():
            return fp
        shell = self.env.get("COMSPEC", "cmd.exe") if os.name == "nt" else "/bin/sh"
        for index, name in enumerate([shell, sys.executable, *tools]):
            tool: Path | None
            if name.startswith("./"):
                tool = ensure_repo_contained_path(root, root / name)
            else:
                resolved = shutil.which(name, path=self.env.get("PATH", os.defpath))
                tool = Path(resolved).resolve() if resolved else None
            if tool is None or not tool.is_file():
                return fp
            fp[f"aek:toolchain:{index}"] = sha256_text(str(tool) + self.digest(tool))
        fp["aek:cacheable"] = CACHE_FORMAT
        return fp


def compute_scope_fingerprint(
    repo_root: Path,
    changed_files: list[str],
    target_files: list[str],
) -> dict[str, str]:
    """Compute SHA-256 ``inputs_fingerprint`` covering active scope files, git diff, and HEAD."""
    root = repo_root.resolve()
    fp: dict[str, str] = {
        "aek:git_head": sha256_text(get_git_head(root)),
        "aek:git_diff": get_git_diff_digest(root),
    }
    for rel in sorted(set(changed_files) | set(target_files)):
        fp[rel] = sha256_repo_file(root, rel)
    return fp


def _has_semantic_waiver(config: ProjectConfig) -> bool:
    return "require_semantic_review_on" in valid_waived_keys(config.check_waiver)


def _active_human_triggers(
    config: ProjectConfig,
    state: dict[str, Any],
    *,
    changed_files: Sequence[str] = (),
) -> list[str]:
    signals = state["classification"]["signals"]
    policy_triggers = set(config.effective_policy.get("require_human_decision_on", []))
    active: list[str] = []

    has_sensitive = bool(signals.get("sensitive_paths_matched")) or any(
        match_any_glob(p, config.sensitive_paths, ignore_case=True) for p in changed_files
    )
    if has_sensitive and "sensitive_path" in policy_triggers:
        active.append("sensitive_path")
    if signals.get("security_impact") and "security_impact" in policy_triggers:
        active.append("security_impact")
    if signals.get("breaking_change") and "breaking_change" in policy_triggers:
        active.append("breaking_change")
    if signals.get("irreversible_change") and "irreversible_change" in policy_triggers:
        active.append("irreversible_change")
    return active


def evaluate_evidence_staleness(
    repo_root: Path,
    config: ProjectConfig,
    state: dict[str, Any],
    evidence: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Recompute live SHA-256 fingerprints for ``evidence``; never trust persisted ``stale``."""
    root = repo_root.resolve()
    changed_files = get_git_changed_files(root, base_commit=state.get("base_commit"))
    target_files = list(state["classification"]["signals"]["target_files"])
    active_scope = sorted(set(changed_files) | set(target_files))
    check_by_id = {c["id"]: c for c in config.checks}
    check_inputs = _CheckFingerprints(root, changed_files, target_files)
    stale_reasons: list[str] = []

    seen_ids: set[str] = set()
    for entry in evidence["deterministic"]:
        cid = entry["id"]
        seen_ids.add(cid)
        if cid.startswith(("missing-kind:", "no-applicable-kind:")) or cid in (
            "no-deterministic-checks",
            "no-applicable-deterministic-checks",
        ):
            continue
        spec = check_by_id.get(cid)
        if spec is None:
            stale_reasons.append(f"check '{cid}' no longer configured")
            continue
        applies_to = spec.get("applies_to")
        if entry["status"] == "NOT_APPLICABLE":
            if not applies_to or any(match_any_glob(f, applies_to) for f in active_scope):
                stale_reasons.append(f"check '{cid}' now applies to active files")
            continue
        if entry["status"] in ("PASS", "FAIL"):
            current_fp = check_inputs.fingerprint(spec)
            if entry["inputs_fingerprint"] != current_fp:
                changed_keys = diff_fingerprints(entry["inputs_fingerprint"], current_fp)
                stale_reasons.append(f"check '{cid}' inputs changed: {', '.join(changed_keys)}")

    for cid in check_by_id:
        if cid not in seen_ids:
            stale_reasons.append(f"new check '{cid}' added since last verification")

    scope_fp = compute_scope_fingerprint(root, changed_files, target_files)
    for entry in evidence.get("semantic", []):
        if entry["status"] in ("PASS", "FAIL", "PARTIAL", "NOT_APPLICABLE"):
            rec_fp = entry.get("inputs_fingerprint") or {}
            if rec_fp != scope_fp:
                changed_keys = diff_fingerprints(rec_fp, scope_fp)
                stale_reasons.append(
                    f"semantic gate '{entry['id']}' inputs changed: {', '.join(changed_keys)}"
                )

    for entry in evidence.get("human_decisions", []):
        if entry["status"] in ("PASS", "FAIL", "NOT_APPLICABLE"):
            rec_fp = entry.get("inputs_fingerprint") or {}
            if rec_fp != scope_fp:
                changed_keys = diff_fingerprints(rec_fp, scope_fp)
                stale_reasons.append(
                    f"human decision '{entry['id']}' inputs changed: {', '.join(changed_keys)}"
                )

    if evidence.get("policy_overrides_digest") != config.policy_overrides_digest:
        stale_reasons.append("policy_overrides changed since last verification")

    if evidence.get("profile") != config.profile:
        stale_reasons.append(f"profile changed ({evidence.get('profile')} -> {config.profile})")

    if evidence.get("route_path") != state["route"]["path"]:
        stale_reasons.append(
            f"route_path changed ({evidence.get('route_path')} -> {state['route']['path']})"
        )

    semantic_required = state["route"]["path"] in config.effective_policy.get(
        "require_semantic_review_on", []
    )
    if semantic_required and not _has_semantic_waiver(config):
        sem_by_id = {entry["id"]: entry for entry in evidence.get("semantic", [])}
        default_sem = sem_by_id.get("architecture-and-requirements")
        if default_sem is None:
            stale_reasons.append(
                "required semantic gate 'architecture-and-requirements' missing from evidence"
            )
        elif default_sem.get("status") == "NOT_APPLICABLE":
            stale_reasons.append(
                "required semantic gate 'architecture-and-requirements' cannot be NOT_APPLICABLE without check_waiver"
            )

    recorded_hum_ids = {entry["id"] for entry in evidence.get("human_decisions", [])}
    for trigger in _active_human_triggers(config, state, changed_files=changed_files):
        if trigger not in recorded_hum_ids:
            stale_reasons.append(f"required human decision '{trigger}' missing from evidence")

    return bool(stale_reasons), stale_reasons


def run_verify(
    repo_root: Path,
    config: ProjectConfig,
    state: dict[str, Any],
    *,
    no_cache: bool = False,
    semantic_updates: list[SemanticUpdate] | None = None,
    decision_updates: list[HumanDecisionUpdate] | None = None,
) -> dict[str, Any]:
    """Execute Engineering Quality Harness gates, validate fail-closed, and persist ``evidence.json``."""
    root = repo_root.resolve()
    detect_and_apply_escalations(root, config, state)

    prior = load_evidence(root, state["task_id"])
    prior_det = {item["id"]: item for item in prior.get("deterministic", [])} if prior else {}
    prior_sem = {item["id"]: item for item in prior.get("semantic", [])} if prior else {}
    prior_hum = {item["id"]: item for item in prior.get("human_decisions", [])} if prior else {}

    changed_files = get_git_changed_files(root, base_commit=state.get("base_commit"))
    target_files = list(state["classification"]["signals"]["target_files"])
    active_scope = sorted(set(changed_files) | set(target_files))
    policy = config.effective_policy
    required_kinds = set(policy.get("required_check_kinds", []))

    # 1. Deterministic checks
    deterministic: list[dict[str, Any]] = []
    check_inputs = _CheckFingerprints(root, changed_files, target_files)
    for check in config.checks:
        cid = check["id"]
        kind = check["kind"]
        eff_required = bool(check.get("required", True)) or (kind in required_kinds)
        applies_to = check.get("applies_to")

        if applies_to and not any(match_any_glob(p, applies_to) for p in active_scope):
            deterministic.append(
                {
                    "id": cid,
                    "kind": kind,
                    "required": eff_required,
                    "status": "NOT_APPLICABLE",
                    "command": redact_check_text(check["command"], check),
                    "exit_code": None,
                    "duration_ms": None,
                    "executed_at": None,
                    "output_tail": None,
                    "reason": "No target or changed files matched applies_to globs.",
                    "cached": False,
                    "inputs_fingerprint": check_inputs.fingerprint(check),
                }
            )
            continue

        current_fp = check_inputs.fingerprint(check)
        deterministic.append(
            execute_deterministic_check_entry(
                root,
                check,
                required=eff_required,
                inputs_fingerprint=current_fp,
                prior_entry=prior_det.get(cid),
                no_cache=no_cache,
            )
        )

    if any("aek:cacheable" in entry["inputs_fingerprint"] for entry in deterministic):
        after = _CheckFingerprints(
            root, get_git_changed_files(root, base_commit=state.get("base_commit")), target_files,
        )
        for check, entry in zip(config.checks, deterministic, strict=True):
            if (entry["status"] == "PASS" and "aek:cacheable" in entry["inputs_fingerprint"]
                    and after.fingerprint(check) != entry["inputs_fingerprint"]):
                entry.update(status="NOT_RUN", reason="Check inputs changed during verification; rerun it.")

    touches_code = (not active_scope) or any(not is_non_code_path(p) for p in active_scope)
    configured_kinds = {c["kind"] for c in config.checks}
    not_app_kinds = set(config.not_applicable_kinds)
    emitted_blocking_kinds: set[str] = set()

    if policy.get("require_all_policy_kinds_configured", False):
        for req_kind in sorted(required_kinds):
            if req_kind in not_app_kinds:
                continue
            if req_kind not in configured_kinds:
                emitted_blocking_kinds.add(req_kind)
                deterministic.append(
                    {
                        "id": f"missing-kind:{req_kind}",
                        "kind": req_kind,
                        "required": True,
                        "status": "NOT_RUN",
                        "command": f"<missing {req_kind} check>",
                        "exit_code": None,
                        "duration_ms": None,
                        "executed_at": None,
                        "output_tail": None,
                        "reason": f"Profile '{config.profile}' requires '{req_kind}' check; configure it or add to not_applicable_kinds.",
                        "cached": False,
                        "inputs_fingerprint": {},
                    }
                )
            elif touches_code and not any(
                d["kind"] == req_kind and d["status"] in ("PASS", "FAIL", "NOT_RUN")
                for d in deterministic
            ):
                emitted_blocking_kinds.add(req_kind)
                deterministic.append(
                    {
                        "id": f"no-applicable-kind:{req_kind}",
                        "kind": req_kind,
                        "required": True,
                        "status": "NOT_RUN",
                        "command": f"<no applicable {req_kind} check>",
                        "exit_code": None,
                        "duration_ms": None,
                        "executed_at": None,
                        "output_tail": None,
                        "reason": f"Active code scope matched no applicable '{req_kind}' check.",
                        "cached": False,
                        "inputs_fingerprint": {},
                    }
                )

    executed_required = [
        d for d in deterministic if d["required"] and d["status"] in ("PASS", "FAIL", "NOT_RUN")
    ]
    if touches_code and not executed_required:
        if not config.checks and not any(d["id"].startswith("missing-kind:") for d in deterministic):
            deterministic.append(
                {
                    "id": "no-deterministic-checks",
                    "kind": "test",
                    "required": True,
                    "status": "NOT_RUN",
                    "command": "<no checks configured>",
                    "exit_code": None,
                    "duration_ms": None,
                    "executed_at": None,
                    "output_tail": None,
                    "reason": "No deterministic checks configured in .aek/project.yaml for code changes.",
                    "cached": False,
                    "inputs_fingerprint": {},
                }
            )
        else:
            for req_kind in sorted(required_kinds):
                if req_kind in not_app_kinds or req_kind in emitted_blocking_kinds:
                    continue
                emitted_blocking_kinds.add(req_kind)
                deterministic.append(
                    {
                        "id": f"no-applicable-kind:{req_kind}",
                        "kind": req_kind,
                        "required": True,
                        "status": "NOT_RUN",
                        "command": f"<no applicable {req_kind} check>",
                        "exit_code": None,
                        "duration_ms": None,
                        "executed_at": None,
                        "output_tail": None,
                        "reason": f"Active code scope matched no applicable '{req_kind}' check.",
                        "cached": False,
                        "inputs_fingerprint": {},
                    }
                )
            if not any(d["status"] == "NOT_RUN" and d["required"] for d in deterministic):
                deterministic.append(
                    {
                        "id": "no-applicable-deterministic-checks",
                        "kind": "test",
                        "required": True,
                        "status": "NOT_RUN",
                        "command": "<no applicable checks>",
                        "exit_code": None,
                        "duration_ms": None,
                        "executed_at": None,
                        "output_tail": None,
                        "reason": "Active code scope matched zero required deterministic checks.",
                        "cached": False,
                        "inputs_fingerprint": {},
                    }
                )

    scope_fp = compute_scope_fingerprint(root, changed_files, target_files)

    # 2. Semantic gates
    semantic_required_by_policy = state["route"]["path"] in policy.get(
        "require_semantic_review_on", []
    )
    semantic_waived = _has_semantic_waiver(config)
    semantic_map: dict[str, dict[str, Any]] = {}
    for gid, prev in prior_sem.items():
        entry = dict(prev)
        entry.setdefault("inputs_fingerprint", {})
        reset_unwaived_na = (
            gid == "architecture-and-requirements"
            and semantic_required_by_policy
            and not semantic_waived
            and entry.get("status") == "NOT_APPLICABLE"
        )
        if reset_unwaived_na or (
            entry.get("status") != "NOT_RUN" and entry.get("inputs_fingerprint") != scope_fp
        ):
            entry["status"] = "NOT_RUN"
            entry["reviewer"] = None
            entry["evidence_refs"] = []
            entry["notes"] = None
            entry["recorded_at"] = None
            entry["inputs_fingerprint"] = {}
        semantic_map[gid] = entry

    if semantic_required_by_policy:
        default_sem_id = "architecture-and-requirements"
        wf_criterion = get_workflow(state["intent"]).semantic_criterion
        if default_sem_id not in semantic_map:
            semantic_map[default_sem_id] = {
                "id": default_sem_id,
                "criterion": wf_criterion,
                "required": True,
                "status": "NOT_RUN",
                "reviewer": None,
                "evidence_refs": [],
                "notes": None,
                "recorded_at": None,
                "inputs_fingerprint": {},
            }
        else:
            semantic_map[default_sem_id]["required"] = True
            semantic_map[default_sem_id]["criterion"] = wf_criterion
    elif "architecture-and-requirements" in semantic_map:
        if semantic_map["architecture-and-requirements"].get("status") == "NOT_RUN":
            semantic_map.pop("architecture-and-requirements")
        else:
            semantic_map["architecture-and-requirements"]["required"] = False

    for upd in semantic_updates or []:
        if upd.status not in ("PASS", "FAIL", "PARTIAL", "NOT_RUN", "NOT_APPLICABLE"):
            raise ValueError(f"Invalid semantic status '{upd.status}'")
        if upd.status == "PASS" and not upd.evidence_refs and not (upd.notes and upd.notes.strip()):
            raise ValueError(
                f"Recording semantic gate '{upd.gate_id}' as PASS requires --evidence-ref or --notes."
            )
        if upd.status == "NOT_APPLICABLE":
            if (
                semantic_required_by_policy
                and upd.gate_id == "architecture-and-requirements"
                and not semantic_waived
            ):
                raise ValueError(
                    f"Cannot mark policy-required semantic gate '{upd.gate_id}' as NOT_APPLICABLE "
                    f"on route {state['route']['path']} without a check_waiver for 'require_semantic_review_on'."
                )
            if not (upd.notes and upd.notes.strip()):
                raise ValueError(
                    f"Recording semantic gate '{upd.gate_id}' as NOT_APPLICABLE requires non-empty --notes."
                )
        existing = semantic_map.get(
            upd.gate_id,
            {
                "id": upd.gate_id,
                "criterion": f"Semantic review criterion '{upd.gate_id}'",
                "required": True,
                "status": "NOT_RUN",
                "reviewer": None,
                "evidence_refs": [],
                "notes": None,
                "recorded_at": None,
                "inputs_fingerprint": {},
            },
        )
        existing["status"] = upd.status
        existing["reviewer"] = upd.reviewer or existing.get("reviewer") or "agent"
        if upd.evidence_refs:
            existing["evidence_refs"] = list(upd.evidence_refs)
        if upd.notes is not None:
            existing["notes"] = upd.notes
        existing["recorded_at"] = utc_now_iso()
        existing["inputs_fingerprint"] = dict(scope_fp) if upd.status != "NOT_RUN" else {}
        semantic_map[upd.gate_id] = existing

    semantic = list(semantic_map.values())

    # 3. Human decision gates
    human_map: dict[str, dict[str, Any]] = {}
    for gid, prev in prior_hum.items():
        entry = dict(prev)
        entry.setdefault("inputs_fingerprint", {})
        entry.setdefault("recorded_via", None)
        if entry.get("recorded_via") == "non-interactive":
            entry["status"] = "NOT_RUN"
            entry["inputs_fingerprint"] = {}
        elif entry.get("status") != "NOT_RUN" and entry.get("inputs_fingerprint") != scope_fp:
            entry["status"] = "NOT_RUN"
            entry["decision"] = None
            entry["rationale"] = None
            entry["approver"] = None
            entry["decided_at"] = None
            entry["recorded_via"] = None
            entry["inputs_fingerprint"] = {}
        human_map[gid] = entry

    for trigger in _active_human_triggers(config, state, changed_files=changed_files):
        if trigger not in human_map:
            human_map[trigger] = {
                "id": trigger,
                "trigger": trigger,
                "question": HUMAN_TRIGGER_QUESTIONS[trigger],
                "required": True,
                "status": "NOT_RUN",
                "decision": None,
                "rationale": None,
                "approver": None,
                "decided_at": None,
                "recorded_via": None,
                "inputs_fingerprint": {},
            }
        else:
            human_map[trigger]["required"] = True

    for dec_upd in decision_updates or []:
        if dec_upd.status not in ("PASS", "FAIL", "NOT_RUN", "NOT_APPLICABLE"):
            raise ValueError(
                f"Invalid human decision status '{dec_upd.status}' (must be PASS/FAIL/NOT_RUN/NOT_APPLICABLE)"
            )
        is_interactive = dec_upd.recorded_via == "interactive-tty"
        if (
            is_interactive
            and dec_upd.status == "PASS"
            and (
                not (dec_upd.decision and dec_upd.decision.strip())
                or not (dec_upd.rationale and dec_upd.rationale.strip())
                or not (dec_upd.approver and dec_upd.approver.strip())
            )
        ):
            raise ValueError(
                f"Recording human decision '{dec_upd.gate_id}' as PASS requires --decision, --rationale, and --approver."
            )
        if dec_upd.gate_id in human_map:
            entry = human_map[dec_upd.gate_id]
        else:
            trigger = dec_upd.gate_id if dec_upd.gate_id in HUMAN_TRIGGER_QUESTIONS else "unresolved_requirement"
            entry = {
                "id": dec_upd.gate_id,
                "trigger": trigger,
                "question": HUMAN_TRIGGER_QUESTIONS.get(trigger, f"Approve decision '{dec_upd.gate_id}'?"),
                "required": True,
                "status": "NOT_RUN",
                "decision": None,
                "rationale": None,
                "approver": None,
                "decided_at": None,
                "recorded_via": None,
                "inputs_fingerprint": {},
            }
        if is_interactive:
            entry["status"] = dec_upd.status
            entry["recorded_via"] = "interactive-tty"
            entry["inputs_fingerprint"] = dict(scope_fp) if dec_upd.status != "NOT_RUN" else {}
        else:
            entry["status"] = "NOT_RUN"
            entry["recorded_via"] = "non-interactive"
            entry["inputs_fingerprint"] = {}
        entry["decision"] = dec_upd.decision
        entry["rationale"] = dec_upd.rationale
        entry["approver"] = dec_upd.approver
        entry["decided_at"] = utc_now_iso()
        human_map[dec_upd.gate_id] = entry

    human_decisions = list(human_map.values())

    overall_status = aggregate_overall_status(deterministic, semantic, human_decisions, stale=False)
    evidence: dict[str, Any] = {
        "schema_version": "1.0",
        "task_id": state["task_id"],
        "generated_at": utc_now_iso(),
        "git_head": get_git_head(root),
        "working_tree_dirty": is_working_tree_dirty(root),
        "profile": config.profile,
        "route_path": state["route"]["path"],
        "overall_status": overall_status,
        "stale": False,
        "policy_overrides_digest": config.policy_overrides_digest,
        "deterministic": deterministic,
        "semantic": semantic,
        "human_decisions": human_decisions,
    }
    ev_path = save_evidence(root, evidence)

    ev_rel_path = to_posix_rel(ev_path, root)
    state["latest_evidence_path"] = ev_rel_path
    verify_phase_id = "validate" if state["route"]["path"] == "DEEP" else "verify"
    if overall_status == "PASS":
        if state["route"]["path"] == "FAST":
            for phase in state["phases"]:
                if phase["id"] != verify_phase_id and phase.get("status") == "pending":
                    phase["status"] = "skipped"
                    phase["invalidation_reason"] = None
        complete_phase(
            root,
            config,
            state,
            verify_phase_id,
            evidence=[f"verification_passed:{ev_rel_path}"],
        )
    else:
        for phase in state["phases"]:
            if phase["id"] == verify_phase_id:
                phase["status"] = "in_progress" if overall_status in ("PARTIAL", "FAIL") else "pending"
                phase["completed_at"] = None
                phase["invalidation_reason"] = f"verification status is {overall_status}"
    save_task_state(root, state)

    return evidence

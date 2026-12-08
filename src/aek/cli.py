"""AEK lightweight Python CLI."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aek import __version__
from aek.adapters import (
    SUPPORTED_ADAPTERS,
    all_adapters,
    capability_errors,
    get_adapter,
)
from aek.adapters.base import ConflictError, Diagnostic
from aek.core.config import (
    DEFAULT_ADAPTERS,
    ConfigError,
    ensure_aek_gitignore,
    project_config_path,
)
from aek.core.config import (
    load_project_config as load_base_project_config,
)
from aek.core.runs import RUN_EXIT_CODES, execute_run, load_run_status, record_decision
from aek.core.schemas import SchemaValidationError
from aek.core.state import TaskStateError
from aek.improve.cli import register as register_improve
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.gates import (
    evaluate_evidence_staleness,
    load_evidence,
    run_verify,
)
from aek.packs.engineering.profiles import BUILTIN_PROFILES
from aek.packs.engineering.router import RoutingInputs, classify_and_route
from aek.packs.engineering.state import (
    complete_phase,
    create_or_update_task_state,
    detect_and_apply_escalations,
    evaluate_phase_staleness,
    load_task_state,
    save_task_state,
)
from aek.packs.engineering.workflows import WORKFLOW_NAMES, summarize_workflow_progress
from aek.quality.gates import (
    HumanDecisionUpdate,
    SemanticUpdate,
    aggregate_overall_status,
    exit_code_for_status,
)

if TYPE_CHECKING:
    from aek.core.packs import ResolvedPack


def _slugify_task_id(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", text.strip().lower()).strip(".-_")
    if not slug:
        return "task"
    return slug[:48]


def _default_task_id(intent: str, title: str | None) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    if title:
        return f"{_slugify_task_id(title)}-{stamp}"[:64]
    return f"{intent}-{stamp}"[:64]


def _parse_kv_status(raw: str) -> tuple[str, str]:
    if "=" not in raw:
        raise ValueError(f"Expected ID=STATUS format, got '{raw}'")
    gate_id, status = raw.split("=", 1)
    gate_id = gate_id.strip()
    status = status.strip().upper()
    if not gate_id or not status:
        raise ValueError(f"Expected non-empty ID=STATUS, got '{raw}'")
    return gate_id, status


def _cmd_init(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    cfg_path = project_config_path(repo_root)

    if cfg_path.is_file() and not args.force:
        config = load_project_config(repo_root, for_adapters=True)
        conflicts: list[str] = []
        if args.name is not None and args.name != config.project_name:
            conflicts.append(f"--name '{args.name}' != existing '{config.project_name}'")
        if args.profile is not None and args.profile != config.profile:
            conflicts.append(f"--profile '{args.profile}' != existing '{config.profile}'")
        if args.adapter is not None and list(args.adapter) != config.adapters:
            conflicts.append(f"--adapter {args.adapter} != existing {config.adapters}")
        if conflicts:
            print(
                f"Error: {cfg_path} already exists with conflicting settings ({'; '.join(conflicts)}). "
                "Pass --force to overwrite .aek/project.yaml.",
                file=sys.stderr,
            )
            return 1
        if errors := capability_errors(config):
            raise ConfigError(" ".join(error.message for error in errors))
        ensure_aek_gitignore(repo_root, bool(config.effective_policy.get("commit_evidence", False)))
        print(f"AEK already initialized at {cfg_path} (preserved).")
    else:
        profile = args.profile or "standard"
        adapters = list(args.adapter) if args.adapter else list(DEFAULT_ADAPTERS)
        data = build_default_project_config(
            repo_root,
            name=args.name,
            profile=profile,
            adapters=adapters,
        )
        write_project_config(repo_root, data)
        config = load_project_config(repo_root)
        ensure_aek_gitignore(repo_root, bool(config.effective_policy.get("commit_evidence", False)))
        action = "Overwrote" if args.force and cfg_path.is_file() else "Initialized"
        print(f"{action} {cfg_path} (profile={config.profile}, checks={len(config.checks)}).")

    if not args.no_sync:
        for adapter_name in config.adapters:
            adapter = get_adapter(adapter_name)
            report = adapter.apply_sync(config, repo_root)
            print(
                f"sync[{adapter.name}]: changed={len(report.changed)} unchanged={len(report.unchanged)}"
            )

    return 0


def _cmd_sync(args: argparse.Namespace) -> int:
    from aek.adapters.antigravity import SKILLS_ENTRY_PATH
    from aek.adapters.base import MANAGED_SKILL_MARKER, bundled_skill_text
    from aek.adapters.claude_code import CLAUDE_SKILLS_DIR
    from aek.adapters.codex import CODEX_SKILLS_DIR
    from aek.adapters.copilot import COPILOT_SKILLS_DIR
    from aek.core.io import atomic_write_text, ensure_repo_contained_path

    repo_root = Path(args.repo).resolve()

    if args.remove:
        if project_config_path(repo_root).is_file():
            config = load_project_config(repo_root, for_adapters=True)
            adapters = [get_adapter(name) for name in config.adapters]
        else:
            adapters = all_adapters()
        for adapter in adapters:
            if args.dry_run:
                print(f"dry-run remove[{adapter.name}]: would remove AEK-managed blocks/entries only.")
            else:
                report = adapter.remove_sync(repo_root)
                print(
                    f"remove[{adapter.name}]: changed={report.changed} removed={report.removed}"
                )
        return 0

    config = load_project_config(repo_root, for_adapters=True)
    if errors := capability_errors(config):
        raise ConfigError(" ".join(error.message for error in errors))
    # Existing adapters stage bundled skills and retain any selected skill IDs.
    # Project manifest sources into the same managed directories.
    skill_dirs = {
        "antigravity": SKILLS_ENTRY_PATH,
        "claude-code": CLAUDE_SKILLS_DIR,
        "codex": CODEX_SKILLS_DIR,
        "copilot": COPILOT_SKILLS_DIR,
    }
    pack_targets: dict[str, list[tuple[str, Path, str, str]]] = {}
    for name, source in config.pack_skills.items():
        if bundled_skill_text(name) is not None:
            raise ConfigError(f"Pack skill '{name}' conflicts with a bundled skill.")
        try:
            body = source.read_text(encoding="utf-8").rstrip("\n")
        except (OSError, UnicodeError) as exc:
            raise ConfigError(f"Cannot read pack skill '{name}': {exc}") from exc
        rendered = f"{body}\n\n{MANAGED_SKILL_MARKER}\n"
        for adapter_name in config.adapters:
            if adapter_name not in skill_dirs:
                continue
            rel_target = f"{skill_dirs[adapter_name]}/{name}/SKILL.md"
            target = ensure_repo_contained_path(repo_root, rel_target, label=rel_target)
            action = "stage"
            if target.exists():
                if not target.is_file():
                    raise ConflictError(f"Pack skill target is not a file: {target}")
                existing = target.read_text(encoding="utf-8")
                if MANAGED_SKILL_MARKER not in existing:
                    raise ConflictError(f"Refusing to overwrite user-owned skill at {target}.")
                action = "noop" if existing == rendered else "update"
            pack_targets.setdefault(adapter_name, []).append((rel_target, target, rendered, action))

    for adapter_name in config.adapters:
        adapter = get_adapter(adapter_name)
        targets = pack_targets.get(adapter_name, [])
        if args.dry_run:
            ops = adapter.plan_sync(config, repo_root)
            for op in ops:
                print(f"dry-run[{adapter.name}] {op.action}: {op.path} ({op.details})")
            for rel_target, _, _, action in targets:
                print(f"dry-run[{adapter.name}] {action}: {rel_target} (pack skill projection)")
        else:
            report = adapter.apply_sync(config, repo_root)
            for rel_target, target, rendered, action in targets:
                if action == "noop":
                    report.unchanged.append(rel_target)
                else:
                    atomic_write_text(target, rendered)
                    report.changed.append(rel_target)
            print(
                f"sync[{adapter.name}]: changed={report.changed} unchanged={report.unchanged}"
            )
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    diags: list[Diagnostic] = []
    caps_list: list[dict[str, Any]] = []

    try:
        config = load_project_config(repo_root, for_adapters=True)
        diags.append(Diagnostic("ok", "config", f".aek/project.yaml valid (profile={config.profile})."))
        diags.extend(capability_errors(config))
    except (ConfigError, SchemaValidationError) as exc:
        diags.append(Diagnostic("error", "config", str(exc)))
        if args.json:
            print(
                json.dumps(
                    {
                        "healthy": False,
                        "diagnostics": [d.__dict__ for d in diags],
                        "adapters": caps_list,
                    },
                    indent=2,
                )
            )
        else:
            for d in diags:
                print(f"[{d.level.upper()}] {d.component}: {d.message}")
        return 1

    policy = config.effective_policy
    required_kinds = set(policy.get("required_check_kinds", []))
    configured_kinds = {c["kind"] for c in config.checks}
    not_app_kinds = set(config.not_applicable_kinds)

    if not config.checks:
        level = "error" if policy.get("require_all_policy_kinds_configured") else "warn"
        diags.append(
            Diagnostic(
                level,
                "checks",
                "No deterministic checks configured in .aek/project.yaml; code verification will report NOT_RUN.",
            )
        )
    else:
        diags.append(Diagnostic("ok", "checks", f"{len(config.checks)} deterministic check(s) configured."))

    if policy.get("require_all_policy_kinds_configured"):
        missing = sorted(required_kinds - configured_kinds - not_app_kinds)
        if missing:
            diags.append(
                Diagnostic(
                    "error",
                    "policy",
                    f"Profile '{config.profile}' missing required check kinds: {', '.join(missing)}.",
                )
            )

    if config.check_waiver:
        diags.append(
            Diagnostic(
                "warn",
                "policy",
                f"Active check_waiver for keys {config.check_waiver['waived_keys']} "
                f"approved by {config.check_waiver['approver']} "
                f"(digest={config.policy_overrides_digest}).",
            )
        )

    for adapter_name in config.adapters:
        adapter = get_adapter(adapter_name)
        caps = adapter.capabilities()
        caps_list.append(caps.__dict__)
        diags.extend(adapter.doctor_check(config, repo_root))

    has_error = any(d.level == "error" for d in diags)
    if args.json:
        print(
            json.dumps(
                {
                    "healthy": not has_error,
                    "diagnostics": [d.__dict__ for d in diags],
                    "adapters": caps_list,
                },
                indent=2,
            )
        )
    else:
        for d in diags:
            print(f"[{d.level.upper()}] {d.component}: {d.message}")
        for cap in caps_list:
            print(
                f"adapter={cap['adapter']} status={cap['verification_status']} "
                f"(rules={cap['rules']}, skills={cap['skills']}, hooks={cap['hooks']})"
            )

    return 1 if has_error else 0


def _cmd_plan(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    config = load_project_config(repo_root, require_engineering=True)
    task_id = args.task or _default_task_id(args.intent, args.title)

    inputs = RoutingInputs(
        intent=args.intent,
        target_files=list(args.files or []),
        technical_uncertainty=args.uncertainty,
        cross_boundary=bool(args.cross_boundary),
        security_impact=bool(args.security_impact),
        breaking_change=bool(args.breaking_change),
        irreversible_change=bool(args.irreversible_change),
        architectural_redesign=bool(args.architectural_redesign),
        path_override=args.path,
    )
    decision = classify_and_route(config, inputs)
    state = create_or_update_task_state(
        repo_root,
        config,
        task_id=task_id,
        title=args.title,
        inputs=inputs,
        decision=decision,
    )

    if args.complete_phase:
        for phase_id in args.complete_phase:
            complete_phase(repo_root, config, state, phase_id, evidence=args.evidence)
        save_task_state(repo_root, state)

    if args.json:
        print(json.dumps(state, indent=2))
    else:
        progress = summarize_workflow_progress(state)
        print(f"task_id: {state['task_id']} | workflow: {state['intent']}")
        print(
            f"route: {state['route']['path']} "
            f"(complexity={state['classification']['complexity']}, risk={state['classification']['risk']})"
        )
        print(f"skills: {', '.join(state['route']['selected_skills']) or 'none'}")
        print(f"phases: {' -> '.join(p['id'] + ':' + p['status'] for p in state['phases'])}")
        if progress["next_step"]:
            req_ev = ", ".join(progress["next_step_required_evidence"]) or "none"
            print(
                f"next_step: {progress['next_step']} — {progress['next_step_objective']} "
                f"(required_evidence: {req_ev})"
            )
        print(f"context_pointers ({len(state['context_manifest']['pointers'])}):")
        for ptr in state["context_manifest"]["pointers"]:
            print(f"  - {ptr['path']} ({ptr['size_bytes']} B): {ptr['reason']}")

    return 0


def is_interactive_tty() -> bool:
    """Return True only when both stdin and stdout are attached to a live TTY."""
    return bool(sys.stdin.isatty() and sys.stdout.isatty())


def _print_evidence_summary(evidence: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(evidence, indent=2))
        return
    print(
        f"task_id: {evidence['task_id']} | route: {evidence['route_path']} | "
        f"overall_status: {evidence['overall_status']}"
    )
    for item in evidence["deterministic"]:
        tag = "cached" if item["cached"] else "ran"
        print(f"  [det] {item['id']} ({item['kind']}, req={item['required']}): {item['status']} ({tag})")
    for item in evidence["semantic"]:
        print(f"  [sem] {item['id']} (req={item['required']}): {item['status']}")
    for item in evidence["human_decisions"]:
        via = f", via={item['recorded_via']}" if item.get("recorded_via") else ""
        print(f"  [hum] {item['id']} ({item['trigger']}, req={item['required']}{via}): {item['status']}")


def _cmd_verify(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    config = load_project_config(repo_root, require_engineering=True)
    state = load_task_state(repo_root, args.task)

    semantic_updates: list[SemanticUpdate] = []
    for raw_item in args.record_semantic or []:
        gid, status = _parse_kv_status(raw_item)
        semantic_updates.append(
            SemanticUpdate(
                gate_id=gid,
                status=status,
                reviewer=args.reviewer,
                evidence_refs=tuple(args.evidence_ref or ()),
                notes=args.notes,
            )
        )

    evidence = run_verify(
        repo_root,
        config,
        state,
        no_cache=bool(args.no_cache),
        semantic_updates=semantic_updates,
    )
    _print_evidence_summary(evidence, as_json=bool(args.json))
    if not args.json:
        progress = summarize_workflow_progress(state)
        print(
            f"workflow: {progress['workflow']} | "
            f"steps: {progress['completed_steps']}/{progress['total_steps']} completed"
        )
    return exit_code_for_status(evidence["overall_status"])


def _prompt_line(stream: Any, prompt: str) -> str:
    stream.write(prompt)
    stream.flush()
    return input()


def _cmd_approve(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    config = load_project_config(repo_root, require_engineering=True)
    state = load_task_state(repo_root, args.task)

    interactive = is_interactive_tty()
    if interactive:
        out = sys.stderr if args.json else sys.stdout
        print(
            f"Human approval gate '{args.gate}' for task '{state['task_id']}' "
            f"(route={state['route']['path']})",
            file=out,
        )
        decision = args.decision
        rationale = args.rationale
        approver = args.approver
        if args.status == "PASS":
            if not (decision and decision.strip()):
                decision = _prompt_line(out, "Decision summary: ")
            if not (rationale and rationale.strip()):
                rationale = _prompt_line(out, "Rationale: ")
            if not (approver and approver.strip()):
                approver = _prompt_line(out, "Approver: ")
        confirm = _prompt_line(out, f"Confirm recording gate '{args.gate}' as {args.status}? [y/N]: ")
        if confirm.strip().lower() not in ("y", "yes"):
            print("Approval aborted by user; no decision recorded.", file=sys.stderr)
            return 1
        upd = HumanDecisionUpdate(
            gate_id=args.gate,
            status=args.status,
            decision=decision,
            rationale=rationale,
            approver=approver,
            recorded_via="interactive-tty",
        )
    else:
        print(
            f"Warning: non-interactive shell detected; recording '{args.gate}' with "
            "recorded_via='non-interactive' and status='NOT_RUN' (PASS requires an interactive TTY). "
            "Note: an agent with shell/PTY access can still forge an interactive prompt; real "
            "enforcement requires a human-signed Git commit or cryptographic signature.",
            file=sys.stderr,
        )
        upd = HumanDecisionUpdate(
            gate_id=args.gate,
            status=args.status,
            decision=args.decision,
            rationale=args.rationale,
            approver=args.approver,
            recorded_via="non-interactive",
        )

    evidence = run_verify(
        repo_root,
        config,
        state,
        decision_updates=[upd],
    )
    _print_evidence_summary(evidence, as_json=bool(args.json))
    return exit_code_for_status(evidence["overall_status"])


def _cmd_status(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    config = load_project_config(repo_root, require_engineering=True)
    state = load_task_state(repo_root, args.task)

    escalations = detect_and_apply_escalations(repo_root, config, state)
    if args.complete_phase:
        for phase_id in args.complete_phase:
            complete_phase(repo_root, config, state, phase_id, evidence=args.evidence)

    stale_phases = evaluate_phase_staleness(repo_root, config, state)
    if escalations or stale_phases or args.complete_phase:
        save_task_state(repo_root, state)

    evidence = load_evidence(repo_root, state["task_id"])
    ev_stale = False
    ev_stale_reasons: list[str] = []
    live_overall = "NOT_RUN"
    if evidence is not None:
        ev_stale, ev_stale_reasons = evaluate_evidence_staleness(repo_root, config, state, evidence)
        live_overall = aggregate_overall_status(
            evidence["deterministic"],
            evidence["semantic"],
            evidence["human_decisions"],
            stale=ev_stale,
        )

    workflow_progress = summarize_workflow_progress(state)
    payload = {
        "task_id": state["task_id"],
        "intent": state["intent"],
        "profile": state["profile"],
        "route_path": state["route"]["path"],
        "complexity": state["classification"]["complexity"],
        "risk": state["classification"]["risk"],
        "selected_skills": state["route"]["selected_skills"],
        "escalations": state.get("escalations", []),
        "phases": state["phases"],
        "stale_phases": stale_phases,
        "workflow_progress": workflow_progress,
        "evidence_status": live_overall,
        "evidence_stale": ev_stale,
        "evidence_stale_reasons": ev_stale_reasons,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"task_id: {payload['task_id']} | workflow: {payload['intent']} | "
            f"route: {payload['route_path']} "
            f"(complexity={payload['complexity']}, risk={payload['risk']})"
        )
        print(f"skills: {', '.join(payload['selected_skills']) or 'none'}")
        print(
            f"workflow_progress: {workflow_progress['completed_steps']}/"
            f"{workflow_progress['total_steps']} steps completed"
        )
        if escalations:
            print(f"escalations_triggered: {len(escalations)} (latest={escalations[-1]['from_path']}->{escalations[-1]['to_path']})")
        for phase in state["phases"]:
            suffix = f" ({phase['invalidation_reason']})" if phase.get("invalidation_reason") else ""
            ev_count = len(phase.get("evidence", []))
            ev_tag = f" [evidence={ev_count}]" if ev_count else ""
            print(f"  - {phase['id']}: {phase['status']}{ev_tag}{suffix}")
        if workflow_progress["next_step"]:
            req_ev = ", ".join(workflow_progress["next_step_required_evidence"]) or "none"
            print(
                f"next_step: {workflow_progress['next_step']} — "
                f"{workflow_progress['next_step_objective']} (required_evidence: {req_ev})"
            )
        print(f"evidence: {live_overall} (stale={ev_stale})")
        for reason in ev_stale_reasons:
            print(f"  * stale: {reason}")

    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    if args.heldout_repo is None:
        return _execute_eval(args)
    from aek.improve.heldout import HELDOUT_WITHHELD, operator_paths

    try:
        check = operator_paths(Path(args.heldout_repo))
        if not args.output and not args.validate:
            raise ValueError(HELDOUT_WITHHELD)
        return _execute_eval(args, check_path=check)
    except Exception:  # noqa: BLE001 - private CLI errors must not disclose operator inputs
        # Private input, runner and grader diagnostics can contain held-out content.
        raise ValueError(HELDOUT_WITHHELD) from None


def _execute_eval(args: argparse.Namespace, *, check_path: Callable[[Path], Path] | None = None) -> int:
    from aek.eval.harness import run_eval
    from aek.eval.runners import get_runner
    from aek.eval.spec import HeldConstantControls, load_fixture_spec, validate_arms
    from aek.eval.validate import validate_eval_run_file

    if args.validate:
        path = Path(args.validate)
        data = validate_eval_run_file(check_path(path) if check_path else path)
        if check_path or data.get("operator_only"):
            print("VALID operator-only eval run.")
            return 0
        print(
            f"VALID eval-run: run_id={data['run_id']} run_mode={data['run_mode']} "
            f"trials={len(data['trials'])}"
        )
        return 0

    if not args.fixture:
        print(
            "NOT_RUN: Provide --fixture <manifest> to execute paired A/B evals, "
            "or --validate <eval-run.json> to validate an existing report.",
            file=sys.stderr,
        )
        return 2

    if args.trials_per_arm < 1:
        raise ValueError("--trials-per-arm must be >= 1.")
    if args.timeout < 1:
        raise ValueError("--timeout must be >= 1.")
    if args.max_turns is not None and args.max_turns < 1:
        raise ValueError("--max-turns must be >= 1.")
    if args.budget_limit_usd is not None and args.budget_limit_usd < 0:
        raise ValueError("--budget-limit-usd must be >= 0.")

    fixture = load_fixture_spec(Path(args.fixture), check_path=check_path or Path.resolve)
    arms = validate_arms(args.arm)
    profile = args.profile or fixture.default_profile
    adapter = args.adapter or fixture.default_adapter
    if profile not in BUILTIN_PROFILES:
        raise ValueError(f"Unsupported profile '{profile}'. Choices: {', '.join(BUILTIN_PROFILES)}")
    if adapter not in SUPPORTED_ADAPTERS:
        raise ValueError(f"Unsupported adapter '{adapter}'. Choices: {', '.join(SUPPORTED_ADAPTERS)}")

    from aek.eval.execution import DockerIsolation

    isolation = None
    if args.dry_run:
        run_mode = "DRY_RUN"
        runner = None
        agent_version = None
        model_id = args.model or "dry-run"
    else:
        run_mode = "REAL"
        if args.agent in ("antigravity", "claude-code") and not args.model:
            print(
                f"NOT_RUN: --model is required for REAL eval runs with --agent {args.agent}.",
                file=sys.stderr,
            )
            return 2
        runner = get_runner(args.agent, agent_cmd=args.agent_cmd)
        if args.permissions == "dangerously-skip-permissions" and not args.allow_unsafe_permissions:
            raise ValueError("Permission bypass requires --allow-unsafe-permissions.")
        if args.sandbox_image:
            isolation = DockerIsolation(args.sandbox_image)
        elif not args.allow_unisolated or check_path:
            raise ValueError("REAL eval requires --sandbox-image; only trusted local fixtures may use --allow-unisolated.")
        if isolation is None and not runner.is_available():
            print(
                f"NOT_RUN: Agent CLI for '{args.agent}' is not available on PATH.",
                file=sys.stderr,
            )
            return 2
        agent_version = f"image:{isolation.image}" if isolation else runner.detect_version()
        model_id = args.model or "custom"

    controls = HeldConstantControls(
        agent_name=args.agent,
        agent_version=agent_version,
        model_id=model_id,
        reasoning_effort=args.effort,
        tool_permissions=args.permissions,
        aek_version=__version__,
        timeout_seconds=args.timeout,
        max_turns=args.max_turns,
        budget_limit_usd=args.budget_limit_usd,
        trials_per_arm=args.trials_per_arm,
    )

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_id = args.run_id or f"eval-{stamp}"
    output_dir = Path(args.output) if args.output else (Path.cwd() / ".aek-eval-runs" / run_id)

    result = run_eval(
        fixture=fixture,
        controls=controls,
        arms=arms,
        run_mode=run_mode,
        runner=runner,
        output_dir=output_dir,
        private_path=check_path,
        isolation=isolation,
        allow_unisolated=args.allow_unisolated,
        allow_unsafe_permissions=args.allow_unsafe_permissions,
        profile=profile,
        adapter=adapter,
        task_ids=args.task,
        run_id=run_id,
    )

    if check_path:
        print("Operator-only eval run recorded.")
    elif args.json:
        print(
            json.dumps(
                {
                    "eval_run_path": str(result.eval_run_path),
                    "report_path": str(result.report_path),
                    "summary": result.summary,
                    "eval_run": result.eval_run,
                },
                indent=2,
            )
        )
    else:
        print(
            f"run_id: {result.eval_run['run_id']} | run_mode: {run_mode} | "
            f"trials: {len(result.eval_run['trials'])}"
        )
        print(f"eval_run_json: {result.eval_run_path}")
        print(f"eval_report_md: {result.report_path}")
        for arm, arm_stat in result.summary["arms"].items():
            print(
                f"  [{arm}] accept={arm_stat['acceptance_pass_rate'] * 100:.1f}% "
                f"first_pass={arm_stat['first_pass_success_rate'] * 100:.1f}% "
                f"unsup_claims={arm_stat['unsupported_claims_total']} "
                f"wall_mean={arm_stat['wall_clock_seconds']['mean']:.2f}s "
                f"ctx_bytes={arm_stat['context_injected_bytes_mean']}"
            )
    return 0


def _resolve_run_pack(root: Path, pack_id: str) -> tuple[ResolvedPack, dict[str, ResolvedPack]]:
    from aek.core.packs import resolve_enabled_packs

    config = load_base_project_config(root)
    packs = {pack.manifest.id: pack for pack in resolve_enabled_packs(root, config)}
    if pack_id in packs:
        return packs[pack_id], packs
    raise ValueError(f"Unknown or disabled pack '{pack_id}'.")


def _cmd_run(args: argparse.Namespace) -> int:
    pack_id, separator, workflow = args.workflow.partition(":")
    if not separator or not pack_id or not workflow or ":" in workflow:
        raise ValueError("--workflow must have the form <pack-id>:<workflow>.")
    root = Path(args.repo).resolve()
    pack, packs = _resolve_run_pack(root, pack_id)
    state = execute_run(
        root, pack, workflow, args.run, agent_done=args.agent_done,
        packs=packs,
    )
    print(json.dumps(state, indent=2))
    return RUN_EXIT_CODES[state["status"]]


def _cmd_run_status(args: argparse.Namespace) -> int:
    state = load_run_status(Path(args.repo).resolve(), args.run)
    print(json.dumps(state, indent=2))
    return 0 if state["status"] == "running" else RUN_EXIT_CODES[state["status"]]


def _cmd_decide(args: argparse.Namespace) -> int:
    root = Path(args.repo).resolve()
    current = load_run_status(root, args.run)
    pack, packs = _resolve_run_pack(root, current["pack_id"])
    state = record_decision(
        root, pack, current["workflow"], args.run, args.step, args.decision, args.by, args.note, packs=packs,
    )
    print(json.dumps(state, indent=2))
    return RUN_EXIT_CODES["rejected"] if state["status"] == "rejected" else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aek",
        description="AI Engineering Kit (AEK) — adaptive file-first engineering & quality harness.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="Initialize .aek/project.yaml and project enabled adapters.")
    p_init.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_init.add_argument("--name", default=None, help="Project name (default: directory name)")
    p_init.add_argument("--profile", choices=BUILTIN_PROFILES, default=None, help="Governance profile")
    p_init.add_argument("--adapter", action="append", choices=list(SUPPORTED_ADAPTERS), default=None, help="Enabled adapter(s)")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing .aek/project.yaml")
    p_init.add_argument("--no-sync", action="store_true", help="Skip adapter sync during init")
    p_init.set_defaults(func=_cmd_init)

    # sync
    p_sync = sub.add_parser("sync", help="Project canonical config into enabled agent adapters.")
    p_sync.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_sync.add_argument("--dry-run", action="store_true", help="Show planned changes without writing")
    p_sync.add_argument("--remove", action="store_true", help="Cleanly remove AEK-managed blocks/entries")
    p_sync.set_defaults(func=_cmd_sync)

    # doctor
    p_doc = sub.add_parser("doctor", help="Validate config, adapter drift, budgets, and skill staging.")
    p_doc.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_doc.add_argument("--json", action="store_true", help="Output JSON diagnostics")
    p_doc.set_defaults(func=_cmd_doctor)

    # plan
    p_plan = sub.add_parser("plan", help="Classify task, route FAST/STANDARD/DEEP, select skill & pointers.")
    p_plan.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_plan.add_argument("--task", default=None, help="Explicit task ID (creates or resumes)")
    p_plan.add_argument("--intent", choices=list(WORKFLOW_NAMES), default="feature")
    p_plan.add_argument("--title", default=None, help="Short task title")
    p_plan.add_argument("--files", nargs="*", default=[], help="Target repo-relative file paths")
    p_plan.add_argument("--uncertainty", choices=["low", "medium", "high"], default="low")
    p_plan.add_argument("--cross-boundary", action="store_true")
    p_plan.add_argument("--security-impact", action="store_true")
    p_plan.add_argument("--breaking-change", action="store_true")
    p_plan.add_argument("--irreversible-change", action="store_true")
    p_plan.add_argument("--architectural-redesign", action="store_true")
    p_plan.add_argument("--path", choices=["FAST", "STANDARD", "DEEP"], default=None, help="Escalate route path")
    p_plan.add_argument("--complete-phase", action="append", default=None, help="Mark phase completed")
    p_plan.add_argument("--evidence", action="append", default=None, help="Evidence reference recorded on completed phase")
    p_plan.add_argument("--json", action="store_true", help="Output task state JSON")
    p_plan.set_defaults(func=_cmd_plan)

    # verify
    p_ver = sub.add_parser("verify", help="Run deterministic checks and fail-closed gate aggregation.")
    p_ver.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_ver.add_argument("--task", default=None, help="Task ID (defaults to latest active task)")
    p_ver.add_argument(
        "--strict", "--no-cache", dest="no_cache", action="store_true",
        help="Run every applicable deterministic check without reusing cached evidence",
    )
    p_ver.add_argument("--record-semantic", action="append", default=None, help="Record semantic gate (ID=STATUS)")
    p_ver.add_argument("--reviewer", default=None, help="Reviewer identifier for semantic update")
    p_ver.add_argument("--evidence-ref", action="append", default=None, help="Evidence reference (e.g. file:line)")
    p_ver.add_argument("--notes", default=None, help="Semantic review notes")
    p_ver.add_argument("--json", action="store_true", help="Output evidence JSON")
    p_ver.set_defaults(func=_cmd_verify)

    # approve
    p_app = sub.add_parser(
        "approve",
        help="Record a human decision for a governance gate (requires interactive TTY for PASS).",
        description=(
            "Record a human decision for a required governance gate. Requires an interactive TTY "
            "confirmation for PASS; non-interactive calls are recorded with recorded_via='non-interactive' "
            "and treated as NOT_RUN. Honest limitation: an agent with shell/PTY access can still forge an "
            "interactive prompt; real enforcement requires a human-signed Git commit or external signature."
        ),
    )
    p_app.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_app.add_argument("--task", default=None, help="Task ID (defaults to latest active task)")
    p_app.add_argument("--gate", required=True, help="Human decision gate ID (e.g. sensitive_path, breaking_change)")
    p_app.add_argument(
        "--status",
        choices=["PASS", "FAIL", "NOT_RUN", "NOT_APPLICABLE"],
        default="PASS",
        help="Decision status (default: PASS)",
    )
    p_app.add_argument("--decision", default=None, help="Human decision summary")
    p_app.add_argument("--rationale", default=None, help="Human decision rationale")
    p_app.add_argument("--approver", default=None, help="Human approver name")
    p_app.add_argument("--json", action="store_true", help="Output evidence JSON")
    p_app.set_defaults(func=_cmd_approve)

    # status
    p_stat = sub.add_parser("status", help="Show task state, live SHA-256 staleness, and scope escalations.")
    p_stat.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_stat.add_argument("--task", default=None, help="Task ID (defaults to latest active task)")
    p_stat.add_argument("--complete-phase", action="append", default=None, help="Mark phase completed")
    p_stat.add_argument("--evidence", action="append", default=None, help="Evidence reference recorded on completed phase")
    p_stat.add_argument("--json", action="store_true", help="Output status JSON")
    p_stat.set_defaults(func=_cmd_status)

    p_run = sub.add_parser("run", help="Execute or resume a resolved pack workflow.")
    p_run.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_run.add_argument("--run", required=True, help="Run ID")
    p_run.add_argument("--workflow", required=True, help="Pack and workflow as <pack-id>:<workflow>")
    p_run.add_argument("--agent-done", metavar="STEP", help="Confirm outputs for the waiting agent step")
    p_run.set_defaults(func=_cmd_run)

    p_run_status = sub.add_parser("run-status", help="Print saved run state and return its exit code (0 while running).")
    p_run_status.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_run_status.add_argument("--run", required=True, help="Run ID")
    p_run_status.set_defaults(func=_cmd_run_status)

    p_decide = sub.add_parser("decide", help="Record a decision for a waiting run.")
    p_decide.add_argument("-C", "--repo", default=".", help="Target repository directory (default: .)")
    p_decide.add_argument("--run", required=True, help="Run ID")
    p_decide.add_argument("--step", required=True, help="Decision step ID")
    p_decide.add_argument("--decision", required=True, choices=["approve", "reject"])
    p_decide.add_argument("--by", required=True, help="Identity to record with the decision")
    p_decide.add_argument("--note", help="Optional decision note")
    p_decide.set_defaults(func=_cmd_decide)

    # eval
    p_eval = sub.add_parser(
        "eval",
        help="Run paired A/B evals (native vs. AEK / ablations) or validate an eval-run JSON.",
    )
    p_eval.add_argument("--validate", default=None, help="Path to eval-run JSON file to schema-validate")
    p_eval.add_argument("--fixture", default=None, help="Path to eval-fixture manifest file or directory")
    p_eval.add_argument("--task", action="append", default=None, help="Task ID(s) to run (default: all)")
    p_eval.add_argument(
        "--arm",
        action="append",
        choices=["native", "aek", "ablation:no-routing", "ablation:no-skills", "ablation:no-gates"],
        default=None,
        help="Arm(s) to evaluate (default: native and aek)",
    )
    p_eval.add_argument("--trials-per-arm", type=int, default=1, help="Trials per (task, arm) (>=3 recommended)")
    p_eval.add_argument("--dry-run", action="store_true", help="Validate fixture isolation/setup without invoking an agent")
    p_eval.add_argument(
        "--agent",
        choices=["antigravity", "claude-code", "custom"],
        default="antigravity",
        help="Agent runner to invoke in REAL mode (default: antigravity)",
    )
    p_eval.add_argument(
        "--agent-cmd",
        default=None,
        help="Command template for --agent custom (supports {prompt_file}, {workspace})",
    )
    p_eval.add_argument("--model", default=None, help="Held-constant model ID across all arms")
    p_eval.add_argument("--effort", default=None, help="Held-constant reasoning effort (e.g. low, medium, high)")
    p_eval.add_argument(
        "--permissions",
        choices=["dangerously-skip-permissions", "accept-edits", "plan"],
        default="plan",
        help="Held-constant agent CLI permission mode (default: plan)",
    )
    boundary = p_eval.add_mutually_exclusive_group()
    boundary.add_argument("--sandbox-image", help="Pinned local Docker Linux image ID for offline isolation")
    boundary.add_argument("--allow-unisolated", action="store_true", help="Run trusted local fixtures on the host")
    p_eval.add_argument("--allow-unsafe-permissions", action="store_true", help="Authorize CLI permission bypass")
    p_eval.add_argument("--profile", choices=BUILTIN_PROFILES, default=None, help="AEK profile override for AEK arms")
    p_eval.add_argument(
        "--adapter",
        choices=list(SUPPORTED_ADAPTERS),
        default=None,
        help="AEK adapter override for AEK arms",
    )
    p_eval.add_argument("--timeout", type=int, default=180, help="Per-trial agent timeout in seconds (default: 180)")
    p_eval.add_argument("--max-turns", type=int, default=None, help="Optional held-constant max turns limit")
    p_eval.add_argument("--budget-limit-usd", type=float, default=None, help="Optional held-constant USD budget limit")
    p_eval.add_argument("--output", default=None, help="Output directory for eval-run.json, eval-report.md, and artifacts")
    p_eval.add_argument("--heldout-repo", help="AEK repository whose worktrees may not contain held-out inputs or outputs")
    p_eval.add_argument("--run-id", default=None, help="Explicit run_id for eval-run.json")
    p_eval.add_argument("--json", action="store_true", help="Print JSON summary to stdout")
    p_eval.set_defaults(func=_cmd_eval)

    # improve (gated self-improvement loop)
    register_improve(sub)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (
        ConfigError,
        ConflictError,
        SchemaValidationError,
        TaskStateError,
        FileNotFoundError,
        ValueError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        if args.command not in {"run", "run-status", "decide"}:
            raise
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

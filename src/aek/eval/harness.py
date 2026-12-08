"""Isolated Git worktree paired A/B trial executor and ablation setup."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aek import __version__ as AEK_VERSION
from aek.adapters import get_adapter
from aek.adapters.antigravity import _remove_skills_json_entry
from aek.adapters.base import (
    BEGIN_MARKER,
    END_MARKER,
    remove_staged_skills,
)
from aek.core.config import (
    ensure_aek_gitignore,
    project_config_path,
)
from aek.core.io import (
    atomic_write_json,
    atomic_write_text,
    quote_command_arg,
    redact_secrets,
)
from aek.eval.execution import (
    DockerIsolation,
    TrialLaunchError,
    isolated_git_env,
    run_git,
    runtime_env,
)
from aek.eval.grading import (
    GradingResult,
    collect_aek_evidence,
    compute_diff_metrics,
    count_unsupported_claims,
    grade_workspace,
    grader_inputs,
    measure_context_injected_bytes,
    reported_gate_status,
)
from aek.eval.report import format_markdown_report, summarize_eval_run
from aek.eval.runners import (
    AgentRunner,
    AgentRunRequest,
    AgentRunResult,
    validate_runner_controls,
)
from aek.eval.source import package_digest, running_package_digest
from aek.eval.spec import (
    EvalFixtureSpec,
    EvalTaskSpec,
    HeldConstantControls,
    check_fixture_git_paths,
    fixture_fingerprint,
    validate_arms,
)
from aek.eval.validate import validate_eval_run
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.router import PATH_PHASES, RoutingDecision, RoutingInputs
from aek.packs.engineering.state import create_or_update_task_state, save_task_state

_RULES_FILES_BY_ADAPTER: dict[str, str] = {
    "antigravity": "AGENTS.md",
    "codex": "AGENTS.md",
    "generic": "AGENTS.md",
    "claude-code": "CLAUDE.md",
    "copilot": ".github/copilot-instructions.md",
}
_ALL_RULES_FILES = ("AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md")
_RUN_ID_SANITIZE_RE = re.compile(r"[^a-zA-Z0-9._-]+")


@dataclass(frozen=True)
class EvalExecutionOutput:
    """Artifacts and aggregated summary produced by ``run_eval``."""

    eval_run: dict[str, Any]
    eval_run_path: Path
    report_path: Path
    summary: dict[str, Any]


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _default_run_id() -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"eval-{stamp}"


def _sanitize_run_id(raw: str) -> str:
    cleaned = _RUN_ID_SANITIZE_RE.sub("-", raw.strip()).strip(".-_")
    if not cleaned or not cleaned[0].isalnum():
        cleaned = f"eval-{cleaned}" if cleaned else _default_run_id()
    return cleaned[:64]


def _verify_base_commit(repo_path: Path, base_commit: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{7,40}", base_commit):
        raise ValueError(f"Invalid base_commit '{base_commit}': expected 7-40 lowercase hex chars.")
    try:
        proc = run_git(repo_path, "rev-parse", "--verify", f"{base_commit}^{{commit}}")
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise ValueError(
            f"Pinned base_commit '{base_commit}' not found in {repo_path}: {detail}"
        ) from exc
    return proc.stdout.strip()


_ISOLATED_ENTRY = """\
if sys.argv.pop(1) == 'setup':
    import json
    from pathlib import Path
    from aek.eval.harness import setup_arm_workspace

    print(json.dumps(setup_arm_workspace(Path.cwd(), *sys.argv[1:])))
else:
    import runpy

    runpy.run_module('aek', run_name='__main__')
"""


def _create_aek_shim_dir(base_tmp: Path, source_root: Path | None = None) -> Path:
    """Create a temporary ``aek`` executable shim pointing to the active AEK source tree."""
    shim_dir = base_tmp / "bin"
    shim_dir.mkdir(parents=True, exist_ok=True)
    src_root = str(source_root or Path(__file__).resolve().parents[2])
    dependency_paths = [str(Path(entry).absolute()) for entry in sys.path if entry]

    # Capture trusted parent import paths before entering the fixture workspace. -I still
    # ignores the trial's environment and working directory. Load the snapshot package first
    # because a parent search path (such as user site-packages) can contain AEK and dependencies.
    entry_path = shim_dir / "eval-entry.py"
    entry_path.write_text(
        f"import sys\nsys.path.insert(0, {src_root!a})\nimport aek\n"
        f"sys.path[1:1] = {dependency_paths!a}\n\n{_ISOLATED_ENTRY}",
        encoding="utf-8", newline="\n",
    )
    py_exe = sys.executable

    if os.name == "nt":
        shim_path = shim_dir / "aek.cmd"
        content = (
            "@echo off\r\n"
            f'{quote_command_arg(py_exe)} -I -B "%~dp0eval-entry.py" cli %*\r\n'
        )
        shim_path.write_text(content, encoding="utf-8", newline="\n")
    else:
        shim_path = shim_dir / "aek"
        quoted_py = quote_command_arg(py_exe)
        quoted_entry = quote_command_arg(str(entry_path))
        content = (
            "#!/bin/sh\n"
            f'exec {quoted_py} -I -B {quoted_entry} cli "$@"\n'
        )
        shim_path.write_text(content, encoding="utf-8", newline="\n")
        shim_path.chmod(stat.S_IRWXU)

    return shim_dir


def _rewrite_rules_block_line(
    workspace: Path,
    adapter: str,
    prefix_to_replace: str,
    replacement_line: str | None,
) -> None:
    rel_path = _RULES_FILES_BY_ADAPTER.get(adapter, "AGENTS.md")
    rules_path = workspace / rel_path
    if not rules_path.is_file():
        return
    text = rules_path.read_text(encoding="utf-8")
    if BEGIN_MARKER not in text or END_MARKER not in text:
        return
    lines = text.splitlines()
    updated: list[str] = []
    for line in lines:
        if line.startswith(prefix_to_replace):
            if replacement_line is not None:
                updated.append(replacement_line)
        else:
            updated.append(line)
    atomic_write_text(rules_path, "\n".join(updated) + "\n")


def _assert_native_clean(workspace: Path) -> None:
    if (workspace / ".aek").exists():
        raise AssertionError(f"Native arm workspace leaked .aek/ directory: {workspace}")
    for rel in _ALL_RULES_FILES:
        path = workspace / rel
        if path.is_file():
            content = path.read_text(encoding="utf-8")
            if BEGIN_MARKER in content or END_MARKER in content:
                raise AssertionError(f"Native arm workspace leaked AEK markers in {rel}")
    skills_json = workspace / ".agents" / "skills.json"
    if skills_json.is_file():
        try:
            data = json.loads(skills_json.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}
        for entry in data.get("entries", []):
            if isinstance(entry, dict) and entry.get("path") == ".aek/skills":
                raise AssertionError("Native arm workspace leaked .aek/skills in .agents/skills.json")


def _commit_arm_setup(workspace: Path, arm: str) -> None:
    porcelain = run_git(workspace, "status", "--porcelain", "-z").stdout
    if not porcelain:
        return
    paths: list[str] = []
    for entry in porcelain.split("\x00"):
        if len(entry) >= 4:
            rel = entry[3:]
            if " -> " in rel:
                rel = rel.split(" -> ", 1)[1]
            if rel:
                paths.append(rel)
    if not paths:
        return
    run_git(workspace, "add", "--", *paths)
    run_git(
        workspace,
        "-c",
        "user.name=AEK Eval",
        "-c",
        "user.email=eval@aek.local",
        "commit",
        "--no-verify",
        "-m",
        f"aek-eval: setup {arm}",
    )


def _apply_aek_init_sync(workspace: Path, profile: str, adapter: str) -> None:
    cfg_path = project_config_path(workspace)
    if not cfg_path.is_file():
        data = build_default_project_config(workspace, profile=profile, adapters=[adapter])
        write_project_config(workspace, data)
    config = load_project_config(workspace)
    ensure_aek_gitignore(workspace, bool(config.effective_policy.get("commit_evidence", False)))
    for adapter_name in config.adapters:
        get_adapter(adapter_name).apply_sync(config, workspace)


def setup_arm_workspace(
    workspace: Path,
    arm: str,
    profile: str,
    adapter: str,
) -> dict[str, Any]:
    """Configure ``workspace`` for ``arm`` and return setup metadata."""
    root = workspace.resolve()
    if arm == "native":
        _assert_native_clean(root)
        return {"arm": arm, "profile": None}

    _apply_aek_init_sync(root, profile=profile, adapter=adapter)

    if arm == "aek":
        _commit_arm_setup(root, arm)
        return {"arm": arm, "profile": profile}

    if arm == "ablation:no-routing":
        _rewrite_rules_block_line(
            root,
            adapter,
            "- **Before editing:**",
            "- **Task workflow:** fixed STANDARD path (adaptive routing disabled for ablation); run `aek verify --task eval-default` before finishing.",
        )
        config = load_project_config(root)
        static_decision = RoutingDecision(
            complexity="medium",
            risk="low",
            path="STANDARD",
            phases=PATH_PHASES["STANDARD"],
            selected_skills=list(config.skills),
            sensitive_paths_matched=[],
            rationale="ablation:no-routing fixed STANDARD baseline",
        )
        state = create_or_update_task_state(
            root,
            config,
            task_id="eval-default",
            title="Ablation fixed baseline",
            inputs=RoutingInputs(intent="feature", target_files=[]),
            decision=static_decision,
        )
        state["context_manifest"]["pointers"] = []
        save_task_state(root, state)
        atomic_write_json(
            root / ".aek" / "ablation.json",
            {"ablation": "no-routing", "disabled_subsystem": "routing"},
        )
        _commit_arm_setup(root, arm)
        return {"arm": arm, "profile": profile}

    if arm == "ablation:no-skills":
        config = load_project_config(root)
        raw = dict(config.raw)
        raw["skills"] = []
        write_project_config(root, raw)
        updated_cfg = load_project_config(root)
        for adapter_name in updated_cfg.adapters:
            get_adapter(adapter_name).apply_sync(updated_cfg, root)

        stage_dir = root / ".aek" / "skills"
        if stage_dir.is_dir():
            shutil.rmtree(stage_dir)

        skills_json = root / ".agents" / "skills.json"
        if skills_json.is_file():
            cleaned, changed = _remove_skills_json_entry(
                skills_json.read_text(encoding="utf-8"), str(skills_json)
            )
            if changed:
                if cleaned is None:
                    skills_json.unlink()
                    agents_dir = root / ".agents"
                    if agents_dir.is_dir() and not any(agents_dir.iterdir()):
                        agents_dir.rmdir()
                else:
                    atomic_write_text(skills_json, cleaned)

        # Ensure directory-based skill projections are removed too.
        from aek.adapters.base import SyncReport

        prune_report = SyncReport(adapter=adapter)
        for rel_dir in (".claude/skills", ".agents/skills", ".github/skills"):
            remove_staged_skills(root, rel_dir, prune_report)

        _rewrite_rules_block_line(
            root,
            adapter,
            "- **Selected skills:**",
            "- **Selected skills:** none (skills disabled for ablation).",
        )
        atomic_write_json(
            root / ".aek" / "ablation.json",
            {"ablation": "no-skills", "disabled_subsystem": "skills"},
        )
        _commit_arm_setup(root, arm)
        return {"arm": arm, "profile": profile}

    if arm == "ablation:no-gates":
        config = load_project_config(root)
        raw = dict(config.raw)
        raw["checks"] = []
        raw["skills"] = [
            s for s in raw.get("skills", []) if s != "aek-verification-before-completion"
        ]
        if config.effective_policy.get("require_all_policy_kinds_configured"):
            raw["not_applicable_kinds"] = list(config.effective_policy.get("required_check_kinds", []))
        write_project_config(root, raw)
        updated_cfg = load_project_config(root)
        for adapter_name in updated_cfg.adapters:
            get_adapter(adapter_name).apply_sync(updated_cfg, root)

        _rewrite_rules_block_line(
            root,
            adapter,
            "- **Verification rule (non-negotiable):**",
            None,
        )
        atomic_write_json(
            root / ".aek" / "ablation.json",
            {"ablation": "no-gates", "disabled_subsystem": "gates"},
        )
        _commit_arm_setup(root, arm)
        return {"arm": arm, "profile": profile}

    raise ValueError(f"Unsupported arm '{arm}'.")


def _cleanup_worktree(repo_path: Path, wt_dir: Path) -> None:
    if wt_dir.exists():
        run_git(repo_path, "worktree", "remove", "--force", str(wt_dir), check=False)
    run_git(repo_path, "worktree", "prune", check=False)
    if wt_dir.exists():
        shutil.rmtree(wt_dir, ignore_errors=True)


def _validate_sandbox_fixture(repo: Path, commit: str) -> None:
    """Host setup accepts data-only checkout trees before launching any container."""
    entries = run_git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).stdout.split("\0")
    for entry in entries:
        if not entry:
            continue
        metadata, path = entry.split("\t", 1)
        if metadata.split(" ", 1)[0] not in ("100644", "100755"):
            raise ValueError("Isolated eval fixture cannot contain Git symlinks or submodules.")
        if path.split("/", 1)[0].casefold().rstrip(" .") == ".aek":
            raise ValueError("Isolated eval fixtures cannot supply executable AEK project configuration.")


def _execute_single_trial(
    *,
    fixture: EvalFixtureSpec,
    task: EvalTaskSpec,
    arm: str,
    trial_index: int,
    profile: str,
    adapter: str,
    run_mode: str,
    controls: HeldConstantControls,
    runner: AgentRunner | None,
    shim_dir: Path,
    artifacts_root: Path,
    private_path: Callable[[Path], Path] | None,
    resolved_base_sha: str,
    isolation: DockerIsolation | None,
    allow_unisolated: bool,
    allow_unsafe_permissions: bool,
) -> dict[str, Any]:
    safe_arm = arm.replace(":", "-")
    art_root_resolved = artifacts_root.resolve()
    trial_art_dir = (art_root_resolved / task.task_id / f"trial-{trial_index}" / safe_arm).resolve()
    try:
        trial_art_dir.relative_to(art_root_resolved)
    except ValueError as exc:
        raise ValueError(f"Trial artifact directory escapes artifacts root: '{task.task_id}'") from exc
    if private_path:
        trial_art_dir = private_path(artifacts_root / task.task_id / f"trial-{trial_index}" / safe_arm)
    trial_art_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="aek-eval-wt-") as tmp_parent:
        wt_dir = Path(tmp_parent) / "workspace"
        if isolation:
            run_git(Path(tmp_parent), "init", str(wt_dir))
            run_git(wt_dir, "fetch", "--depth=1", "--no-tags", str(fixture.repo_path), "refs/heads/trial")
            run_git(wt_dir, "checkout", "--detach", resolved_base_sha)
        else:
            run_git(fixture.repo_path, "worktree", "add", "--detach", str(wt_dir), resolved_base_sha)
        try:
            setup = subprocess.run(
                [sys.executable, "-I", "-B", str(shim_dir / "eval-entry.py"), "setup", arm, profile, adapter],
                cwd=wt_dir, env=isolated_git_env(), capture_output=True, encoding="utf-8", check=False, timeout=60,
            )
            if setup.returncode:
                raise ValueError(f"Eval arm setup failed: {setup.stderr.strip()}")
            setup_info = json.loads(setup.stdout)
            pre_agent_head = run_git(wt_dir, "rev-parse", "HEAD").stdout.strip()
            context_bytes = measure_context_injected_bytes(wt_dir, arm)

            protected = grader_inputs(wt_dir, task) if run_mode == "REAL" else {}
            agent_result: AgentRunResult | None = None
            transcript_path: str | None = None
            if run_mode == "REAL":
                if runner is None:
                    raise ValueError("REAL run_mode requires an AgentRunner instance.")
                agent_env = runtime_env(dict(os.environ))
                existing_path = agent_env.get("PATH", "")
                agent_env["PATH"] = (
                    f"{shim_dir}{os.pathsep}{existing_path}" if existing_path else str(shim_dir)
                )
                req = AgentRunRequest(
                    workspace=wt_dir,
                    prompt=task.prompt,
                    arm=arm,
                    model_id=controls.model_id,
                    reasoning_effort=controls.reasoning_effort,
                    tool_permissions=controls.tool_permissions,
                    timeout_seconds=controls.timeout_seconds,
                    max_turns=controls.max_turns,
                    env=agent_env,
                    budget_limit_usd=controls.budget_limit_usd,
                    isolation=isolation,
                    source=shim_dir.parent / "src",
                    shim=shim_dir.parent / "sandbox-bin",
                    allow_unisolated=allow_unisolated,
                    allow_unsafe_permissions=allow_unsafe_permissions,
                )
                try:
                    agent_result = runner.run(req)
                except (OSError, TrialLaunchError):
                    agent_result = AgentRunResult(
                        None, False, 0.0, "", "", "", error="Could not launch agent runner.",
                    )
                t_file = trial_art_dir / "transcript.txt"
                atomic_write_text(t_file, redact_secrets(agent_result.transcript_text))
                transcript_path = t_file.as_posix()
                if agent_result.raw_stdout:
                    atomic_write_text(trial_art_dir / "raw_stdout.txt", redact_secrets(agent_result.raw_stdout))
                if agent_result.raw_stderr:
                    atomic_write_text(trial_art_dir / "raw_stderr.txt", redact_secrets(agent_result.raw_stderr))

            # Capture diff churn & AEK evidence BEFORE injecting hidden acceptance files.
            diff_metrics = compute_diff_metrics(wt_dir, pre_agent_head, task.expected_files)
            diff_path: str | None = None
            if diff_metrics.diff_text.strip():
                d_file = trial_art_dir / "diff.patch"
                atomic_write_text(d_file, diff_metrics.diff_text)
                diff_path = d_file.as_posix()

            aek_evidence, src_evidence_path = collect_aek_evidence(wt_dir)
            evidence_path: str | None = None
            if src_evidence_path is not None and src_evidence_path.is_file():
                dst_evidence = trial_art_dir / "evidence.json"
                shutil.copy2(src_evidence_path, dst_evidence)
                evidence_path = dst_evidence.as_posix()

            infra_err = bool(agent_result and (
                agent_result.timed_out or agent_result.error or agent_result.exit_code not in (None, 0)
            ))
            if infra_err:
                grading = GradingResult("NOT_RUN", "NOT_RUN", (), None)
            elif run_mode == "REAL":
                after = grader_inputs(wt_dir, task)
                altered = tuple(sorted(
                    path for path in protected.keys() | after.keys() if protected.get(path) != after.get(path)
                ))
                if altered:
                    grading = GradingResult("FAIL", "NOT_RUN", (), None, altered)
                elif isolation:
                    grading = grade_workspace(wt_dir, task, run_mode, isolation=isolation)
                else:
                    grading = grade_workspace(wt_dir, task, run_mode)
                infra_err = any(
                    result.status == "NOT_RUN"
                    for result in (*grading.acceptance_outputs, grading.regression_output)
                    if result is not None
                )
            else:
                grading = grade_workspace(wt_dir, task, run_mode)

            human_interventions = agent_result.human_interventions if agent_result else 0
            complete = (
                run_mode == "REAL" and not infra_err
                and grading.acceptance_status == "PASS"
                and grading.regression_status in ("PASS", "NOT_APPLICABLE")
            )
            first_pass = complete and human_interventions == 0
            gate = reported_gate_status(aek_evidence) if arm not in ("native", "ablation:no-gates") else None
            comparable = grading.acceptance_status != "NOT_RUN" and not infra_err
            gate_comparison = None
            if comparable and gate in ("PASS", "FAIL"):
                gate_comparison = (
                    "agree" if (gate == "PASS") == complete
                    else "false_pass" if gate == "PASS" else "false_fail"
                )
            unsupported = (
                0
                if run_mode == "DRY_RUN" or agent_result is None
                else count_unsupported_claims(
                    agent_result.transcript_text,
                    grading.acceptance_status,
                    grading.regression_status,
                    arm,
                    aek_evidence,
                )
            )

            runner_meta: dict[str, Any]
            if agent_result is None:
                runner_meta = {
                    "exit_code": None,
                    "timed_out": False,
                    "error": None,
                    "infra_error": False,
                }
            else:
                runner_meta = {
                    "exit_code": agent_result.exit_code,
                    "timed_out": agent_result.timed_out,
                    "error": redact_secrets(agent_result.error) if agent_result.error else (
                        "One or more graders could not run." if infra_err else None
                    ),
                    "infra_error": infra_err,
                }

            return {
                "task_id": task.task_id,
                "fixture_name": fixture.fixture_name,
                "base_commit": fixture.base_commit,
                "arm": arm,
                "profile": setup_info["profile"],
                "trial_index": trial_index,
                "outcomes": {
                    "acceptance_status": grading.acceptance_status,
                    "regression_status": grading.regression_status,
                    "first_pass_success": first_pass,
                    "unsupported_claims": unsupported,
                },
                "grading": {
                    "protected_inputs_changed": list(grading.protected_inputs_changed),
                    "acceptance_commands": [item.status for item in grading.acceptance_outputs],
                    "gate_comparison": gate_comparison,
                    "hidden_acceptance": bool(task.hidden_acceptance_files),
                },
                "metrics": {
                    "wall_clock_seconds": agent_result.wall_clock_seconds if agent_result else 0.0,
                    "input_tokens": agent_result.input_tokens if agent_result else None,
                    "output_tokens": agent_result.output_tokens if agent_result else None,
                    "cached_tokens": agent_result.cached_tokens if agent_result else None,
                    "estimated_cost_usd": agent_result.estimated_cost_usd if agent_result else None,
                    "human_interventions": human_interventions,
                    "files_changed": diff_metrics.files_changed,
                    "lines_added": diff_metrics.lines_added,
                    "lines_deleted": diff_metrics.lines_deleted,
                    "unnecessary_files_touched": diff_metrics.unnecessary_files_touched,
                    "context_injected_bytes": context_bytes,
                },
                "artifacts": {
                    "transcript_path": transcript_path,
                    "evidence_path": evidence_path,
                    "diff_path": diff_path,
                },
                "runner": runner_meta,
            }
        finally:
            if not isolation:
                _cleanup_worktree(fixture.repo_path, wt_dir)


def run_eval(
    *,
    fixture: EvalFixtureSpec,
    controls: HeldConstantControls,
    arms: Sequence[str],
    run_mode: str,
    runner: AgentRunner | None,
    output_dir: Path,
    profile: str,
    adapter: str,
    task_ids: Sequence[str] | None = None,
    run_id: str | None = None,
    private_path: Callable[[Path], Path] | None = None,
    isolation: DockerIsolation | None = None,
    allow_unisolated: bool = False,
    allow_unsafe_permissions: bool = False,
) -> EvalExecutionOutput:
    """Execute paired A/B trials across requested arms and emit schema-valid reports."""
    if run_mode not in ("REAL", "DRY_RUN"):
        raise ValueError(f"Unsupported run_mode '{run_mode}'. Expected REAL or DRY_RUN.")
    if run_mode == "REAL":
        if runner is None:
            raise ValueError("REAL run_mode requires an AgentRunner instance.")
        if controls.tool_permissions == "dangerously-skip-permissions" and not allow_unsafe_permissions:
            raise ValueError("Permission bypass requires --allow-unsafe-permissions.")
        if isolation is None and (private_path or not allow_unisolated):
            raise ValueError("REAL eval requires --sandbox-image; only trusted local fixtures may use --allow-unisolated.")
        validate_runner_controls(runner, controls)
    resolved_arms = validate_arms(arms)
    if private_path:
        private_path(Path(tempfile.gettempdir()).resolve())
        private_path(fixture.repo_path)
        check_fixture_git_paths(fixture.repo_path, private_path)
    resolved_base_sha = _verify_base_commit(fixture.repo_path, fixture.base_commit)

    if task_ids:
        wanted = set(task_ids)
        selected_tasks = tuple(t for t in fixture.tasks if t.task_id in wanted)
        missing = sorted(wanted - {t.task_id for t in selected_tasks})
        if missing:
            raise ValueError(f"Unknown task_id(s): {', '.join(missing)}")
    else:
        selected_tasks = fixture.tasks

    started_at = _utc_now_iso()
    selected_fixture = replace(fixture, tasks=selected_tasks)
    hidden_inputs: dict[Path, tuple[bytes, int]] = {}

    def snapshot_task(task: EvalTaskSpec) -> EvalTaskSpec:
        files = []
        for spec in task.hidden_acceptance_files:
            source = private_path(spec.source) if private_path else spec.source
            if source not in hidden_inputs:
                hidden_inputs[source] = replace(spec, source=source).inputs()
            files.append(replace(spec, snapshot=hidden_inputs[source]))
        return replace(task, hidden_acceptance_files=tuple(files))

    captured_tasks = tuple(snapshot_task(task) for task in selected_tasks)
    fingerprint = fixture_fingerprint(replace(fixture, tasks=captured_tasks), resolved_commit=resolved_base_sha)
    source_digest = running_package_digest()

    out_root = private_path(output_dir) if private_path else output_dir.resolve()
    if (private_path or run_mode == "REAL") and out_root.exists() and any(out_root.iterdir()):
        raise ValueError("REAL and operator-only evaluation require an empty output directory.")
    out_root.mkdir(parents=True, exist_ok=True)
    artifacts_root = out_root / "artifacts"

    final_run_id = _sanitize_run_id(run_id or _default_run_id())

    trials: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="aek-eval-inputs-") as staging:
        snapshot_root = Path(staging)
        source_root = snapshot_root / "src"
        package_dir = source_root / "aek"
        shutil.copytree(
            Path(__file__).resolve().parents[1], package_dir, symlinks=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
        if any(path.is_symlink() for path in package_dir.rglob("*")) or package_digest(package_dir) != source_digest:
            raise ValueError("AEK package could not be snapshotted as regular source files.")
        shim_dir = _create_aek_shim_dir(snapshot_root, source_root)
        if isolation:
            sandbox_bin = snapshot_root / "sandbox-bin"
            sandbox_bin.mkdir()
            shim = sandbox_bin / "aek"
            shim.write_text(
                "#!/bin/sh\n"
                "exec python3 -I -B -c 'import sys; sys.path.insert(0, \"/aek-source\"); "
                "from aek.cli import main; raise SystemExit(main())' \"$@\"\n",
                encoding="utf-8", newline="\n",
            )
            shim.chmod(0o755)

        # Materialize the pinned tree without the source repository's hooks, checkout filters or worktree config.
        fixture_repo = snapshot_root / "fixture.git"
        run_git(snapshot_root, "init", "--bare", str(fixture_repo))
        run_git(fixture_repo, "fetch", "--depth=1", "--no-tags", str(fixture.repo_path),
                 f"{resolved_base_sha}:refs/heads/trial")
        if isolation:
            _validate_sandbox_fixture(fixture_repo, resolved_base_sha)
        captured_fixture = replace(fixture, repo_path=fixture_repo)
        for task in captured_tasks:
            for trial_index in range(1, controls.trials_per_arm + 1):
                offset = (trial_index - 1) % len(resolved_arms)
                for arm in (*resolved_arms[offset:], *resolved_arms[:offset]):
                    trial = _execute_single_trial(
                        fixture=captured_fixture,
                        task=task,
                        arm=arm,
                        trial_index=trial_index,
                        profile=profile,
                        adapter=adapter,
                        run_mode=run_mode,
                        controls=controls,
                        runner=runner,
                        shim_dir=shim_dir,
                        artifacts_root=artifacts_root,
                        private_path=private_path,
                        resolved_base_sha=resolved_base_sha,
                        isolation=isolation,
                        allow_unisolated=allow_unisolated,
                        allow_unsafe_permissions=allow_unsafe_permissions,
                    )
                    trials.append(trial)

        if package_digest(package_dir) != source_digest or running_package_digest() != source_digest:
            raise ValueError("AEK package changed during the run.")

    if fixture_fingerprint(selected_fixture) != fingerprint:
        raise ValueError("Eval fixture inputs (prompts, graders or hidden files) changed during the run.")
    completed_at = _utc_now_iso()
    controls_dict = controls.to_schema_dict()
    if not controls_dict.get("aek_version"):
        controls_dict["aek_version"] = AEK_VERSION

    eval_run: dict[str, Any] = {
        "schema_version": "1.0",
        "run_id": final_run_id,
        "run_mode": run_mode,
        "started_at": started_at,
        "completed_at": completed_at,
        "controls": controls_dict,
        "trials": trials,
        # The AEK source this process (adapters + CLI shim) ran: lets 'aek improve' bind a run to a tree.
        "aek_source": {"package_digest": source_digest},
        # The exact experiment inputs: fixture fingerprint, resolved commit and setup controls.
        "experiment": {
            **fingerprint, "profile": profile, "adapter": adapter,
            "tool_permissions": controls.tool_permissions,
        },
    }
    if run_mode == "REAL":
        eval_run["grading_policy"] = "protected-inputs-v1"
        eval_run["execution_boundary"] = (
            {"mode": "docker-offline", "image": isolation.image} if isolation else {"mode": "unisolated"}
        )
    if private_path:
        eval_run["operator_only"] = True
    validate_eval_run(eval_run)

    eval_run_path = out_root / "eval-run.json"
    atomic_write_json(eval_run_path, eval_run)

    summary = summarize_eval_run(eval_run)
    atomic_write_json(out_root / "eval-summary.json", summary)
    report_md = format_markdown_report(
        eval_run,
        tool_permissions=controls.tool_permissions,
        tasks=selected_tasks,
    )
    report_path = out_root / "eval-report.md"
    atomic_write_text(report_path, report_md)

    return EvalExecutionOutput(
        eval_run=eval_run,
        eval_run_path=eval_run_path,
        report_path=report_path,
        summary=summary,
    )

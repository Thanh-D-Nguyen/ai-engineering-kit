"""Loop orchestration: screen -> evaluate -> decide (signed) -> apply -> outcome, all recorded in memory."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from aek import __version__ as AEK_VERSION
from aek.core.io import atomic_write_text
from aek.eval.validate import validate_eval_run_file
from aek.improve.approval import approval_digest, verify_approval
from aek.improve.errors import ApprovalError, LoopError
from aek.improve.gates import REQUIRED_SUITES, evaluate, evaluate_removal, screen
from aek.improve.gitops import (
    candidate_tree,
    content_boundary_reasons,
    git,
    head,
    is_git_checkout,
)
from aek.improve.heldout import HeldOutStore, LeakageCritic, ensure_outside_repo
from aek.improve.intake import file_sha256, load_failure_bundle
from aek.improve.memory import ImprovementMemory
from aek.improve.policy import IMPROVE_DIR, load_policy
from aek.improve.proposal import (
    Proposal,
    check_paths,
    load_proposal,
    load_proposal_file,
)
from aek.improve.stats import estimate_noise_floor, task_outcomes

NOISE_FILE = IMPROVE_DIR / "noise-floor.json"
SuitePaths = Mapping[str, tuple[Path, Path]]


def _write_json(path: Path, data: Mapping[str, Any]) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise LoopError(f"Missing loop artifact: {path.name}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise LoopError(f"Malformed loop artifact: {path.name}")
    return data


def proposal_dir(repo_root: Path, proposal_id: str) -> Path:
    return repo_root / IMPROVE_DIR / "proposals" / proposal_id


def _base_record(proposal: Proposal, repo_root: Path) -> dict[str, Any]:
    proposer = proposal.data["proposer"]
    return {
        "proposal_id": proposal.proposal_id,
        "target": proposal.target,
        "kind": proposal.kind,
        "root_cause": proposal.data["root_cause_hypothesis"],
        "diff_sha256": proposal.diff_sha256,
        "files": list(proposal.diff.paths),
        "predicted_effect": proposal.predicted_delta,
        "observed_effect": None,
        "provenance": {
            "aek_version": AEK_VERSION,
            "proposer": proposer["name"],
            "proposer_model": proposer.get("model"),
            "pack_commit": head(repo_root),
            "model_id": None,
            "eval_runs": [],
        },
        "approval_ref": None,
        "commit": None,
        "post_apply_outcome": None,
        "disposition": "pending",
        "reasons": [],
    }


def _last_record(memory: ImprovementMemory, proposal_id: str) -> dict[str, Any]:
    record = memory.latest_by_proposal().get(proposal_id)
    if record is None:
        raise LoopError(f"Unknown proposal '{proposal_id}'.")
    return record


def _change_set_reasons(repo_root: Path, proposal: Proposal) -> list[str]:
    """Git-authoritative content boundary (paths, modes, resolved paths) for screen and apply."""
    if not is_git_checkout(repo_root):
        return ["git checkout required to verify the proposal change set (fail-closed)"]
    try:
        change_set = candidate_tree(repo_root, proposal.diff_text)
    except LoopError as exc:
        return [str(exc)]
    return content_boundary_reasons(repo_root, change_set, proposal.diff.paths)


def estimate_noise(repo_root: Path, run_paths: Sequence[Path]) -> dict[str, Any]:
    """Estimate the evolve-suite noise floor from repeat runs of the unchanged pack."""
    policy = load_policy(repo_root)
    runs = [validate_eval_run_file(p) for p in run_paths]
    floor = estimate_noise_floor([task_outcomes(r, policy.arm) for r in runs], policy.min_noise_floor)
    data = {
        "noise_floor": floor,
        "arm": policy.arm,
        "runs": [{"run_id": r["run_id"], "sha256": file_sha256(p)} for r, p in zip(runs, run_paths, strict=True)],
    }
    _write_json(repo_root / NOISE_FILE, data)
    return data


def _noise_floor(repo_root: Path) -> float | None:
    path = repo_root / NOISE_FILE
    return float(_read_json(path)["noise_floor"]) if path.is_file() else None


def screen_proposal(
    repo_root: Path,
    proposal_path: Path,
    *,
    heldout: HeldOutStore | None,
    bundle_path: Path | None = None,
    critic: LeakageCritic | None = None,
    quarantine_dir: Path | None = None,
) -> dict[str, Any]:
    """Register a proposal and screen it. Rejections are recorded in memory, never dropped.

    A payload with held-out content is quarantined: written only to the operator-side
    ``quarantine_dir`` (outside the repo, if given) and recorded in memory as a sanitized stub.
    """
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    proposal = load_proposal_file(proposal_path)
    if proposal.proposal_id in memory.latest_by_proposal():
        raise LoopError(f"Proposal id '{proposal.proposal_id}' already exists in memory; ids are never reused.")
    record = _base_record(proposal, repo_root)
    record["reasons"] = _change_set_reasons(repo_root, proposal)
    result = screen(
        proposal,
        repo_root=repo_root,
        policy=policy,
        round_no=memory.round_for_target(proposal.target),
        heldout=heldout,
        noise_floor=_noise_floor(repo_root),
        failure_bundle=load_failure_bundle(bundle_path) if bundle_path else None,
        critic=critic,
        removal_candidates=[r["proposal_id"] for r in memory.removal_candidates()],
    )
    result.reasons = record["reasons"] + result.reasons
    result.passed = not result.reasons
    if result.quarantined:
        return _quarantine(repo_root, memory, proposal, result.to_dict(), quarantine_dir)
    out_dir = proposal_dir(repo_root, proposal.proposal_id)
    _write_json(out_dir / "proposal.json", proposal.data)
    _write_json(out_dir / "screening.json", result.to_dict())
    record.update(event="screened", status="screened" if result.passed else "rejected", reasons=result.reasons)
    if not result.passed:
        record["disposition"] = "remove"
    memory.append(record)
    return result.to_dict()


def _quarantine(
    repo_root: Path, memory: ImprovementMemory, proposal: Proposal, result: dict[str, Any], quarantine_dir: Path | None,
) -> dict[str, Any]:
    payload = json.dumps(proposal.data, indent=2, sort_keys=True) + "\n"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    if quarantine_dir is not None:
        atomic_write_text(ensure_outside_repo(quarantine_dir, repo_root) / f"{digest}.json", payload)
    stub_id = f"quarantined-{digest[:16]}"
    memory.append({
        **_base_record(proposal, repo_root),
        "proposal_id": stub_id, "target": "quarantined", "root_cause": "", "files": [],
        "predicted_effect": 0.0, "event": "screened", "status": "rejected", "disposition": "remove",
        "reasons": result["reasons"],
        "provenance": {"aek_version": AEK_VERSION, "proposer": "redacted", "proposer_model": None,
                       "pack_commit": head(repo_root), "model_id": None, "eval_runs": []},
    })
    return {**result, "proposal_id": stub_id}


def _load_suites(suites: SuitePaths, heldout: HeldOutStore | None) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    if heldout is None:
        raise LoopError("Evaluation requires the held-out store (operator-only).")
    loaded: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for name, (base_path, cand_path) in suites.items():
        if name not in REQUIRED_SUITES:
            raise LoopError(f"Unknown suite '{name}'. Expected: {', '.join(REQUIRED_SUITES)}")
        try:
            pair = (validate_eval_run_file(base_path), validate_eval_run_file(cand_path))
        except (OSError, ValueError):  # no filename or validator diagnostics: they may quote run content
            raise LoopError(f"{name} suite run could not be loaded or schema-validated.") from None
        ids = {str(t["task_id"]) for run in pair for t in run["trials"]}
        if name == "heldout" and not ids <= heldout.task_ids:
            raise LoopError("Held-out suite runs contain tasks that are not in the held-out store.")
        if name != "heldout" and ids & heldout.task_ids:
            raise LoopError(f"Suite '{name}' contains held-out tasks; held-out tasks must stay hidden.")
        loaded[name] = pair
    return loaded


def _run_refs(suites: SuitePaths) -> list[str]:
    # Held-out runs are referenced by file hash only.
    refs = []
    for name, (base, cand) in sorted(suites.items()):
        for path in (base, cand):
            refs.append(f"{name}:sha256:{file_sha256(path)}")
    return refs


def evaluate_proposal(
    repo_root: Path, proposal_id: str, suites: SuitePaths, *, heldout: HeldOutStore | None,
) -> dict[str, Any]:
    """Paired A/B gates on evolve + regression + hidden held-out runs from the existing eval harness."""
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    last = _last_record(memory, proposal_id)
    if last["status"] not in ("screened", "not_run"):
        raise LoopError(f"Proposal '{proposal_id}' is '{last['status']}', not awaiting evaluation.")
    out_dir = proposal_dir(repo_root, proposal_id)
    proposal = load_proposal(_read_json(out_dir / "proposal.json"))
    loaded = _load_suites(suites, heldout)
    result = evaluate(loaded, policy=policy, noise_floor=_noise_floor(repo_root))
    if proposal.kind == "remove":
        result = evaluate_removal(result)
    _write_json(out_dir / "evaluation.json", result.to_dict())
    record = {k: v for k, v in last.items() if k not in ("seq", "recorded_at", "prev_hash", "record_hash")}
    record["provenance"] = {
        **record["provenance"],
        "eval_runs": _run_refs(suites),
        "model_id": loaded["evolve"][1]["controls"].get("model_id") if "evolve" in loaded else None,
    }
    record.update(
        event="evaluated", status=result.verdict, reasons=result.reasons, observed_effect=result.observed,
        suite_floors=result.suite_floors,
        disposition="pending" if result.verdict in ("eligible", "not_run") else "remove",
    )
    memory.append(record)
    return result.to_dict()


def _digest(repo_root: Path, proposal_id: str) -> str:
    out_dir = proposal_dir(repo_root, proposal_id)
    proposal = load_proposal(_read_json(out_dir / "proposal.json"))
    return approval_digest(proposal_id, proposal.diff_sha256, file_sha256(out_dir / "evaluation.json"))


def decide(repo_root: Path, proposal_id: str, *, approver: str, decision: str = "approve") -> dict[str, Any]:
    """Record a verifier-authenticated human decision bound to the exact diff + evaluation."""
    if decision not in ("approve", "reject"):
        raise LoopError("decision must be 'approve' or 'reject'.")
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    last = _last_record(memory, proposal_id)
    retryable = last["status"] == "refused" and last["disposition"] == "pending"  # verifier refusal, not owner
    if last["status"] != "eligible" and not retryable:
        raise LoopError(f"Proposal '{proposal_id}' is '{last['status']}'; only eligible proposals can be decided.")
    digest = _digest(repo_root, proposal_id)
    record = {k: v for k, v in last.items() if k not in ("seq", "recorded_at", "prev_hash", "record_hash")}
    try:
        acceptance = verify_approval(
            repo_root, policy, proposal_id=proposal_id, digest=digest, approver=approver, decision=decision,
        )
    except ApprovalError as exc:
        record.update(event="decided", status="refused", reasons=[str(exc)])
        memory.append(record)
        raise ApprovalError(f"{exc} Owner must sign artifact_set_sha256={digest}.") from exc
    approval_ref = {"approver": approver, "decision": decision, "artifact_set_sha256": digest, "acceptance": acceptance}
    _write_json(proposal_dir(repo_root, proposal_id) / "decision.json", approval_ref)
    approved = decision == "approve"
    record.update(
        event="decided", status="approved" if approved else "refused", approval_ref=approval_ref,
        reasons=[] if approved else ["owner rejected the proposal"],
        disposition="pending" if approved else "remove",
    )
    memory.append(record)
    return approval_ref


def apply_proposal(repo_root: Path, proposal_id: str) -> dict[str, Any]:
    """Apply as one commit. Requires a still-valid signed approval for the exact diff + evaluation."""
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    last = _last_record(memory, proposal_id)
    if last["status"] != "approved" or not last.get("approval_ref"):
        raise ApprovalError(f"Proposal '{proposal_id}' has no recorded signed approval: apply refused.")
    out_dir = proposal_dir(repo_root, proposal_id)
    decision = _read_json(out_dir / "decision.json")
    digest = _digest(repo_root, proposal_id)
    if decision.get("artifact_set_sha256") != digest or last["approval_ref"]["artifact_set_sha256"] != digest:
        raise ApprovalError("Proposal or evaluation changed after approval: apply refused.")
    verify_approval(  # re-verify now: a revoked or forged approval must not apply.
        repo_root, policy, proposal_id=proposal_id, digest=digest,
        approver=decision["approver"], decision=decision["decision"],
    )
    proposal = load_proposal(_read_json(out_dir / "proposal.json"))
    if proposal.diff_sha256 != last["diff_sha256"]:
        raise ApprovalError("Diff hash differs from the screened/approved diff: apply refused.")
    if check_paths(proposal, policy):
        raise LoopError("Proposal touches non-allowlisted paths under the current policy: apply refused.")
    boundary = _change_set_reasons(repo_root, proposal)
    if boundary:
        raise LoopError("Proposal change set violates the content boundary: " + "; ".join(boundary))
    git_paths = list(proposal.diff.paths)
    dirty = git(repo_root, "status", "--porcelain", "--", *git_paths).stdout.strip()
    if dirty:
        raise LoopError("Touched paths have uncommitted changes; refusing to apply over user work.")
    for step in (("apply", "--check", "-"), ("apply", "-")):
        proc = git(repo_root, *step, input_text=proposal.diff_text)
        if proc.returncode != 0:
            raise LoopError(f"git {' '.join(step[:-1])} failed: {proc.stderr.strip()[:300]}")
    git(repo_root, "add", "--", *git_paths)
    message = f"improve({proposal.target}): apply {proposal_id}\n\nAEK-Improve-Diff: {proposal.diff_sha256}\n"
    proc = git(repo_root, "commit", "-m", message, "--", *git_paths)
    if proc.returncode != 0:
        raise LoopError(f"git commit failed: {proc.stderr.strip()[:300]}")
    commit = head(repo_root)
    record = {k: v for k, v in last.items() if k not in ("seq", "recorded_at", "prev_hash", "record_hash")}
    record.update(event="applied", status="applied", commit=commit, reasons=[])
    memory.append(record)
    return {"commit": commit, "paths": git_paths}


def record_outcome(
    repo_root: Path, proposal_id: str, suites: SuitePaths, *, heldout: HeldOutStore | None, revert: bool = False,
) -> dict[str, Any]:
    """Post-apply re-eval (baseline = pre-apply runs, candidate = post-apply runs); surface rollback."""
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    last = _last_record(memory, proposal_id)
    if last["status"] != "applied" or not last.get("commit"):
        raise LoopError(f"Proposal '{proposal_id}' is not applied.")
    proposal = load_proposal(_read_json(proposal_dir(repo_root, proposal_id) / "proposal.json"))
    result = evaluate(_load_suites(suites, heldout), policy=policy, noise_floor=_noise_floor(repo_root))
    if proposal.kind == "remove":
        result = evaluate_removal(result)
    if result.verdict == "not_run":
        raise LoopError("Post-apply re-eval incomplete: " + "; ".join(result.reasons))
    regressed = result.verdict == "vetoed"
    outcome: dict[str, Any] = {
        "verdict": result.verdict,
        "reasons": result.reasons,
        "rollback": f"git revert --no-edit {last['commit']}" if regressed else None,
        "reverted_by": None,
    }
    if regressed and revert:
        proc = git(repo_root, "revert", "--no-edit", last["commit"])
        if proc.returncode != 0:
            raise LoopError(f"git revert failed: {proc.stderr.strip()[:300]}")
        outcome["reverted_by"] = head(repo_root)
    record = {k: v for k, v in last.items() if k not in ("seq", "recorded_at", "prev_hash", "record_hash")}
    record.update(
        event="outcome",
        status="regressed" if regressed else "confirmed",
        reasons=result.reasons,
        observed_effect=result.observed,
        suite_floors=result.suite_floors,
        post_apply_outcome=outcome,
        disposition="remove" if regressed else ("retain" if result.verdict == "eligible" else "revise"),
    )
    record["provenance"] = {**record["provenance"], "eval_runs": record["provenance"]["eval_runs"] + _run_refs(suites)}
    memory.append(record)
    return outcome


_PROPOSER_FIELDS = (
    "seq", "proposal_id", "target", "kind", "event", "status", "disposition", "reasons", "root_cause", "files",
    "predicted_effect", "observed_effect", "suite_floors", "commit",
)


def proposer_view(repo_root: Path, *, target: str | None = None) -> dict[str, Any]:
    """Everything a proposer may read: a field-whitelisted memory projection, noise floor, budget."""
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    budget = policy.budget_for_round(memory.round_for_target(target)) if target else None
    return {
        "memory": [{k: r[k] for k in _PROPOSER_FIELDS if k in r} for r in memory.relevant(target=target)],
        "removal_candidates": [r["proposal_id"] for r in memory.removal_candidates()],
        "noise_floor": _noise_floor(repo_root),
        "next_budget": None if budget is None else {
            "round": budget.round, "max_files": budget.max_files, "max_changed_lines": budget.max_changed_lines,
        },
        "allow_globs": list(policy.allow_globs),
    }

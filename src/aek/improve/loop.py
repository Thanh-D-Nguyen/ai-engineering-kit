"""Loop orchestration: screen -> evaluate -> decide (signed) -> apply -> outcome, all recorded in memory."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from aek import __version__ as AEK_VERSION
from aek.core.io import atomic_write_text, ensure_repo_contained_path
from aek.core.state import validate_record_id
from aek.eval.spec import EvalFixtureSpec, fixture_fingerprint, load_fixture_spec
from aek.eval.validate import validate_eval_run
from aek.improve.approval import (
    SSHApproval,
    approval_digest,
    approval_request,
    request_bytes,
    verify_approval,
)
from aek.improve.errors import ApprovalError, LoopError
from aek.improve.evidence import (
    SuiteInventory,
    expected_inventory,
    held_constant,
    noise_provenance_reasons,
    noise_run_reasons,
    restrict,
    run_reasons,
    source_digest,
    validate_noise_record,
    visible_inventory,
)
from aek.improve.gates import (
    REQUIRED_SUITES,
    EvaluationResult,
    evaluate,
    evaluate_removal,
    screen,
)
from aek.improve.gitops import (
    CandidateTree,
    candidate_tree,
    commit_patch,
    committed_matches,
    content_boundary_reasons,
    git,
    git_ok,
    head,
    is_git_checkout,
    landed_commits,
    package_digest_at,
)
from aek.improve.heldout import (
    HELDOUT_WITHHELD,
    HeldOutStore,
    LeakageCritic,
    check_run_artifacts,
    deterministic_leak_count,
    ensure_outside_repo,
    load_heldout_store,
    operator_paths,
    proposer_safe,
    read_heldout_lock_snapshot,
    write_heldout_lock,
)
from aek.improve.intake import load_failure_bundle
from aek.improve.memory import ImprovementMemory
from aek.improve.policy import IMPROVE_DIR, ImprovePolicy, load_policy
from aek.improve.proposal import (
    Proposal,
    check_paths,
    load_proposal,
    load_proposal_bytes,
)
from aek.improve.stats import estimate_noise_floor, task_outcomes

NOISE_FILE = IMPROVE_DIR / "noise-floor.json"
SuitePaths = Mapping[str, tuple[Path, Path]]
Snapshot = tuple[dict[str, Any], str]  # parsed artifact + SHA-256 of exactly the bytes that were parsed


def _write_json(path: Path, data: Mapping[str, Any]) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def _read_snapshot(path: Path) -> Snapshot:
    """Read once; parse and hash the same bytes, so a recorded hash always names what was used."""
    if not path.is_file():
        raise LoopError(f"Missing loop artifact: {path.name}")
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise LoopError(f"Malformed loop artifact: {path.name}") from None
    if not isinstance(data, dict):
        raise LoopError(f"Malformed loop artifact: {path.name}")
    return data, hashlib.sha256(raw).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    return _read_snapshot(path)[0]


def proposal_dir(repo_root: Path, proposal_id: str) -> Path:
    validate_record_id(proposal_id, label="proposal ID")
    return ensure_repo_contained_path(repo_root, IMPROVE_DIR / "proposals" / proposal_id)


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


def _change_set(repo_root: Path, proposal: Proposal) -> tuple[CandidateTree | None, list[str]]:
    """Git-authoritative change set and content-boundary reasons (paths, modes, resolved paths)."""
    if not is_git_checkout(repo_root):
        return None, ["git checkout required to verify the proposal change set (fail-closed)"]
    try:
        change_set = candidate_tree(repo_root, proposal.diff_text)
    except LoopError as exc:
        return None, [str(exc)]
    return change_set, content_boundary_reasons(repo_root, change_set, proposal.diff.paths)


def _fixture(fixture_path: Path) -> tuple[EvalFixtureSpec, dict[str, Any]]:
    """Load the fixture and fingerprint its inputs (manifest bytes, prompts, graders, hidden files)."""
    try:
        fixture = load_fixture_spec(fixture_path)
        fingerprint = fixture_fingerprint(fixture)
    except (OSError, ValueError, yaml.YAMLError):
        raise LoopError("Eval fixture could not be loaded or validated.") from None
    return fixture, fingerprint


def _load_run(path: Path, label: str) -> Snapshot:
    """Schema-validated run and the hash of the exact bytes validated (one read)."""
    try:
        raw = path.read_bytes()
        run = validate_eval_run(json.loads(raw.decode("utf-8")))
        if run.get("operator_only") and label != "heldout suite":
            raise LoopError(HELDOUT_WITHHELD)
        return run, hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError):  # no filename or validator diagnostics: they may quote run content
        raise LoopError(f"{label} run could not be loaded or schema-validated.") from None


def load_run_snapshot(path: Path, label: str) -> Snapshot:
    """Public form of the one-read, schema-validated run loader (for CLI evidence consumers)."""
    return _load_run(path, label)


def lock_heldout(repo_root: Path, store_dir: Path, fixture_path: Path) -> tuple[int, Path]:
    """Operator: check paths before fixture reads, then commit to the exact inputs."""
    try:
        store = load_heldout_store(store_dir, repo_root, verify_lock=False)
        fixture = load_fixture_spec(fixture_path, check_path=operator_paths(repo_root))
        fingerprint = fixture_fingerprint(fixture)
        if {t.task_id for t in fixture.tasks} != store.task_ids or len(store.tasks) != len(store.task_ids):
            raise ValueError(HELDOUT_WITHHELD)
        return len(store.tasks), write_heldout_lock(repo_root, store, str(fingerprint["fixture_digest"]))
    except (OSError, ValueError, yaml.YAMLError):
        raise ValueError(HELDOUT_WITHHELD) from None


def estimate_noise(repo_root: Path, run_paths: Sequence[Path], *, fixture_path: Path) -> dict[str, Any]:
    """Noise floor from A/A repeats: >=2 distinct, complete REAL evolve runs of the unchanged HEAD source."""
    policy = load_policy(repo_root)
    fixture, fingerprint = _fixture(fixture_path)
    inventory = visible_inventory(repo_root, fixture, fingerprint)["evolve"]
    snapshots = [_load_run(p, "noise") for p in run_paths]
    runs = [run for run, _ in snapshots]
    digest = package_digest_at(repo_root, "HEAD")
    reasons = noise_run_reasons(snapshots, inventory, policy.arm, digest)
    if reasons:
        raise LoopError("Noise floor refused: " + "; ".join(reasons))
    outcomes = [task_outcomes(restrict(r, inventory), policy.arm) for r in runs]
    data = {
        "noise_floor": estimate_noise_floor(outcomes, policy.min_noise_floor),
        "arm": policy.arm,
        "package_digest": digest,
        "fixture_digest": runs[0]["experiment"]["fixture_digest"],
        "controls": held_constant(runs[0]),
        "experiment": runs[0]["experiment"],
        "runs": [{"run_id": run["run_id"], "sha256": sha} for run, sha in snapshots],
    }
    _write_json(repo_root / NOISE_FILE, data)
    return data


def _noise_record(repo_root: Path, policy: ImprovePolicy) -> tuple[dict[str, Any], float, str] | None:
    path = repo_root / NOISE_FILE
    if not path.is_file():
        return None
    data, sha = _read_snapshot(path)
    return data, validate_noise_record(data, policy), sha


def _current_noise_floor(repo_root: Path, policy: ImprovePolicy) -> tuple[float | None, list[str]]:
    """Floor usable for screening: valid, for this arm, measured on the current HEAD source."""
    try:
        noise = _noise_record(repo_root, policy)
    except LoopError as exc:
        return None, [str(exc)]
    if noise is None:
        return None, []
    if is_git_checkout(repo_root) and noise[0]["package_digest"] != package_digest_at(repo_root, "HEAD"):
        return None, ["stored noise floor was measured on a different AEK source than HEAD: re-run 'noise'"]
    return noise[1], []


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
    try:
        raw = proposal_path.read_bytes()
    except OSError:
        raise LoopError("Proposal file could not be read.") from None
    try:
        proposal = load_proposal_bytes(raw)
    except ValueError:  # diagnostics may quote the payload: record only the category
        _refusal_stub(repo_root, memory, "malformed", raw, "malformed proposal (JSON, schema or diff); payload not kept")
        raise LoopError("Malformed proposal (invalid JSON, schema or diff); refusal recorded in memory.") from None
    if proposal.proposal_id in memory.latest_by_proposal():
        _refusal_stub(repo_root, memory, "duplicate", raw, "proposal id already used; ids are never reused")
        raise LoopError(f"Proposal id '{proposal.proposal_id}' already exists in memory; ids are never reused.")
    record = _base_record(proposal, repo_root)
    noise_floor, noise_reasons = _current_noise_floor(repo_root, policy)
    record["reasons"] = _change_set(repo_root, proposal)[1] + noise_reasons
    result = screen(
        proposal,
        repo_root=repo_root,
        policy=policy,
        round_no=memory.round_for_components(proposal.diff.paths),
        heldout=heldout,
        noise_floor=noise_floor,
        failure_bundle=load_failure_bundle(bundle_path) if bundle_path else None,
        critic=critic,
        removal_candidates=[r["proposal_id"] for r in memory.removal_candidates()],
    )
    result.reasons = record["reasons"] + result.reasons
    result.passed = not result.reasons
    if result.quarantined:
        return _quarantine(repo_root, memory, proposal, result.to_dict(), quarantine_dir)
    record.update(event="screened", status="screened" if result.passed else "rejected", reasons=result.reasons)
    if not result.passed:
        record["disposition"] = "remove"
    # Reserve the id and publish its artifacts atomically: a concurrent screen of the same id either
    # registered first (this one becomes a duplicate refusal) or waits; artifacts are never overwritten.
    with memory.exclusive():
        out_dir = proposal_dir(repo_root, proposal.proposal_id)
        if proposal.proposal_id in memory.latest_by_proposal() or out_dir.exists():
            _refusal_stub(repo_root, memory, "duplicate", raw, "proposal id already used; ids are never reused")
            raise LoopError(f"Proposal id '{proposal.proposal_id}' already exists in memory; ids are never reused.")
        _write_json(out_dir / "proposal.json", proposal.data)
        _write_json(out_dir / "screening.json", result.to_dict())
        memory.append(record)
    return result.to_dict()


def _refusal_stub(repo_root: Path, memory: ImprovementMemory, label: str, payload: bytes, reason: str) -> str:
    """Record a refused submission without any proposer-authored content (id/target derive from its hash)."""
    digest = hashlib.sha256(payload).hexdigest()
    stub_id = f"{label}-{digest[:16]}"
    memory.append({
        "proposal_id": stub_id, "target": label, "kind": "modify", "root_cause": "", "diff_sha256": digest,
        "files": [], "predicted_effect": 0.0, "observed_effect": None, "approval_ref": None, "commit": None,
        "post_apply_outcome": None, "event": "screened", "status": "rejected", "disposition": "remove",
        "reasons": [reason],
        "provenance": {"aek_version": AEK_VERSION, "proposer": "redacted", "proposer_model": None,
                       "pack_commit": head(repo_root), "model_id": None, "eval_runs": []},
    })
    return stub_id


def _quarantine(
    repo_root: Path, memory: ImprovementMemory, proposal: Proposal, result: dict[str, Any], quarantine_dir: Path | None,
) -> dict[str, Any]:
    payload = (json.dumps(proposal.data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if quarantine_dir is not None:
        target = ensure_outside_repo(quarantine_dir, repo_root) / f"{hashlib.sha256(payload).hexdigest()}.json"
        atomic_write_text(target, payload.decode("utf-8"))
    stub_id = _refusal_stub(repo_root, memory, "quarantined", payload, result["reasons"][0])
    return {**result, "proposal_id": stub_id}


Loaded = dict[str, tuple[dict[str, Any], dict[str, Any]]]
RunHashes = dict[str, tuple[str, str]]


def _load_suites(repo_root: Path, suites: SuitePaths, heldout: HeldOutStore | None) -> tuple[Loaded, RunHashes]:
    """Runs per suite plus the hashes of exactly the bytes that were loaded.

    Held-out runs (task directories, transcripts, raw output) must come from operator-only storage.
    """
    if heldout is None:
        raise LoopError(HELDOUT_WITHHELD)
    unknown = set(suites) - set(REQUIRED_SUITES)
    if unknown:
        raise LoopError(f"Unknown suite(s). Expected: {', '.join(REQUIRED_SUITES)}")
    loaded: Loaded = {}
    hashes: RunHashes = {}
    for name, paths in suites.items():
        snapshots: list[Snapshot] = []
        try:
            check = operator_paths(repo_root) if name == "heldout" else Path.resolve
            for path in paths:
                checked = check(path)
                run, sha = _load_run(checked, f"{name} suite")
                ids = {t["task_id"] for t in run["trials"]} | set((run.get("experiment") or {}).get("tasks", {}))
                if name == "heldout":
                    if not run.get("operator_only") or not ids <= heldout.task_ids:
                        raise LoopError(HELDOUT_WITHHELD)
                    check_run_artifacts(checked, run, check)
                elif ids & heldout.task_ids or deterministic_leak_count(json.dumps(run), heldout):
                    raise LoopError(HELDOUT_WITHHELD)
                snapshots.append((run, sha))
        except (OSError, ValueError, LoopError):
            if name == "heldout":
                continue  # Gate reports the same withheld reason as other held-out failures.
            raise
        (base, base_sha), (cand, cand_sha) = snapshots
        loaded[name] = (base, cand)
        hashes[name] = (base_sha, cand_sha)
    return loaded, hashes


def _run_refs(hashes: RunHashes) -> list[str]:
    # Held-out runs are referenced by file hash only.
    return [f"{name}:sha256:{sha}" for name, pair in sorted(hashes.items()) for sha in pair]


def _setup_digest(run: Mapping[str, Any]) -> str:
    encoded = json.dumps([held_constant(run), run.get("experiment")], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _run_identity(run: Mapping[str, Any], sha: str) -> dict[str, str]:
    # The run id is stored hashed: an operator label may be descriptive of held-out content.
    return {"sha256": sha, "run_id_sha256": hashlib.sha256(str(run["run_id"]).encode("utf-8")).hexdigest()}


def _heldout_lock(repo_root: Path, heldout: HeldOutStore) -> Snapshot:
    """Compare the supplied store with the exact public lock snapshot."""
    try:
        lock, sha = read_heldout_lock_snapshot(repo_root)
        if lock["store_digest"] != heldout.digest:
            raise ValueError(HELDOUT_WITHHELD)
        return lock, sha
    except ValueError:
        raise LoopError(HELDOUT_WITHHELD) from None


def _binding_reasons(
    loaded: Mapping[str, tuple[dict[str, Any], dict[str, Any]]],
    inventory: Mapping[str, SuiteInventory],
    *,
    arm: str,
    baseline_digest: str,
    candidate_digest: str,
) -> list[str]:
    """Every run is admissible for its suite and executed exactly the baseline / candidate AEK source."""
    reasons = [HELDOUT_WITHHELD if s == "heldout" else f"missing suite run(s): {s}"
               for s in REQUIRED_SUITES if s not in loaded]
    for name, (base, cand) in loaded.items():
        for role, run, digest in (("baseline", base, baseline_digest), ("candidate", cand, candidate_digest)):
            reasons += [f"{role} {r}" for r in run_reasons(run, inventory[name], arm)]
            if source_digest(run) != digest:
                reasons.append(f"{role} {name}: run did not execute the {role} AEK source tree")
    return list(dict.fromkeys(reasons))


def _gate(
    loaded: Loaded,
    inventory: Mapping[str, SuiteInventory],
    *,
    proposal: Proposal,
    policy: ImprovePolicy,
    noise: tuple[dict[str, Any], float, str],
    baseline_digest: str,
    candidate_digest: str,
) -> EvaluationResult:
    """Admissibility and noise provenance first; only then the paired gates on suite-restricted runs."""
    reasons = _binding_reasons(
        loaded, inventory, arm=policy.arm, baseline_digest=baseline_digest, candidate_digest=candidate_digest,
    )
    if "evolve" in loaded:
        reasons += noise_provenance_reasons(noise[0], package_digest=baseline_digest, baseline=loaded["evolve"][0])
    if reasons:
        return EvaluationResult("not_run", proposer_safe(reasons), None, {}, {})
    restricted = {
        name: (restrict(base, inventory[name]), restrict(cand, inventory[name])) for name, (base, cand) in loaded.items()
    }
    result = evaluate(restricted, policy=policy, noise_floor=noise[1])
    result.reasons = proposer_safe(result.reasons)
    return evaluate_removal(result) if proposal.kind == "remove" else result


def _record_from(last: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in last.items() if k not in ("seq", "recorded_at", "prev_hash", "record_hash")}


def evaluate_proposal(
    repo_root: Path, proposal_id: str, suites: SuitePaths, *, fixture_path: Path, heldout: HeldOutStore | None,
) -> dict[str, Any]:
    """Paired A/B gates on evolve + regression + hidden held-out runs, bound to the exact change.

    ``evaluation.json`` carries a manifest (screen result, baseline commit and candidate tree with their
    AEK package digests, fixture, inventory, noise floor, hashes of the exact runs). The owner's
    signature covers it, and apply/outcome re-check the trees against it.
    """
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    last = _last_record(memory, proposal_id)
    if last["status"] not in ("screened", "not_run"):
        raise LoopError(f"Proposal '{proposal_id}' is '{last['status']}', not awaiting evaluation.")
    out_dir = proposal_dir(repo_root, proposal_id)
    record = _record_from(last)
    try:
        proposal = load_proposal(_read_json(out_dir / "proposal.json"))
        screening, screening_sha = _read_snapshot(out_dir / "screening.json")
        if screening.get("passed") is not True or proposal.diff_sha256 != last["diff_sha256"]:
            raise LoopError("Proposal artifacts do not match the passed screening record.")
        if heldout is None:
            raise LoopError(HELDOUT_WITHHELD)
        fixture, fingerprint = _fixture(fixture_path)
        loaded, run_hashes = _load_suites(repo_root, suites, heldout)
        try:
            lock, lock_sha = _heldout_lock(repo_root, heldout)
        except LoopError:
            loaded.pop("heldout", None)
            run_hashes.pop("heldout", None)
            lock, lock_sha = {"fixture_digest": ""}, ""
        inventory = expected_inventory(repo_root, fixture, fingerprint, heldout, lock["fixture_digest"])
        noise = _noise_record(repo_root, policy)
        if noise is None:
            raise LoopError("noise floor not estimated: run 'aek improve noise' first (fail-closed)")
        change = candidate_tree(repo_root, proposal.diff_text)
        baseline_digest = package_digest_at(repo_root, change.base)
        candidate_digest = package_digest_at(repo_root, change.tree)
        if baseline_digest == candidate_digest:
            raise LoopError("Proposal does not change the measured AEK package; nothing to evaluate.")
    except (LoopError, ValueError) as exc:
        generic = not isinstance(exc, LoopError)  # schema diagnostics may quote artifacts
        reason = "evaluation inputs failed validation" if generic else str(exc)
        record.update(event="evaluated", status="not_run", reasons=[reason], disposition="pending")
        memory.append(record)
        if generic:
            raise LoopError(f"Evaluation refused: {reason}.") from exc
        raise
    result = _gate(
        loaded, inventory, proposal=proposal, policy=policy, noise=noise,
        baseline_digest=baseline_digest, candidate_digest=candidate_digest,
    )
    manifest: dict[str, Any] = {
        "proposal_id": proposal_id,
        "diff_sha256": proposal.diff_sha256,
        "screening_sha256": screening_sha,
        "policy_sha256": _policy_digest(policy),
        "arm": policy.arm,
        "baseline": {"commit": change.base, "package_digest": baseline_digest},
        "candidate": {"tree": change.tree, "package_digest": candidate_digest},
        "fixture": {
            "name": fixture.fixture_name, "base_commit": fixture.base_commit,
            "resolved_commit": fingerprint["resolved_commit"],
            "manifest_sha256": fingerprint["manifest_sha256"], "digest": fingerprint["fixture_digest"],
        },
        "heldout_lock_sha256": lock_sha,
        "noise_sha256": noise[2],
        "inventory": {
            "evolve": sorted(inventory["evolve"].task_ids),
            "regression": sorted(inventory["regression"].task_ids),
        },  # held-out: bound by the lock hash above; no count is published
        "setups": {name: _setup_digest(pair[0]) for name, pair in loaded.items()},
        "runs": {
            name: {role: _run_identity(run, sha) for role, run, sha in zip(("baseline", "candidate"), pair,
                                                                           run_hashes[name], strict=True)}
            for name, pair in loaded.items()
        },
    }
    if result.verdict == "not_run":
        manifest["heldout_lock_sha256"] = None
        manifest["runs"].pop("heldout", None)
        manifest["setups"].pop("heldout", None)
    _write_json(out_dir / "evaluation.json", {**result.to_dict(), "manifest": manifest})
    record["provenance"] = {
        **record["provenance"],
        "eval_runs": _run_refs({name: pair for name, pair in run_hashes.items() if name != "heldout"}),
        "pack_commit": change.base,
        "model_id": loaded["evolve"][1]["controls"].get("model_id") if "evolve" in loaded else None,
    }
    record.update(
        event="evaluated", status=result.verdict, reasons=result.reasons, observed_effect=result.observed,
        suite_floors=result.suite_floors,
        disposition="pending" if result.verdict in ("eligible", "not_run") else "remove",
    )
    memory.append(record)
    return {**result.to_dict(), "manifest": manifest}


def _policy_digest(policy: ImprovePolicy) -> str:
    body = asdict(policy)
    body.pop("approval_verifier")  # local command is not part of evaluation policy or operator authority
    return hashlib.sha256(request_bytes(body)).hexdigest()


def _evaluation(
    repo_root: Path, proposal_id: str, policy: ImprovePolicy,
) -> tuple[Proposal, dict[str, Any], str]:
    """Read the same immutable inputs that the approval binds."""
    out_dir = proposal_dir(repo_root, proposal_id)
    body, proposal_sha = _read_snapshot(out_dir / "proposal.json")
    proposal = load_proposal(body)
    if proposal.proposal_id != proposal_id:
        raise ApprovalError("Proposal artifact belongs to another proposal ID.")
    evaluation, evaluation_sha = _read_snapshot(out_dir / "evaluation.json")
    if evaluation.get("verdict") != "eligible":
        raise ApprovalError("Only an eligible evaluation may be approved.")
    policy_sha = _policy_digest(policy)
    if (evaluation.get("manifest") or {}).get("policy_sha256") != policy_sha:
        raise ApprovalError("Evaluation policy changed after evaluation, or the receipt is legacy. Re-evaluate.")
    digest = approval_digest(
        proposal_id, proposal.diff_sha256, evaluation_sha, proposal_sha256=proposal_sha,
        repository_sha256=hashlib.sha256(str(repo_root.resolve()).encode("utf-8")).hexdigest(),
        policy_sha256=policy_sha,
    )
    return proposal, evaluation, digest


def _digest(repo_root: Path, proposal_id: str) -> str:
    return _evaluation(repo_root, proposal_id, load_policy(repo_root))[2]


def signing_request(repo_root: Path, proposal_id: str, *, approver: str, decision: str) -> dict[str, Any]:
    digest = _digest(repo_root, proposal_id)
    if decision == "rollback":
        record = _last_record(ImprovementMemory(repo_root), proposal_id)
        outcome = record.get("post_apply_outcome") or {}
        if not outcome.get("rollback") or not record.get("commit"):
            raise ApprovalError("Record the failed post-apply outcome before requesting a rollback signature.")
        digest = _rollback_digest(digest, record["commit"], outcome)
    return approval_request(proposal_id, digest, approver, decision)


def _rollback_digest(apply_digest: str, commit: str, outcome: dict[str, Any]) -> str:
    return hashlib.sha256(request_bytes({
        "apply_digest": apply_digest, "commit": commit,
        "reasons": outcome.get("reasons"), "verdict": outcome.get("verdict"),
        "evidence_sha256": outcome.get("evidence_sha256"),
    })).hexdigest()


def decide(
    repo_root: Path, proposal_id: str, *, approver: str, decision: str = "approve",
    authority: SSHApproval | None = None, allow_local: bool = False,
) -> dict[str, Any]:
    """Record a verifier-authenticated human decision for the exact proposal, policy and evidence."""
    if decision not in ("approve", "reject"):
        raise LoopError("decision must be 'approve' or 'reject'.")
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    last = _last_record(memory, proposal_id)
    # A verifier refusal (not an owner rejection) or an apply-time refusal can be decided again.
    retryable = last["status"] in ("refused", "apply_refused") and last["disposition"] == "pending"
    if last["status"] != "eligible" and not retryable:
        raise LoopError(f"Proposal '{proposal_id}' is '{last['status']}'; only eligible proposals can be decided.")
    digest = _evaluation(repo_root, proposal_id, policy)[2]
    record = _record_from(last)
    try:
        acceptance = verify_approval(
            repo_root, policy, proposal_id=proposal_id, digest=digest, approver=approver, decision=decision,
            authority=authority, allow_local=allow_local,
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


def apply_proposal(
    repo_root: Path, proposal_id: str, *, authority: SSHApproval | None = None, allow_local: bool = False,
) -> dict[str, Any]:
    """Apply as one commit. Requires a still-valid signed approval for the exact diff + evaluation.

    Any refusal after a recorded approval is appended to memory as ``apply_refused`` (retryable).
    """
    memory = ImprovementMemory(repo_root)
    last = _last_record(memory, proposal_id)
    if last["status"] not in ("approved", "apply_refused") or not last.get("approval_ref"):
        raise ApprovalError(f"Proposal '{proposal_id}' has no recorded signed approval: apply refused.")
    try:
        policy = load_policy(repo_root)
        proposal, evaluation, request = _authorized_apply(
            repo_root, proposal_id, last, policy, authority=authority, allow_local=allow_local,
        )
        landed = _landed_apply(repo_root, proposal, evaluation)
        if landed is not None:  # an earlier commit landed before its memory update
            record = _record_from(last)
            record.update(event="applied", status="applied", commit=landed[0], reasons=[
                "reconciled: the apply commit had landed before memory recorded it",
            ])
            memory.append(record)
            return {"commit": landed[0], "paths": landed[1], "reconciled": True}
        commit, paths = _apply(repo_root, proposal, evaluation, policy, authority=authority, request=request)
    except (ApprovalError, LoopError, ValueError) as exc:
        generic = not isinstance(exc, (ApprovalError, LoopError))  # schema diagnostics may quote artifacts
        reason = "proposal artifacts failed validation" if generic else str(exc)
        refusal = _record_from(last)
        refusal.update(event="applied", status="apply_refused", reasons=[reason], disposition="pending")
        memory.append(refusal)
        if generic:
            raise LoopError(f"Apply refused: {reason}.") from exc
        raise
    record = _record_from(last)
    record.update(event="applied", status="applied", commit=commit, reasons=[])
    try:
        memory.append(record)
    except (OSError, ValueError) as exc:
        raise LoopError(
            f"Commit {commit} landed but memory could not record it; re-run 'apply' to reconcile.",
        ) from exc
    return {"commit": commit, "paths": paths}


def _apply_trailer(proposal_id: str) -> str:
    return f"AEK-Improve-Proposal: {proposal_id}"


def _revert_trailer(proposal_id: str) -> str:
    return f"AEK-Improve-Revert: {proposal_id}"


def _landed_apply(
    repo_root: Path, proposal: Proposal, evaluation: dict[str, Any],
) -> tuple[str, list[str]] | None:
    """Reconcile only the exact already-authorized commit in HEAD's history."""
    commits = landed_commits(repo_root, _apply_trailer(proposal.proposal_id))
    if not commits:
        return None
    manifest = evaluation.get("manifest") or {}
    signed = (manifest.get("baseline", {}).get("package_digest"), manifest.get("candidate", {}).get("package_digest"))
    for commit in commits:
        parent = f"{commit}^"
        body = git_ok(repo_root, "log", "-1", "--format=%B", commit, what="log")
        if f"AEK-Improve-Diff: {proposal.diff_sha256}" not in body.splitlines():
            continue
        if (package_digest_at(repo_root, parent), package_digest_at(repo_root, commit)) != signed:
            continue
        base = git_ok(repo_root, "rev-parse", "--verify", f"{parent}^{{commit}}", what="rev-parse").strip()
        change = candidate_tree(repo_root, proposal.diff_text, base=base)
        if (base == manifest.get("baseline", {}).get("commit")
                and change.tree == manifest.get("candidate", {}).get("tree")
                and committed_matches(repo_root, commit, base, change.paths, change.tree)):
            return commit, list(change.paths)
    raise LoopError("A commit claims to apply this proposal but does not match the signed evaluation: reconcile manually.")


def _landed_revert(repo_root: Path, proposal_id: str, commit: str, paths: Sequence[str]) -> str | None:
    """A revert of the applied ``commit`` already in HEAD's history that restores ``paths`` exactly."""
    for revert in landed_commits(repo_root, _revert_trailer(proposal_id)):
        if git(repo_root, "merge-base", "--is-ancestor", commit, f"{revert}^").returncode != 0:
            continue
        base = git_ok(repo_root, "rev-parse", "--verify", f"{revert}^", what="rev-parse").strip()
        if committed_matches(repo_root, revert, base, paths, f"{commit}^"):
            return revert
    return None


def _authorized_apply(
    repo_root: Path, proposal_id: str, last: Mapping[str, Any], policy: ImprovePolicy,
    *, authority: SSHApproval | None, allow_local: bool,
) -> tuple[Proposal, dict[str, Any], dict[str, Any]]:
    out_dir = proposal_dir(repo_root, proposal_id)
    recorded = last["approval_ref"]
    if recorded.get("decision") != "approve" or not isinstance(recorded.get("approver"), str):
        raise ApprovalError("Recorded decision is not an affirmative owner approval: apply refused.")
    if _read_json(out_dir / "decision.json") != recorded:
        raise ApprovalError("decision.json disagrees with the recorded approval: apply refused.")
    proposal, evaluation, digest = _evaluation(repo_root, proposal_id, policy)
    if recorded.get("artifact_set_sha256") != digest:
        raise ApprovalError("Proposal or evaluation changed after approval, or its policy changed: apply refused.")
    verify_approval(
        repo_root, policy, proposal_id=proposal_id, digest=digest, approver=recorded["approver"], decision="approve",
        authority=authority, allow_local=allow_local,
    )
    if proposal.diff_sha256 != last["diff_sha256"]:
        raise ApprovalError("Diff hash differs from the screened/approved diff: apply refused.")
    return proposal, evaluation, approval_request(proposal_id, digest, recorded["approver"], "approve")


def _apply(
    repo_root: Path, proposal: Proposal, evaluation: dict[str, Any], policy: ImprovePolicy,
    *, authority: SSHApproval | None, request: dict[str, Any],
) -> tuple[str, list[str]]:
    proposal_id = proposal.proposal_id
    if check_paths(proposal, policy):
        raise LoopError("Proposal touches non-allowlisted paths under the current policy: apply refused.")
    change, boundary = _change_set(repo_root, proposal)
    if change is None or boundary:
        raise LoopError("Proposal change set violates the content boundary: " + "; ".join(boundary))
    manifest = evaluation.get("manifest") or {}
    trees = (package_digest_at(repo_root, change.base), package_digest_at(repo_root, change.tree))
    if (change.base != manifest.get("baseline", {}).get("commit")
            or change.tree != manifest.get("candidate", {}).get("tree")
            or trees != (manifest.get("baseline", {}).get("package_digest"),
                         manifest.get("candidate", {}).get("package_digest"))):
        raise LoopError("Current tree does not match the evaluated baseline/candidate AEK source: re-evaluate.")
    paths = list(change.paths)
    message = f"improve: apply {proposal_id}\n\nAEK-Improve-Diff: {proposal.diff_sha256}\n{_apply_trailer(proposal_id)}\n"
    if authority:
        authority.consume(repo_root, request)
    commit = commit_patch(repo_root, proposal.diff_text, paths, message=message, expected_tree=change.tree,
                          disable_hooks=authority is not None)
    return commit, paths


def record_outcome(
    repo_root: Path,
    proposal_id: str,
    suites: SuitePaths,
    *,
    fixture_path: Path,
    heldout: HeldOutStore | None,
    revert: bool = False,
    authority: SSHApproval | None = None,
    allow_local: bool = False,
) -> dict[str, Any]:
    """Post-apply re-eval: baseline runs must execute the applied commit's parent tree and candidate
    runs the applied commit's tree (both as evaluated and signed); surfaces or performs rollback."""
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    last = _last_record(memory, proposal_id)
    previous = last.get("post_apply_outcome") or {}
    retry = previous.get("rollback") and not previous.get("reverted_by")
    if not last.get("commit") or (last["status"] != "applied" and not (last["status"] == "regressed" and retry)):
        raise LoopError(f"Proposal '{proposal_id}' is not applied.")
    proposal, evaluation, digest = _evaluation(repo_root, proposal_id, policy)
    if digest != (last.get("approval_ref") or {}).get("artifact_set_sha256"):
        raise LoopError("Proposal or evaluation changed after approval: post-apply re-eval refused.")
    commit = str(last["commit"])
    rollback_request = None
    if revert and authority:
        if not retry:
            raise ApprovalError("Record the outcome before requesting an operator-authorized rollback.")
        approver = last["approval_ref"]["approver"]
        rollback_request = approval_request(proposal_id, _rollback_digest(digest, commit, previous), approver, "rollback")
        authority.verify(repo_root, rollback_request)
    elif revert and not allow_local:
        raise ApprovalError("Rollback requires a separate operator SSH signature or explicit local authorization.")
    if retry:
        return _finish_revert(
            repo_root, proposal, commit, memory, last, revert=revert, authority=authority, request=rollback_request,
        )

    manifest = evaluation.get("manifest") or {}
    fixture, fingerprint = _fixture(fixture_path)
    if fingerprint["fixture_digest"] != manifest.get("fixture", {}).get("digest"):
        raise LoopError("Post-apply re-eval must use the eval fixture inputs the proposal was evaluated on.")
    baseline_digest = package_digest_at(repo_root, f"{commit}^")
    applied_digest = package_digest_at(repo_root, commit)
    signed = (manifest.get("baseline", {}).get("package_digest"), manifest.get("candidate", {}).get("package_digest"))
    parent = git_ok(repo_root, "rev-parse", f"{commit}^", what="rev-parse").strip()
    tree = git_ok(repo_root, "rev-parse", f"{commit}^{{tree}}", what="rev-parse").strip()
    if ((baseline_digest, applied_digest) != signed or parent != manifest.get("baseline", {}).get("commit")
            or tree != manifest.get("candidate", {}).get("tree")):
        raise LoopError("Applied commit does not match the evaluated baseline/candidate AEK source.")
    if heldout is None:
        raise LoopError(HELDOUT_WITHHELD)
    noise = _noise_record(repo_root, policy)
    if noise is None:
        raise LoopError("noise floor not estimated: run 'aek improve noise' first (fail-closed)")
    lock, lock_sha = _heldout_lock(repo_root, heldout)
    if noise[2] != manifest.get("noise_sha256"):
        raise LoopError("Post-apply re-eval must use the signed noise floor.")
    if lock_sha != manifest.get("heldout_lock_sha256"):
        raise LoopError(HELDOUT_WITHHELD)
    loaded, run_hashes = _load_suites(repo_root, suites, heldout)
    pre_apply = [ident for pair in (manifest.get("runs") or {}).values() for ident in pair.values()]
    used = {v for ident in pre_apply if isinstance(ident, dict) for v in ident.values()}
    applied_at = datetime.fromisoformat(last["recorded_at"])
    now = datetime.now(UTC)
    for name, pair in loaded.items():
        for run, sha in zip(pair, run_hashes[name], strict=True):
            started = datetime.fromisoformat(run["started_at"])
            completed = datetime.fromisoformat(run["completed_at"])
            reused = any(value in used for value in _run_identity(run, sha).values())
            if reused or not applied_at < started <= completed <= now:
                raise LoopError(HELDOUT_WITHHELD if name == "heldout" else
                                "Post-apply re-eval must use fresh runs started after apply.")
    inventory = expected_inventory(repo_root, fixture, fingerprint, heldout, lock["fixture_digest"])
    if {name: sorted(inventory[name].task_ids) for name in ("evolve", "regression")} != manifest.get("inventory"):
        raise LoopError("Post-apply re-eval must use the signed visible task inventories.")
    setups = manifest.get("setups") or {}
    for name, pair in loaded.items():
        if any(_setup_digest(run) != setups.get(name) for run in pair):
            raise LoopError(HELDOUT_WITHHELD if name == "heldout" else
                            f"Post-apply re-eval must use the signed {name} experiment setup.")
    result = _gate(
        loaded, inventory, proposal=proposal, policy=policy, noise=noise,
        baseline_digest=baseline_digest, candidate_digest=applied_digest,
    )
    if result.verdict == "not_run":
        raise LoopError("Post-apply re-eval incomplete: " + "; ".join(result.reasons))
    regressed = result.verdict == "vetoed"
    outcome = {
        "verdict": result.verdict,
        "reasons": result.reasons,
        "rollback": f"git revert --no-edit {commit}" if regressed else None,
        "reverted_by": None,
        "evidence_sha256": hashlib.sha256(request_bytes(dict(run_hashes))).hexdigest(),
    }
    record = _record_from(last)
    record.update(
        event="outcome",
        status="applied" if regressed and revert else ("regressed" if regressed else "confirmed"),
        reasons=result.reasons, observed_effect=result.observed, suite_floors=result.suite_floors,
        post_apply_outcome=outcome,
        disposition="remove" if regressed else ("retain" if result.verdict == "eligible" else "revise"),
    )
    record["provenance"] = {
        **record["provenance"],
        "eval_runs": record["provenance"]["eval_runs"] + _run_refs(
            {name: pair for name, pair in run_hashes.items() if name != "heldout"},
        ),
    }
    written = memory.append(record)
    if regressed and revert:
        return _finish_revert(repo_root, proposal, commit, memory, written, revert=True)
    return outcome


def _finish_revert(
    repo_root: Path, proposal: Proposal, commit: str, memory: ImprovementMemory, recorded: Mapping[str, Any],
    *, revert: bool, authority: SSHApproval | None = None, request: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resume a recorded regression without re-evaluating it or replacing its evidence."""
    outcome = dict(recorded["post_apply_outcome"])
    paths = list(proposal.diff.paths)
    proposal_id = proposal.proposal_id
    landed = _landed_revert(repo_root, proposal_id, commit, paths)
    if landed is None and not revert:
        return outcome
    outcome.pop("revert_error", None)
    failure = None
    if landed is not None:
        outcome.update(reverted_by=landed, reconciled=True)
    else:
        message = f"improve: revert {proposal_id}\n\nThis reverts commit {commit}.\n\n{_revert_trailer(proposal_id)}\n"
        try:
            if git(repo_root, "merge-base", "--is-ancestor", commit, "HEAD").returncode != 0:
                raise LoopError("Applied commit is no longer in HEAD history.")
            if git(repo_root, "diff", "--quiet", commit, "HEAD", "--", *paths).returncode != 0:
                raise LoopError("Applied paths changed after the apply commit.")
            if authority and request:
                authority.consume(repo_root, request)
            outcome["reverted_by"] = commit_patch(
                repo_root, proposal.diff_text, paths, message=message, expected_tree=f"{commit}^", reverse=True, disable_hooks=authority is not None,
            )
        except LoopError as exc:
            failure = exc
            outcome["revert_error"] = str(exc)
    record = _record_from(recorded)
    record.update(status="regressed", post_apply_outcome=outcome)
    try:
        memory.append(record)
    except (OSError, ValueError) as exc:
        if outcome["reverted_by"]:
            raise LoopError(
                f"Revert {outcome['reverted_by']} landed but memory could not record the outcome; "
                "re-run 'outcome --revert' to reconcile.",
            ) from exc
        raise
    if failure is not None:
        raise LoopError(f"Regression recorded but automatic revert failed: {failure}") from failure
    return outcome


_PROPOSER_FIELDS = (
    "seq", "proposal_id", "target", "kind", "event", "status", "disposition", "reasons", "root_cause", "files",
    "predicted_effect", "observed_effect", "suite_floors", "commit",
)


def proposer_view(repo_root: Path, *, target: str | None = None, paths: Sequence[str] = ()) -> dict[str, Any]:
    """Everything a proposer may read: a field-whitelisted memory projection, noise floor, and the
    annealed budget for the components (repo paths) it intends to edit."""
    policy = load_policy(repo_root)
    memory = ImprovementMemory(repo_root)
    budget = policy.budget_for_round(memory.round_for_components(paths)) if paths else None
    return {
        "memory": [{k: r[k] for k in _PROPOSER_FIELDS if k in r} for r in memory.relevant(target=target, paths=tuple(paths))],
        "removal_candidates": [r["proposal_id"] for r in memory.removal_candidates()],
        "noise_floor": _current_noise_floor(repo_root, policy)[0],
        "next_budget": None if budget is None else {
            "round": budget.round, "max_files": budget.max_files, "max_changed_lines": budget.max_changed_lines,
        },
        "allow_globs": list(policy.allow_globs),
    }

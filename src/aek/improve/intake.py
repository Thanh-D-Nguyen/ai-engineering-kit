"""Failure intake: turn evolve-suite eval runs into a proposer-visible failure bundle."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from aek.core.io import redact_secrets
from aek.core.schemas import validate_against_schema
from aek.eval.validate import validate_eval_run
from aek.improve.errors import LoopError
from aek.improve.heldout import (
    HELDOUT_WITHHELD,
    HeldOutStore,
    check_run_artifacts,
    deterministic_leak_count,
)

BUNDLE_SCHEMA = "improve-failure-bundle"
_EXCERPT_BYTES = 4000


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _excerpt(paths: Mapping[str, Path], trial: dict[str, Any], heldout: HeldOutStore) -> str | None:
    ref = (trial.get("artifacts") or {}).get("transcript_path")
    path = paths.get(ref) if isinstance(ref, str) else None
    if path is None:
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise ValueError(HELDOUT_WITHHELD) from None
    if deterministic_leak_count(text, heldout):
        return None
    return redact_secrets(text[-_EXCERPT_BYTES:])


def build_failure_bundle(
    run_paths: Sequence[Path], *, arm: str, heldout: HeldOutStore | None, repo_root: Path, fixture_path: Path,
) -> dict[str, Any]:
    """Collect failed trials from admissible evolve runs of the current source on ``fixture_path``.

    Runs containing any held-out task are refused (never proposer-visible). The remaining runs must
    pass the same admissibility checks as every other evidence consumer, so an infrastructure error,
    a check that never ran or a run of another fixture revision is never presented as an agent failure.
    """
    if heldout is None:
        raise ValueError(HELDOUT_WITHHELD)
    snapshots: list[tuple[dict[str, Any], str]] = []
    sidecars: list[dict[str, Path]] = []
    for path in run_paths:
        # Refusals name the run by position only: a filename or a validator diagnostic may carry
        # held-out content (proposer-safe projection, as for gate reasons).
        try:
            checked = path.resolve()
            raw = checked.read_bytes()
            data = validate_eval_run(json.loads(raw.decode("utf-8")))
            if data.get("operator_only") or deterministic_leak_count(json.dumps(data), heldout):
                raise ValueError(HELDOUT_WITHHELD)
            sidecars.append(check_run_artifacts(checked, data))
        except (OSError, ValueError, RuntimeError):
            raise ValueError(HELDOUT_WITHHELD) from None
        snapshots.append((data, hashlib.sha256(raw).hexdigest()))
    evolve, reasons = _admissibility(repo_root, fixture_path, snapshots, arm, heldout)
    if reasons:
        raise ValueError("Eval runs are not admissible for failure intake: " + "; ".join(reasons))
    runs: list[dict[str, str]] = []
    failures: list[dict[str, Any]] = []
    for paths, (data, sha) in zip(sidecars, snapshots, strict=True):
        runs.append({"run_id": data["run_id"], "sha256": sha})
        for trial in data["trials"]:
            if trial["arm"] != arm or trial["task_id"] not in evolve:
                continue
            outcomes = trial["outcomes"]
            if outcomes["acceptance_status"] == "PASS" and outcomes["regression_status"] in ("PASS", "NOT_APPLICABLE"):
                continue
            failures.append({
                "eval_run_id": data["run_id"],
                "task_id": trial["task_id"],
                "trial_index": trial["trial_index"],
                "acceptance_status": outcomes["acceptance_status"],
                "regression_status": outcomes["regression_status"],
                "excerpt": _excerpt(paths, trial, heldout),
            })
    bundle = {
        "schema_version": "1.0",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "arm": arm,
        "eval_runs": runs,
        "failures": failures,
    }
    validate_against_schema(bundle, BUNDLE_SCHEMA)
    if deterministic_leak_count(json.dumps(bundle), heldout):
        raise ValueError(HELDOUT_WITHHELD)
    return bundle


def _admissibility(
    repo_root: Path, fixture_path: Path, snapshots: Sequence[tuple[dict[str, Any], str]], arm: str,
    heldout: HeldOutStore,
) -> tuple[frozenset[str], list[str]]:
    from aek.eval.spec import fixture_fingerprint, load_fixture_spec
    from aek.improve.evidence import evidence_set_reasons, visible_inventory
    from aek.improve.gitops import is_git_checkout, package_digest_at

    if not is_git_checkout(repo_root):
        return frozenset(), ["git checkout required to bind intake runs to the current AEK source (fail-closed)"]
    try:
        fixture = load_fixture_spec(fixture_path)
        fingerprint = fixture_fingerprint(fixture)
        if any(t.task_id in heldout.task_ids for t in fixture.tasks):
            raise ValueError(HELDOUT_WITHHELD)
        evolve = visible_inventory(repo_root, fixture, fingerprint)["evolve"]
    except (OSError, ValueError, LoopError, yaml.YAMLError):
        raise ValueError(HELDOUT_WITHHELD) from None
    return evolve.task_ids, evidence_set_reasons(
        snapshots, evolve, arm, package_digest_at(repo_root, "HEAD"), what="intake",
    )


def load_failure_bundle(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    validate_against_schema(data, BUNDLE_SCHEMA)
    return data

"""Signed human approval via AEK's pluggable approval-verifier protocol (e.g. the git-ssh-tag verifier).

The verifier receives the same JSON request Base sends for decision steps
(``step_id``, ``artifact_set_sha256``, ``approver_identity``, ``decision``) plus ``run_id``,
and must print ``{"accepted": true, "artifact_set_sha256": <digest>, ...}``. The improve side is
stricter than Base: the response must bind the exact digest (top level or in an echoed ``request``),
and any identity/decision/run/step it echoes must equal the request. No verifier configured -> no
approval -> no apply. The proposer never holds signing keys: the owner signs out of band.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from aek.core.io import redact_secrets
from aek.improve.errors import ApprovalError
from aek.improve.policy import ImprovePolicy
from aek.quality.runner import run_deterministic_check

APPROVAL_STEP_ID = "improve-apply"


def approval_run_id(proposal_id: str) -> str:
    return f"improve-{proposal_id}"


def approval_digest(proposal_id: str, diff_sha256: str, evaluation_sha256: str) -> str:
    """artifact_set_sha256 binding the approval to the exact diff and the exact evaluation evidence."""
    body = {"proposal_id": proposal_id, "diff_sha256": diff_sha256, "evaluation_sha256": evaluation_sha256}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def verify_approval(
    repo_root: Path, policy: ImprovePolicy, *, proposal_id: str, digest: str, approver: str, decision: str,
) -> dict[str, Any]:
    """Run the configured verifier; return its (redacted) acceptance record or raise ``ApprovalError``."""
    if not policy.approval_verifier:
        raise ApprovalError(
            "No approval verifier configured in .aek/improve/policy.yaml (approval_verifier): apply refused."
        )
    request = {
        "run_id": approval_run_id(proposal_id),
        "step_id": APPROVAL_STEP_ID,
        "artifact_set_sha256": digest,
        "approver_identity": approver,
        "decision": decision,
    }
    result = run_deterministic_check(
        repo_root, {"command": policy.approval_verifier}, input_text=json.dumps(request) + "\n",
    )
    if result.status != "PASS":
        raise ApprovalError(f"Approval verifier did not accept: {result.reason or result.status}.")
    try:
        acceptance = json.loads(redact_secrets(result.stdout or ""))
    except ValueError as exc:
        raise ApprovalError("Approval verifier returned no valid acceptance record.") from exc
    if not isinstance(acceptance, dict) or acceptance.get("accepted") is not True:
        raise ApprovalError("Approval verifier refused the decision.")
    echoed = acceptance.get("request")
    views = [acceptance] + ([echoed] if isinstance(echoed, dict) else [])
    if not any(view.get("artifact_set_sha256") == digest for view in views):
        raise ApprovalError("Approval verifier response does not bind the requested artifact set; refusing.")
    for view in views:
        for key, expected in request.items():
            if key in view and view[key] != expected:
                raise ApprovalError(f"Approval verifier response disagrees with the request ({key}); refusing.")
    return acceptance

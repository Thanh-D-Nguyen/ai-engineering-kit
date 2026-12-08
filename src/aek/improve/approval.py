"""Operator SSH signatures and the explicit local improve approval protocol."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aek.core.io import redact_secrets
from aek.improve.errors import ApprovalError
from aek.improve.heldout import operator_paths
from aek.improve.policy import ImprovePolicy
from aek.quality.runner import run_deterministic_check

APPROVAL_STEP_ID = "improve-apply"
SSH_NAMESPACE = "aek-improve-v1"


def request_bytes(request: dict[str, Any]) -> bytes:
    """Canonical bytes signed through the standard OpenSSH detached signature format."""
    return (json.dumps(request, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def ssh_keygen_path() -> Path:
    """Select the system binary without searching a project-controlled working directory."""
    if os.name == "nt":
        system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        return system / "System32" / "OpenSSH" / "ssh-keygen.exe"
    return Path("/usr/bin/ssh-keygen")


@dataclass(frozen=True)
class SSHApproval:
    """Operator-supplied trust anchor and detached signature, kept outside all project worktrees."""

    allowed_signers: Path
    signature: Path

    def _trusted_files(self, repo_root: Path) -> tuple[Path, Path]:
        try:
            check = operator_paths(repo_root)
            paths = tuple(check(path) for path in (self.allowed_signers, self.signature))
            for path in paths:
                if not path.is_file() or (
                    os.name == "posix" and path.stat().st_mode & (stat.S_IWGRP | stat.S_IWOTH)
                ):
                    raise ValueError("invalid authority file")
            return paths[0], paths[1]
        except (OSError, ValueError) as exc:
            raise ApprovalError("Approval files must be operator-controlled regular files outside the worktrees.") from exc

    def verify(self, repo_root: Path, request: dict[str, Any]) -> dict[str, Any]:
        signers, signature = self._trusted_files(repo_root)
        ssh_keygen = ssh_keygen_path()
        if not ssh_keygen.is_file():
            raise ApprovalError("Operator approval requires OpenSSH ssh-keygen with detached signature support.")
        try:
            verified = subprocess.run(
                [str(ssh_keygen), "-Y", "verify", "-f", str(signers), "-I", request["approver_identity"],
                 "-n", SSH_NAMESPACE, "-s", str(signature)],
                cwd=signers.parent, input=request_bytes(request), capture_output=True,
                timeout=15, check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ApprovalError("Operator SSH approval verification failed.") from exc
        if verified.returncode:
            raise ApprovalError("Operator SSH signature did not authorize this request.")
        return {"accepted": True, "trust": "operator-ssh", "request": request}

    def consume(self, repo_root: Path, request: dict[str, Any]) -> None:
        signers, _ = self._trusted_files(repo_root)
        ledger = signers.parent / ".aek-approval-used"
        try:
            ledger.mkdir(mode=0o700, exist_ok=True)
            checked = operator_paths(repo_root)(ledger)
            if os.name == "posix" and checked.stat().st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                raise ValueError("invalid approval ledger permissions")
            key = hashlib.sha256(request_bytes(request)).hexdigest()
            with (checked / key).open("xb") as entry:
                entry.write(b"consumed\n")
                entry.flush()
                os.fsync(entry.fileno())
        except FileExistsError as exc:
            raise ApprovalError("Operator approval was already used. A new proposal and approval are required.") from exc
        except (OSError, ValueError) as exc:
            raise ApprovalError("The external approval replay ledger could not be updated.") from exc


def approval_request(proposal_id: str, digest: str, approver: str, decision: str) -> dict[str, str]:
    return {
        "run_id": approval_run_id(proposal_id),
        "step_id": "improve-rollback" if decision == "rollback" else APPROVAL_STEP_ID,
        "artifact_set_sha256": digest,
        "approver_identity": approver,
        "decision": decision,
    }



def approval_run_id(proposal_id: str) -> str:
    return f"improve-{proposal_id}"


def approval_digest(
    proposal_id: str, diff_sha256: str, evaluation_sha256: str, **scope: str,
) -> str:
    """artifact_set_sha256 binding the approval to the exact diff and the exact evaluation evidence."""
    body = {"proposal_id": proposal_id, "diff_sha256": diff_sha256, "evaluation_sha256": evaluation_sha256, **scope}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def verify_approval(
    repo_root: Path, policy: ImprovePolicy, *, proposal_id: str, digest: str, approver: str, decision: str,
    authority: SSHApproval | None = None, allow_local: bool = False,
) -> dict[str, Any]:
    """Run the configured verifier; return its (redacted) acceptance record or raise ``ApprovalError``."""
    request = approval_request(proposal_id, digest, approver, decision)
    if authority:
        return authority.verify(repo_root, request)
    if not allow_local:
        raise ApprovalError("Operator SSH approval is required. Workspace verifiers require explicit local authorization.")
    if not policy.approval_verifier:
        raise ApprovalError("No approval verifier configured for local use in .aek/improve/policy.yaml.")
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
    return {**acceptance, "trust": "workspace-local"}

"""``aek improve`` subcommands."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from aek.improve.approval import SSHApproval, request_bytes
from aek.improve.errors import ApprovalError, LoopError

_SUITE_HELP = "SUITE=PATH to an eval-run.json (suites: evolve, regression, heldout); repeat per suite"


def _print(data: Any) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


def _heldout(args: argparse.Namespace, root: Path, *, verify_lock: bool = True) -> Any:
    from aek.improve.heldout import load_heldout_store

    if not args.heldout_dir:
        return None
    return load_heldout_store(Path(args.heldout_dir), root, verify_lock=verify_lock)


def _suite_map(baselines: list[str] | None, candidates: list[str] | None) -> dict[str, tuple[Path, Path]]:
    def parse(items: list[str] | None, label: str) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for raw in items or []:
            name, sep, path = raw.partition("=")
            if not sep or not name.strip() or not path.strip():
                raise ValueError(f"--{label} expects SUITE=PATH, got '{raw}'")
            out[name.strip()] = Path(path.strip())
        return out

    base = parse(baselines, "baseline")
    cand = parse(candidates, "candidate")
    if set(base) != set(cand):
        raise ValueError("Every suite needs both --baseline and --candidate runs.")
    return {name: (base[name], cand[name]) for name in base}


def _cmd(args: argparse.Namespace) -> int:
    from aek.improve import loop
    from aek.improve.heldout import CommandCritic

    root = Path(args.repo).resolve()
    verb = args.improve_command
    if verb == "heldout-lock":
        _, path = loop.lock_heldout(root, Path(args.heldout_dir), Path(args.heldout_fixture))
        print(f"Locked held-out inputs in {path.relative_to(root).as_posix()}.")
        return 0
    if verb == "intake":
        from aek.improve.intake import build_failure_bundle

        bundle = build_failure_bundle(
            [Path(p) for p in args.run], arm=args.arm, heldout=_heldout(args, root), repo_root=root,
            fixture_path=Path(args.fixture),
        )
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Failure bundle: {len(bundle['failures'])} failure(s) -> {out.as_posix()}")
        return 0
    if verb == "noise":
        _print(loop.estimate_noise(root, [Path(p) for p in args.run], fixture_path=Path(args.fixture)))
        return 0
    if verb == "screen":
        critic = CommandCritic(root, args.critic_cmd) if args.critic_cmd else None
        result = loop.screen_proposal(
            root, Path(args.proposal), heldout=_heldout(args, root),
            bundle_path=Path(args.bundle) if args.bundle else None, critic=critic,
            quarantine_dir=Path(args.quarantine_dir) if args.quarantine_dir else None,
        )
        _print(result)
        return 0 if result["passed"] else 3
    if verb == "evaluate":
        result = loop.evaluate_proposal(
            root, args.proposal_id, _suite_map(args.baseline, args.candidate), fixture_path=Path(args.fixture),
            heldout=_heldout(args, root, verify_lock=False),
        )
        _print(result)
        return 0 if result["verdict"] == "eligible" else 3
    if verb == "approval-request":
        request = loop.signing_request(root, args.proposal_id, approver=args.by, decision=args.decision)
        sys.stdout.buffer.write(request_bytes(request))
        return 0
    authority = None
    if verb in ("decide", "apply", "outcome"):
        if bool(args.allowed_signers) != bool(args.signature) or (args.allowed_signers and args.allow_local_approval):
            raise ValueError("Supply both --allowed-signers and --signature, or use --allow-local-approval.")
        if args.allowed_signers:
            authority = SSHApproval(Path(args.allowed_signers), Path(args.signature))
    if verb == "decide":
        _print(loop.decide(root, args.proposal_id, approver=args.by, decision=args.decision,
                           authority=authority, allow_local=args.allow_local_approval))
        return 0
    if verb == "apply":
        _print(loop.apply_proposal(root, args.proposal_id, authority=authority, allow_local=args.allow_local_approval))
        return 0
    if verb == "outcome":
        result = loop.record_outcome(
            root, args.proposal_id, _suite_map(args.baseline, args.candidate), fixture_path=Path(args.fixture),
            heldout=_heldout(args, root), revert=args.revert,
            authority=authority, allow_local=args.allow_local_approval,
        )
        _print(result)
        return 3 if result["rollback"] and not result["reverted_by"] else 0
    if verb == "memory":
        _print(loop.proposer_view(root, target=args.target, paths=args.path or ()))
        return 0
    if verb == "graduate":
        from aek.eval.spec import load_fixture_spec
        from aek.improve.graduation import (
            balance_report,
            graduation_candidates,
            record_graduations,
        )

        fixture = load_fixture_spec(Path(args.fixture))
        runs = [loop.load_run_snapshot(Path(p), "graduation") for p in args.run]
        cands = graduation_candidates(root, fixture, runs, arm=args.arm, min_runs=args.min_runs)
        if args.write and cands:
            record_graduations(root, cands, fixture=fixture)
        _print({"graduated" if args.write else "candidates": cands, "balance": balance_report(fixture)})
        return 0
    raise ValueError(f"Unknown improve command '{verb}'")


def run(args: argparse.Namespace) -> int:
    try:
        return _cmd(args)
    except (ApprovalError, LoopError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        for note in getattr(exc, "__notes__", ()):  # e.g. a rejecting commit hook's output (operator only)
            print(note, file=sys.stderr)
        return 4 if isinstance(exc, ApprovalError) else 1


def register(sub: Any) -> None:
    """Attach ``aek improve`` and its verbs to the top-level subparsers."""
    p = sub.add_parser("improve", help="Gated self-improvement loop (screen, evaluate, signed apply, memory).")
    isub = p.add_subparsers(dest="improve_command", required=True)

    def verb(name: str, help_text: str) -> argparse.ArgumentParser:
        vp = isub.add_parser(name, help=help_text)
        vp.add_argument("-C", "--repo", default=".", help="Repository root (default: .)")
        vp.set_defaults(func=run)
        return vp

    def heldout_arg(vp: argparse.ArgumentParser, required: bool = False) -> None:
        vp.add_argument("--heldout-dir", required=required, help="Operator-only held-out store (outside the repo)")

    v = verb("heldout-lock", "Operator: record held-out task files and fixture by hash in .aek/improve/heldout.lock.json.")
    heldout_arg(v, required=True)
    v.add_argument("--heldout-fixture", required=True,
                   help="Operator-only held-out eval fixture manifest (outside the repo) the held-out runs use")
    v = verb("intake", "Build a proposer-visible failure bundle from evolve-suite eval runs.")
    v.add_argument("--run", action="append", required=True, help="eval-run.json (repeatable)")
    v.add_argument("--arm", default="aek", help="Arm to collect failures from (default: aek)")
    v.add_argument("--out", required=True, help="Output failure bundle path")
    v.add_argument("--fixture", required=True, help="Eval fixture manifest the runs were produced from")
    heldout_arg(v, required=True)
    v = verb("noise", "Estimate the noise floor from >=2 repeat runs of the unchanged pack.")
    v.add_argument("--run", action="append", required=True, help="eval-run.json of the unchanged pack (repeatable)")
    v.add_argument("--fixture", required=True, help="Eval fixture manifest the runs were produced from")
    v = verb("screen", "Register and screen a proposal (allowlist, budget, leakage, noise, complexity).")
    v.add_argument("proposal", help="Proposal JSON file")
    v.add_argument("--bundle", default=None, help="Failure bundle the evidence citations must resolve against")
    v.add_argument("--critic-cmd", default=None, help="Optional model-based leakage critic command")
    v.add_argument("--quarantine-dir", default=None,
                   help="Operator-only dir (outside the repo) that keeps payloads rejected for held-out content")
    heldout_arg(v)
    def authority_args(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--allowed-signers", help="Operator-controlled OpenSSH allowed signers file")
        parser.add_argument("--signature", help="Operator's detached signature over the canonical request")
        parser.add_argument("--allow-local-approval", action="store_true", help="Trust the workspace's local verifier")

    for name, text in (("evaluate", "Paired A/B + held-out + regression veto gates."),
                       ("outcome", "Post-apply re-eval; surfaces (or with --revert performs) rollback.")):
        v = verb(name, text)
        v.add_argument("proposal_id")
        v.add_argument("--fixture", required=True, help="Eval fixture manifest (evolve + regression tasks)")
        v.add_argument("--baseline", action="append", help=_SUITE_HELP)
        v.add_argument("--candidate", action="append", help=_SUITE_HELP)
        heldout_arg(v)
        if name == "outcome":
            authority_args(v)
            v.add_argument("--revert", action="store_true", help="git revert the applied commit if it regressed")
    v = verb("approval-request", "Emit canonical bytes for the operator to sign with OpenSSH.")
    v.add_argument("proposal_id")
    v.add_argument("--by", required=True, help="Approver identity")
    v.add_argument("--decision", choices=["approve", "reject", "rollback"], default="approve")
    v = verb("decide", "Record an operator-signed approval decision.")
    authority_args(v)
    v.add_argument("proposal_id")
    v.add_argument("--by", required=True, help="Approver identity")
    v.add_argument("--decision", choices=["approve", "reject"], default="approve")
    v = verb("apply", "Apply an approved proposal as one commit (re-verifies the signed approval).")
    authority_args(v)
    v.add_argument("proposal_id")
    v = verb("memory", "Proposer view: relevant memory, removal candidates, noise floor, next edit budget.")
    v.add_argument("--target", default=None, help="Filter memory by proposal target label")
    v.add_argument("--path", action="append", default=None,
                   help="Repo path the next proposal edits (repeatable): filters memory and sets the annealed budget")
    v = verb("graduate", "Graduate saturated capability tasks to the regression suite.")
    v.add_argument("--fixture", required=True)
    v.add_argument("--run", action="append", required=True)
    v.add_argument("--arm", default="aek")
    v.add_argument("--min-runs", type=int, default=3)
    v.add_argument("--write", action="store_true", help="Record graduations in .aek/improve/graduations.json")

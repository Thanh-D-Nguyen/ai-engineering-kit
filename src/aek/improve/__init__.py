"""Gated self-improvement loop: failure intake -> bounded proposal -> screening -> paired A/B ->
hidden held-out + regression veto -> signed approval -> apply + re-eval -> improvement memory.

See ``docs/self-improvement-loop.md``. The proposer is an external agent; no LLM client lives here.
Public names are resolved lazily so ``aek.cli`` start-up never imports the eval harness.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, str] = {
    "ApprovalError": "aek.improve.errors",
    "LoopError": "aek.improve.errors",
    "approval_digest": "aek.improve.approval",
    "verify_approval": "aek.improve.approval",
    "blind_compare": "aek.improve.gates",
    "evaluate": "aek.improve.gates",
    "screen": "aek.improve.gates",
    "CriticVerdict": "aek.improve.heldout",
    "HeldOutStore": "aek.improve.heldout",
    "LeakageCritic": "aek.improve.heldout",
    "load_heldout_store": "aek.improve.heldout",
    "apply_proposal": "aek.improve.loop",
    "decide": "aek.improve.loop",
    "estimate_noise": "aek.improve.loop",
    "evaluate_proposal": "aek.improve.loop",
    "proposer_view": "aek.improve.loop",
    "record_outcome": "aek.improve.loop",
    "screen_proposal": "aek.improve.loop",
    "ImprovementMemory": "aek.improve.memory",
    "ImprovePolicy": "aek.improve.policy",
    "load_policy": "aek.improve.policy",
    "Proposal": "aek.improve.proposal",
    "load_proposal": "aek.improve.proposal",
    "parse_unified_diff": "aek.improve.proposal",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module 'aek.improve' has no attribute {name!r}")
    return getattr(import_module(module), name)

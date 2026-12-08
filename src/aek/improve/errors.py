"""Loop exceptions (import-light so ``aek.cli`` never loads the eval harness at startup)."""

from __future__ import annotations


class ApprovalError(RuntimeError):
    """Raised when signed approval is missing, refused, or does not bind to the artifacts."""


class LoopError(RuntimeError):
    """A loop precondition failed (fail-closed)."""

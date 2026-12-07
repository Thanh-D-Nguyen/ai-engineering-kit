"""Gated self-improvement loop: failure intake -> bounded proposal -> screening -> paired A/B ->
hidden held-out + regression veto -> signed approval -> apply + re-eval -> improvement memory.

See ``docs/self-improvement-loop.md``. The proposer is an external agent; no LLM client lives here.
The entry points are ``aek improve`` (``aek.improve.cli``) and ``aek.improve.loop``. This package
module stays import-light so ``aek.cli`` start-up never loads the eval harness.
"""

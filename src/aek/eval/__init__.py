"""Decoupled Controlled Paired A/B Evaluation Harness for AEK (Phase 4)."""

from __future__ import annotations

from aek.eval.grading import (
    DiffMetrics,
    GradingResult,
    collect_aek_evidence,
    compute_diff_metrics,
    count_unsupported_claims,
    grade_workspace,
    measure_context_injected_bytes,
)
from aek.eval.harness import EvalExecutionOutput, run_eval, setup_arm_workspace
from aek.eval.report import format_markdown_report, summarize_eval_run
from aek.eval.runners import (
    AgentRunner,
    AgentRunRequest,
    AgentRunResult,
    AntigravityRunner,
    ClaudeCodeRunner,
    CommandAgentRunner,
    get_runner,
)
from aek.eval.spec import (
    ABLATION_ARMS,
    STANDARD_ARMS,
    VALID_ARMS,
    EvalFixtureSpec,
    EvalTaskSpec,
    HeldConstantControls,
    HiddenFileSpec,
    load_fixture_spec,
    validate_arms,
)
from aek.eval.validate import validate_eval_run, validate_eval_run_file

__all__ = [
    "ABLATION_ARMS",
    "STANDARD_ARMS",
    "VALID_ARMS",
    "AgentRunRequest",
    "AgentRunResult",
    "AgentRunner",
    "AntigravityRunner",
    "ClaudeCodeRunner",
    "CommandAgentRunner",
    "DiffMetrics",
    "EvalExecutionOutput",
    "EvalFixtureSpec",
    "EvalTaskSpec",
    "GradingResult",
    "HeldConstantControls",
    "HiddenFileSpec",
    "collect_aek_evidence",
    "compute_diff_metrics",
    "count_unsupported_claims",
    "format_markdown_report",
    "get_runner",
    "grade_workspace",
    "load_fixture_spec",
    "measure_context_injected_bytes",
    "run_eval",
    "setup_arm_workspace",
    "summarize_eval_run",
    "validate_arms",
    "validate_eval_run",
    "validate_eval_run_file",
]

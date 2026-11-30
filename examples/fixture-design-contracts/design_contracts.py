"""Synthetic design source and consumer covering the M2 supplement contracts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from aek.core.io import atomic_write_text, ensure_repo_contained_path, quote_command_arg
from aek.core.runs import RunStepSpec, StepContext, StepResult
from aek.core.state import sha256_text
from aek.core.workflows import WorkflowSpec

ARTIFACT = "design.json"
APPROVAL_STEP = "approve-design"
APPROVAL_TOOL = Path(__file__).with_name("verify_approval.py")
BASELINE_SHA256 = sha256_text('{"title":"Vocabulary"}\n')
BASELINE_SET_SHA256 = sha256_text(json.dumps({ARTIFACT: BASELINE_SHA256}, separators=(",", ":")))

SOURCE = WorkflowSpec("design-source", (
    RunStepSpec(
        "build-design", "Build the selected screen",
        inputs=({"artifact": "items.json", "select": ["screen"]},),
        required_evidence=(ARTIFACT,),
        output_schemas={ARTIFACT: "fixture-design-contracts:screen"},
    ),
    RunStepSpec(
        APPROVAL_STEP, "Approve the design", kind="decision", quality_gates=("human",),
        verifier=f"{quote_command_arg(sys.executable)} {quote_command_arg(str(APPROVAL_TOOL))}",
    ),
    RunStepSpec(
        "publish-design", "Mark the design as published",
        inputs=({"artifact": ARTIFACT},), required_evidence=("published.txt",),
    ),
))


def consumer(name: str, approval_ref: str) -> WorkflowSpec:
    return WorkflowSpec(name, (
        RunStepSpec(
            "consume-design", "Copy the approved screen",
            inputs=({
                "run": "upstream", "artifact": ARTIFACT,
                "sha256": BASELINE_SHA256, "approval_ref": approval_ref,
            },),
            required_evidence=("consumed.json",),
        ),
    ))


CONSUMER = consumer("design-consumer", f"{APPROVAL_STEP}:{BASELINE_SET_SHA256}")
WRONG_APPROVAL = consumer("design-wrong-approval", f"{APPROVAL_STEP}:{'0' * 64}")


def build(context: StepContext) -> StepResult:
    source = ensure_repo_contained_path(context.project_root, "items.json")
    screen = json.loads(source.read_text(encoding="utf-8"))["screen"]
    path = ensure_repo_contained_path(context.project_root, ARTIFACT)
    atomic_write_text(path, json.dumps(screen, ensure_ascii=False, separators=(",", ":")) + "\n")
    return StepResult()


def publish(context: StepContext) -> StepResult:
    path = ensure_repo_contained_path(context.project_root, "published.txt")
    atomic_write_text(path, "published\n")
    return StepResult()


def consume(context: StepContext) -> StepResult:
    source = ensure_repo_contained_path(context.project_root, ARTIFACT)
    path = ensure_repo_contained_path(context.project_root, "consumed.json")
    atomic_write_text(path, source.read_text(encoding="utf-8"))
    return StepResult()


HANDLERS = {"build-design": build, "publish-design": publish, "consume-design": consume}

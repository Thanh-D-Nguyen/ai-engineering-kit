"""Synthetic vocabulary-screen design workflow using only AEK Base APIs."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aek.core.io import atomic_write_text, ensure_repo_contained_path, quote_command_arg
from aek.core.runs import RunStepSpec
from aek.core.schemas import validate_against_schema_dict
from aek.core.state import sha256_file
from aek.core.workflows import StepSpec, WorkflowSpec
from aek.quality.gates import execute_deterministic_check_entry

if TYPE_CHECKING:
    from aek.core.runs import StepContext, StepResult

WORKFLOW = WorkflowSpec(
    name="basic-design",
    steps=(
        StepSpec("survey_inputs", "Read the supplied design brief", read_only=True),
        StepSpec("draft_design", "Draft a small design document", required_evidence=("draft.txt",)),
        StepSpec(
            "review_gate",
            "Check the draft's required sections",
            required_evidence=("draft-review.json",),
            skills=("design-review",),
            quality_gates=("draft-structure",),
            read_only=True,
        ),
        StepSpec(
            "render_deliverable",
            "Render the checked document as plain text",
            required_evidence=("deliverables/design.txt",),
        ),
        RunStepSpec(
            "agent-review",
            "Review the rendered design and write design-notes.txt",
            required_evidence=("design-notes.txt",),
            skills=("design-review",),
            inputs=("deliverables/design.txt",),
            kind="agent",
        ),
        RunStepSpec(
            "decision-approve",
            "Accept or reject the rendered design and review notes",
            quality_gates=("human",),
            kind="decision",
        ),
    ),
)
RULES_LINES = (
    "## Fixture design pack",
    "- Follow basic-design: survey_inputs → draft_design → review_gate → render_deliverable.",
    "- Write design-notes.txt after reviewing the rendered design, then resume for the approval decision.",
    "- Preserve the supplied brief and cite the rendered file in run evidence.",
    "- Record aesthetic review as NOT_RUN until it is performed.",
)

STEP_IDS = [step.id for step in WORKFLOW.steps]
STATE_SCHEMA = {
    "type": "object",
    "required": ["run_id", "pack_id", "workflow", "steps"],
    "properties": {
        "run_id": {"type": "string", "minLength": 1},
        "workflow": {"const": WORKFLOW.name},
        "pack_id": {"const": "fixture-design"},
        "steps": {
            "type": "array",
            "minItems": len(STEP_IDS),
            "maxItems": len(STEP_IDS),
            "prefixItems": [
                {
                    "type": "object",
                    "required": ["id", "status"],
                    "properties": {"id": {"const": step_id}, "status": {"type": "string"}},
                }
                for step_id in STEP_IDS
            ],
        },
    },
}
EVIDENCE_SCHEMA = {
    "type": "object",
    "required": ["run_id", "step_id", "status", "outputs_fingerprint", "gates"],
    "properties": {
        "run_id": {"type": "string", "minLength": 1},
        "step_id": {"enum": STEP_IDS},
        "status": {"enum": ["PASS", "FAIL"]},
        "outputs_fingerprint": {
            "type": "object",
            "additionalProperties": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        },
        "gates": {"type": "object"},
    },
    "if": {"properties": {"step_id": {"const": "review_gate"}}},
    "then": {
        "properties": {
            "gates": {
                "required": ["draft-structure", "aesthetic-review"],
                "properties": {
                    "draft-structure": {"enum": ["PASS", "FAIL", "NOT_RUN"]},
                    "aesthetic-review": {"const": "NOT_RUN"},
                },
            },
        },
    },
}

def validate_state(data: dict[str, Any]) -> None:
    validate_against_schema_dict(data, STATE_SCHEMA, schema_name="fixture-design-state")


def validate_evidence(data: dict[str, Any]) -> None:
    validate_against_schema_dict(data, EVIDENCE_SCHEMA, schema_name="fixture-design-evidence")


def _fingerprint(root: Path, path: str) -> dict[str, str]:
    return {path: sha256_file(ensure_repo_contained_path(root, path))}


def survey_inputs(context: StepContext) -> StepResult:
    from aek.core.runs import StepResult

    root = context.project_root
    brief = ensure_repo_contained_path(root, "brief.txt")
    if not brief.read_text(encoding="utf-8").strip():
        raise ValueError("The design brief is empty")
    return StepResult(inputs_fingerprint=_fingerprint(root, "brief.txt"))


def draft_design(context: StepContext) -> StepResult:
    from aek.core.runs import StepResult

    root = context.project_root
    brief = ensure_repo_contained_path(root, "brief.txt").read_text(encoding="utf-8").strip()
    draft = ensure_repo_contained_path(root, "draft.txt")
    atomic_write_text(draft, f"Intent: {brief}\nLayout: one word, reading hint, then reveal action.\n")
    return StepResult(
        inputs_fingerprint=_fingerprint(root, "brief.txt"),
        outputs_fingerprint=_fingerprint(root, "draft.txt"),
        evidence_refs=("draft.txt",),
    )


def review_gate(context: StepContext) -> StepResult:
    from aek.core.runs import StepResult

    root = context.project_root
    inputs = _fingerprint(root, "draft.txt")
    code = (
        "from pathlib import Path; "
        "lines = Path('draft.txt').read_text(encoding='utf-8').splitlines(); "
        "raise SystemExit(0 if all(any(line.startswith(section) for line in lines) "
        "for section in ('Intent: ', 'Layout: ')) else 1)"
    )
    check = execute_deterministic_check_entry(
        root,
        {
            "id": "draft-structure",
            "kind": "document-structure",
            "command": f"{quote_command_arg(sys.executable)} -c {quote_command_arg(code)}",
        },
        required=True,
        inputs_fingerprint=inputs,
    )
    review_path = "draft-review.json"
    atomic_write_text(
        ensure_repo_contained_path(root, review_path),
        json.dumps(check, indent=2) + "\n",
    )
    return StepResult(
        inputs_fingerprint=inputs,
        outputs_fingerprint=_fingerprint(root, review_path),
        evidence_refs=(review_path,),
        gates={"draft-structure": check["status"], "aesthetic-review": "NOT_RUN"},
        exit_code=check["exit_code"],
    )


def render_deliverable(context: StepContext) -> StepResult:
    from aek.core.runs import StepResult

    root = context.project_root
    draft = ensure_repo_contained_path(root, "draft.txt")
    relative_path = "deliverables/design.txt"
    artifact = ensure_repo_contained_path(root, relative_path)
    atomic_write_text(artifact, draft.read_text(encoding="utf-8"))
    return StepResult(
        inputs_fingerprint=_fingerprint(root, "draft.txt"),
        outputs_fingerprint=_fingerprint(root, relative_path),
        evidence_refs=(relative_path,),
    )


HANDLERS = {
    "survey_inputs": survey_inputs,
    "draft_design": draft_design,
    "review_gate": review_gate,
    "render_deliverable": render_deliverable,
}

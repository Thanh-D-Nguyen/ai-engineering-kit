"""Synthetic vocabulary-screen design workflow using only AEK Base APIs."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Protocol

from aek.core.io import atomic_write_text, ensure_repo_contained_path, quote_command_arg
from aek.core.schemas import validate_against_schema_dict
from aek.core.state import sha256_file
from aek.core.workflows import StepSpec, WorkflowSpec
from aek.quality.gates import execute_deterministic_check_entry

WORKFLOW = WorkflowSpec(
    name="basic-design",
    steps=(
        StepSpec("survey_inputs", "Read the supplied design brief", read_only=True),
        StepSpec("draft_design", "Draft a small design document"),
        StepSpec(
            "review_gate",
            "Check the draft's required sections",
            required_evidence=("draft-structure",),
            skills=("design-review",),
            quality_gates=("draft-structure",),
            read_only=True,
        ),
        StepSpec("render_deliverable", "Render the checked document as plain text"),
    ),
)
RULES_LINES = (
    "## Fixture design pack",
    "- Follow basic-design: survey_inputs → draft_design → review_gate → render_deliverable.",
    "- Preserve the supplied brief and cite the rendered file in run evidence.",
    "- Record aesthetic review as NOT_RUN until it is performed.",
)

STEP_IDS = [step.id for step in WORKFLOW.steps]
STATE_SCHEMA = {
    "type": "object",
    "required": ["run_id", "workflow"],
    "properties": {
        "run_id": {"type": "string", "minLength": 1},
        "workflow": {"const": WORKFLOW.name},
        "phases": {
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
    "properties": {
        "workflow": {"const": WORKFLOW.name},
        "artifacts": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["path", "sha256"],
                "properties": {
                    "path": {"type": "string", "minLength": 1},
                    "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                },
            },
        },
        "deterministic": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "status", "exit_code"],
                "properties": {
                    "id": {"const": "draft-structure"},
                    "status": {"enum": ["PASS", "FAIL", "PARTIAL", "NOT_RUN", "NOT_APPLICABLE"]},
                    "exit_code": {"type": ["integer", "null"]},
                },
            },
        },
    },
}


def validate_state(data: dict[str, Any]) -> None:
    validate_against_schema_dict(data, STATE_SCHEMA, schema_name="fixture-design-state")


def validate_evidence(data: dict[str, Any]) -> None:
    validate_against_schema_dict(data, EVIDENCE_SCHEMA, schema_name="fixture-design-evidence")


class StepContext(Protocol):
    root: Path


def _fingerprint(root: Path, path: str) -> dict[str, str]:
    return {path: sha256_file(ensure_repo_contained_path(root, path))}


def survey_inputs(context: StepContext) -> dict[str, Any]:
    root = context.root
    brief = ensure_repo_contained_path(root, "brief.txt")
    if not brief.read_text(encoding="utf-8").strip():
        raise ValueError("The design brief is empty")
    return {
        "inputs_fingerprint": _fingerprint(root, "brief.txt"),
        "outputs_fingerprint": {},
        "evidence": ["brief.txt"],
    }


def draft_design(context: StepContext) -> dict[str, Any]:
    root = context.root
    brief = ensure_repo_contained_path(root, "brief.txt").read_text(encoding="utf-8").strip()
    draft = ensure_repo_contained_path(root, "draft.txt")
    atomic_write_text(draft, f"Intent: {brief}\nLayout: one word, reading hint, then reveal action.\n")
    return {
        "inputs_fingerprint": _fingerprint(root, "brief.txt"),
        "outputs_fingerprint": _fingerprint(root, "draft.txt"),
        "evidence": ["draft.txt"],
    }


def review_gate(context: StepContext) -> dict[str, Any]:
    root = context.root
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
    return {
        "inputs_fingerprint": inputs,
        "outputs_fingerprint": {},
        "evidence": ["evidence.json#draft-structure"],
        "gate_result": check,
    }


def render_deliverable(context: StepContext) -> dict[str, Any]:
    root = context.root
    draft = ensure_repo_contained_path(root, "draft.txt")
    relative_path = "deliverables/design.txt"
    artifact = ensure_repo_contained_path(root, relative_path)
    atomic_write_text(artifact, draft.read_text(encoding="utf-8"))
    return {
        "inputs_fingerprint": _fingerprint(root, "draft.txt"),
        "outputs_fingerprint": _fingerprint(root, relative_path),
        "evidence": [relative_path],
    }


HANDLERS = {
    "survey_inputs": survey_inputs,
    "draft_design": draft_design,
    "review_gate": review_gate,
    "render_deliverable": render_deliverable,
}

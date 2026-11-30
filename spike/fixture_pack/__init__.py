"""External consumer fixture: one ordered design workflow, importing only Base."""

from aek.core.schemas import validate_against_schema_dict
from aek.core.workflows import StepSpec, WorkflowSpec

WORKFLOW = WorkflowSpec(
    name="basic-design",
    steps=(
        StepSpec("survey_inputs", "Read the supplied design brief", read_only=True),
        StepSpec("draft_design", "Draft a small design document"),
        StepSpec(
            "review_gate",
            "Check the draft's required sections",
            required_evidence=("draft-structure",),
            quality_gates=("draft-structure",),
            read_only=True,
        ),
        StepSpec("render_deliverable", "Render the checked document as plain text"),
    ),
)
WORKFLOWS = {WORKFLOW.name: WORKFLOW}
RULES_LINES = (
    "## Fixture design pack",
    "- Follow basic-design: survey_inputs → draft_design → review_gate → render_deliverable.",
    "- Preserve the supplied brief and cite the rendered file in run evidence.",
    "- The review gate checks document structure only; aesthetic review is NOT_RUN.",
)

# Pack-owned schemas are supplied through Base's validator hooks, rather than
# disabling validation or reusing engineering's task/evidence contracts.
STATE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["run_id", "workflow", "phases", "updated_at"],
    "properties": {
        "run_id": {"const": "design-001"},
        "workflow": {"const": WORKFLOW.name},
        "updated_at": {"type": "string", "format": "date-time"},
        "phases": {
            "type": "array",
            "minItems": 4,
            "maxItems": 4,
            "prefixItems": [
                {
                    "type": "object",
                    "required": ["id", "status", "inputs_fingerprint", "evidence"],
                    "properties": {
                        "id": {"const": step.id},
                        "status": {"enum": ["pending", "completed", "stale"]},
                        "inputs_fingerprint": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                        },
                        "evidence": {"type": "array", "items": {"type": "string"}},
                    },
                }
                for step in WORKFLOW.steps
            ],
        },
    },
}
EVIDENCE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "run_id",
        "workflow",
        "artifacts",
        "deterministic",
        "semantic",
        "overall_status",
    ],
    "properties": {
        "run_id": {"const": "design-001"},
        "workflow": {"const": WORKFLOW.name},
        "artifacts": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["path", "sha256"],
                "properties": {
                    "path": {"const": "deliverables/design.txt"},
                    "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                },
            },
        },
        "deterministic": {"type": "array", "minItems": 1, "items": {"type": "object"}},
        "semantic": {"type": "array", "minItems": 1, "items": {"type": "object"}},
        "overall_status": {
            "enum": ["PASS", "FAIL", "PARTIAL", "NOT_RUN", "NOT_APPLICABLE"]
        },
    },
}


def validate_state(data):
    validate_against_schema_dict(data, STATE_SCHEMA, schema_name="fixture-state")


def validate_evidence(data):
    validate_against_schema_dict(data, EVIDENCE_SCHEMA, schema_name="fixture-evidence")

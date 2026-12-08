"""Tests for bundled JSON Schemas and thin eval validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aek.cli import main
from aek.core.schemas import SchemaValidationError, validate_against_schema

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_bundled_schemas_match_contracts() -> None:
    contracts_dir = REPO_ROOT / "contracts"
    bundled_dir = REPO_ROOT / "src" / "aek" / "assets" / "schemas"
    contract_files = sorted(p.name for p in contracts_dir.glob("*.schema.json"))
    bundled_files = sorted(p.name for p in bundled_dir.glob("*.schema.json"))
    assert contract_files == [
        "eval-run.schema.json",
        "evidence.schema.json",
        "improve-failure-bundle.schema.json",
        "improve-memory-record.schema.json",
        "improve-proposal.schema.json",
        "project.schema.json",
        "run-state.schema.json",
        "task-state.schema.json",
    ]
    assert bundled_files == contract_files
    for name in contract_files:
        assert (bundled_dir / name).read_text(encoding="utf-8") == (
            contracts_dir / name
        ).read_text(encoding="utf-8")


def test_project_schema_rejects_unimplemented_adapter() -> None:
    payload = {
        "schema_version": "1.0",
        "project": {"name": "demo"},
        "profile": "standard",
        "adapters": ["windsurf"],
    }
    with pytest.raises(SchemaValidationError):
        validate_against_schema(payload, "project")


def test_project_schema_accepts_all_phase3_adapters() -> None:
    payload = {
        "schema_version": "1.0",
        "project": {"name": "demo"},
        "profile": "standard",
        "adapters": ["antigravity", "claude-code", "codex", "copilot", "generic"],
    }
    validate_against_schema(payload, "project")


def test_p2_schema_min_items_rejects_empty_phases_and_zero_trials() -> None:
    empty_phases_state = {
        "schema_version": "1.0",
        "task_id": "t1",
        "created_at": "2026-11-24T00:00:00Z",
        "updated_at": "2026-11-24T00:00:00Z",
        "base_commit": "UNCOMMITTED",
        "intent": "feature",
        "profile": "standard",
        "classification": {
            "complexity": "low",
            "risk": "low",
            "signals": {"target_files": ["a.py"], "sensitive_paths_matched": []},
        },
        "route": {
            "path": "FAST",
            "selected_skills": ["aek-feature"],
            "rationale": "low complexity, low risk",
        },
        "context_manifest": {"provider": "git-filesystem", "pointers": []},
        "phases": [],
    }
    with pytest.raises(SchemaValidationError, match="phases"):
        validate_against_schema(empty_phases_state, "task-state")

    zero_trials_eval = {
        "schema_version": "1.0",
        "run_id": "run-000",
        "run_mode": "DRY_RUN",
        "started_at": "2026-11-24T00:00:00Z",
        "completed_at": "2026-11-24T00:01:00Z",
        "controls": {
            "agent_name": "antigravity",
            "model_id": "gemini-4-neon",
            "aek_version": "0.1.0",
            "timeout_seconds": 120,
            "trials_per_arm": 1,
        },
        "trials": [],
    }
    with pytest.raises(SchemaValidationError, match="trials"):
        validate_against_schema(zero_trials_eval, "eval-run")


def test_evidence_schema_rejects_partial_deterministic_state() -> None:
    payload = {
        "schema_version": "1.0",
        "task_id": "t1",
        "generated_at": "2026-11-24T00:00:00Z",
        "git_head": "UNCOMMITTED",
        "working_tree_dirty": False,
        "profile": "standard",
        "route_path": "FAST",
        "overall_status": "PARTIAL",
        "stale": False,
        "deterministic": [
            {
                "id": "pytest",
                "kind": "test",
                "required": True,
                "status": "PARTIAL",
                "command": "pytest -q",
                "inputs_fingerprint": {},
                "cached": False,
            }
        ],
        "semantic": [],
        "human_decisions": [],
    }
    with pytest.raises(SchemaValidationError):
        validate_against_schema(payload, "evidence")


def test_thin_eval_validate_command(tmp_path: Path) -> None:
    eval_file = tmp_path / "eval-run.json"
    valid_payload = {
        "schema_version": "1.0",
        "run_id": "run-001",
        "run_mode": "DRY_RUN",
        "started_at": "2026-11-24T00:00:00Z",
        "completed_at": "2026-11-24T00:01:00Z",
        "controls": {
            "agent_name": "antigravity",
            "model_id": "gemini-4-neon",
            "aek_version": "0.1.0",
            "timeout_seconds": 120,
            "trials_per_arm": 1,
        },
        "trials": [
            {
                "task_id": "bugfix-1",
                "fixture_name": "py-cli",
                "base_commit": "1234567",
                "arm": "aek",
                "profile": "standard",
                "trial_index": 1,
                "outcomes": {
                    "acceptance_status": "PASS",
                    "regression_status": "PASS",
                    "first_pass_success": True,
                    "unsupported_claims": 0,
                },
                "metrics": {
                    "wall_clock_seconds": 12.5,
                    "human_interventions": 0,
                    "files_changed": 1,
                    "lines_added": 5,
                    "lines_deleted": 2,
                },
            }
        ],
    }
    eval_file.write_text(json.dumps(valid_payload), encoding="utf-8")
    assert main(["eval", "--validate", str(eval_file)]) == 0

    invalid_payload = dict(valid_payload)
    invalid_payload["run_mode"] = "FAKE"
    eval_file.write_text(json.dumps(invalid_payload), encoding="utf-8")
    assert main(["eval", "--validate", str(eval_file)]) == 1

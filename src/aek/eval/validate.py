"""Schema validation helpers for AEK ``eval-run.json`` artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aek.core.schemas import validate_against_schema


def validate_eval_run(data: dict[str, Any]) -> dict[str, Any]:
    """Validate an in-memory ``eval-run`` payload against ``eval-run.schema.json``."""
    validate_against_schema(data, "eval-run")
    return data


def validate_eval_run_file(path: Path) -> dict[str, Any]:
    """Load and validate an ``eval-run.json`` file against ``eval-run.schema.json``."""
    target = path.resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Eval run file not found: {target}")
    data = json.loads(target.read_text(encoding="utf-8"))
    return validate_eval_run(data)

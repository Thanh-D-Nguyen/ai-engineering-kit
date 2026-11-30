"""Bundled JSON Schema loading and Draft 2020-12 validation."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import lru_cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

_SCHEMA_NAME_RE = re.compile(r"^[a-z0-9-]+$")


class SchemaValidationError(ValueError):
    """Raised when a persisted or generated AEK artifact fails JSON Schema validation."""

    def __init__(self, schema_name: str, errors: list[str]) -> None:
        self.schema_name = schema_name
        self.errors = errors
        joined = "; ".join(errors)
        super().__init__(f"Schema validation failed for {schema_name}: {joined}")


@lru_cache(maxsize=8)
def load_schema(schema_name: str) -> dict[str, Any]:
    """Load a bundled schema by stem name (e.g. ``project``, ``task-state``)."""
    if not _SCHEMA_NAME_RE.fullmatch(schema_name):
        raise ValueError(f"Invalid schema name: '{schema_name}'")
    filename = f"{schema_name}.schema.json"
    schema_ref = resources.files("aek.assets").joinpath("schemas", filename)
    return json.loads(schema_ref.read_text(encoding="utf-8"))


def validate_against_schema_dict(
    data: Any,
    schema: Mapping[str, Any],
    *,
    schema_name: str = "custom",
) -> None:
    """Validate ``data`` against an in-memory Draft 2020-12 JSON Schema mapping."""
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    raw_errors = sorted(validator.iter_errors(data), key=lambda err: list(err.absolute_path))
    if not raw_errors:
        return

    formatted: list[str] = []
    for err in raw_errors:
        path = ".".join(str(part) for part in err.absolute_path) or "<root>"
        formatted.append(f"{path}: {err.message}")
    raise SchemaValidationError(schema_name, formatted)


def validate_against_schema(data: Any, schema_name: str) -> None:
    """Validate ``data`` against the named Draft 2020-12 contract schema."""
    validate_against_schema_dict(data, load_schema(schema_name), schema_name=schema_name)

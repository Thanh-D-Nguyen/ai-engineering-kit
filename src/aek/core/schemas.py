"""Bundled and pack JSON Schema loading and Draft 2020-12 validation."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import lru_cache
from importlib import resources
from pathlib import PureWindowsPath
from typing import TYPE_CHECKING, Any

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError
from referencing import Registry

from aek.core.io import ensure_repo_contained_path

if TYPE_CHECKING:
    from aek.core.packs import PackManifest

_SCHEMA_NAME_RE = re.compile(r"^[a-z0-9-]+$")


class SchemaValidationError(ValueError):
    """Raised when a persisted or generated AEK artifact fails JSON Schema validation."""

    def __init__(self, schema_name: str, errors: list[str]) -> None:
        self.schema_name = schema_name
        self.errors = errors
        joined = "; ".join(errors)
        super().__init__(f"Schema validation failed for {schema_name}: {joined}")


@lru_cache(maxsize=8)
def _load_bundled_schema(schema_name: str) -> dict[str, Any]:
    """Load a bundled schema by stem name (e.g. ``project``, ``task-state``)."""
    if not _SCHEMA_NAME_RE.fullmatch(schema_name):
        raise ValueError(f"Invalid schema name: '{schema_name}'")
    filename = f"{schema_name}.schema.json"
    schema_ref = resources.files("aek.assets").joinpath("schemas", filename)
    return json.loads(schema_ref.read_text(encoding="utf-8"))


def load_schema(
    schema_name: str, *, manifests: Mapping[str, PackManifest] | None = None,
) -> dict[str, Any] | bool:
    """Load a bundled stem or a namespaced schema from the supplied enabled manifests."""
    pack_id, separator, name = schema_name.partition(":")
    if not separator:
        return _load_bundled_schema(schema_name)
    if not pack_id or not _SCHEMA_NAME_RE.fullmatch(name):
        raise ValueError(f"Invalid schema name: '{schema_name}'")
    pack = manifests.get(pack_id) if manifests else None
    if pack is None:
        raise ValueError(f"Schema '{schema_name}' refers to an unknown or disabled pack.")
    relative = pack.schemas.get(name)
    if relative is None:
        raise ValueError(f"Pack schema '{schema_name}' is not declared.")
    try:
        if PureWindowsPath(relative).anchor:
            raise ValueError("schema path must be relative to the pack")
        path = ensure_repo_contained_path(pack.root, relative)
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
    except (OSError, ValueError, RuntimeError, SchemaError) as exc:
        raise SchemaValidationError(schema_name, [str(exc)]) from exc
    return schema


def validate_against_schema_dict(
    data: Any,
    schema: Mapping[str, Any] | bool,
    *,
    schema_name: str = "custom",
    registry: Registry[Any] | None = None,
) -> None:
    """Validate ``data`` against an in-memory Draft 2020-12 JSON Schema mapping."""
    options: dict[str, Any] = {"registry": registry} if registry is not None else {}
    validator = Draft202012Validator(schema, format_checker=FormatChecker(), **options)
    raw_errors = sorted(validator.iter_errors(data), key=lambda err: list(err.absolute_path))
    if not raw_errors:
        return

    formatted: list[str] = []
    for err in raw_errors:
        path = ".".join(str(part) for part in err.absolute_path) or "<root>"
        formatted.append(f"{path}: {err.message}")
    raise SchemaValidationError(schema_name, formatted)


def validate_against_schema(
    data: Any, schema_name: str, *, manifests: Mapping[str, PackManifest] | None = None,
) -> None:
    """Validate ``data`` against the named Draft 2020-12 contract schema."""
    validate_against_schema_dict(
        data, load_schema(schema_name, manifests=manifests), schema_name=schema_name, registry=Registry(),
    )

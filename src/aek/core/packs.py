"""Validation and resolution for explicitly selected, trusted local packs."""

from __future__ import annotations

import operator
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from importlib import import_module
from importlib.machinery import PathFinder
from pathlib import Path, PureWindowsPath
from threading import RLock
from types import ModuleType
from typing import TYPE_CHECKING, Any

import yaml

from aek import __version__
from aek.core.io import ensure_repo_contained_path
from aek.core.schemas import SchemaValidationError
from aek.core.workflows import WorkflowSpec

if TYPE_CHECKING:
    from aek.core.config import ProjectConfig

ENGINEERING_PACK_ID = "aek-engineering"
ENGINEERING_PACK_DIR = Path(__file__).resolve().parents[1] / "packs" / "engineering"
_IDENTIFIER = r"[A-Za-z_][A-Za-z_0-9]*"
_SKILL_NAME = r"[a-z0-9][a-z0-9-]{0,63}"
_VERSION = r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:\.(0|[1-9][0-9]*))?"
_COMPARATORS = {
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "==": operator.eq,
    "!=": operator.ne,
}
_IMPORT_LOCK = RLock()


@dataclass(frozen=True)
class PackManifest:
    id: str
    version: str
    root: Path
    workflows: dict[str, str]
    rules_ref: str | None
    skills: dict[str, Path]
    state_validator_ref: str | None
    evidence_validator_ref: str | None
    handlers_ref: str | None
    schemas: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ResolvedPack:
    manifest: PackManifest
    workflows: dict[str, WorkflowSpec]
    rules_lines: tuple[str, ...]
    state_validator: Callable[..., Any] | None
    evidence_validator: Callable[..., Any] | None
    handlers: dict[str, Callable[..., Any]]


class _EngineeringRunHandlers(dict[str, Callable[..., Any]]):
    """Reject run-engine handler lookups for engineering's planning workflows."""

    def get(self, key: str, default: Any = None) -> Any:
        raise ValueError("aek-engineering workflows run via 'aek plan' and 'aek verify'.")


def _error(root: Path, message: str) -> SchemaValidationError:
    return SchemaValidationError(f"pack ({root})", [message])


def _local_path(root: Path, path: str, label: str) -> Path:
    if Path(path).is_absolute() or PureWindowsPath(path).anchor:
        raise _error(root, f"{label} must be a relative path: {path!r}")
    try:
        return ensure_repo_contained_path(root, path, label=f"{label} {path!r}")
    except (ValueError, OSError, RuntimeError) as exc:
        raise _error(root, str(exc)) from exc


def _version_tuple(match: re.Match[str]) -> tuple[int, ...]:
    return tuple(int(part or "0") for part in match.groups())


def _check_compatibility(root: Path, constraint: Any) -> None:
    current = re.fullmatch(_VERSION, __version__)
    assert current is not None
    if not isinstance(constraint, str):
        raise _error(root, "aek must be a version range string")
    comparisons = []
    for clause in constraint.split(","):
        match = re.fullmatch(r"(>=|<=|==|!=|>|<)\s*" + _VERSION, clause.strip())
        if match is None:
            raise _error(root, f"Invalid aek version range {constraint!r}")
        op, *parts = match.groups()
        target = tuple(int(part or "0") for part in parts)
        comparisons.append(_COMPARATORS[op](_version_tuple(current), target))
    if not all(comparisons):
        raise _error(root, f"AEK {__version__} does not satisfy aek range {constraint!r}")


def _string_mapping(root: Path, raw: Any, field: str) -> dict[str, str]:
    if not isinstance(raw, dict) or any(
        not isinstance(key, str) or not key.strip()
        or not isinstance(value, str) or not value.strip()
        for key, value in raw.items()
    ):
        raise _error(root, f"{field} must map nonempty names to nonempty strings")
    return raw


def _attribute_ref(root: Path, module: str, attr: Any, field: str) -> str:
    if not isinstance(attr, str) or not re.fullmatch(_IDENTIFIER, attr):
        raise _error(root, f"{field} must be a Python attribute name")
    return f"{module}:{attr}"


def load_pack_manifest(pack_dir: Path) -> PackManifest:
    """Read a pack manifest and validate its fields and local asset paths."""
    root = pack_dir.resolve()
    path = _local_path(root, "pack.yaml", "Manifest")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise _error(root, f"Cannot read pack.yaml: {exc}") from exc
    if not isinstance(raw, dict):
        raise _error(root, "pack.yaml must contain a YAML mapping")
    schema_version = raw.get("schema_version")
    if type(schema_version) is not int or schema_version != 1:
        raise _error(root, f"Unknown schema_version {schema_version!r}; expected 1")

    pack_id = raw.get("id")
    if not isinstance(pack_id, str) or not pack_id.strip():
        raise _error(root, "Missing or invalid pack id")
    version = raw.get("version")
    if not isinstance(version, str) or not version.strip():
        raise _error(root, "Missing or invalid pack version")
    _check_compatibility(root, raw.get("aek"))
    module = raw.get("module")
    if not isinstance(module, str) or not re.fullmatch(rf"{_IDENTIFIER}(\.{_IDENTIFIER})*", module):
        raise _error(root, "module must be a dotted Python module name")

    workflows = {
        name: _attribute_ref(root, module, attr, f"Workflow {name!r}")
        for name, attr in _string_mapping(root, raw.get("workflows"), "workflows").items()
    }
    skills = {}
    for name, value in _string_mapping(root, raw.get("skills", {}), "skills").items():
        if not re.fullmatch(_SKILL_NAME, name):
            raise _error(root, f"Invalid skill name {name!r}")
        skill = _local_path(root, value, f"Skill {name!r}")
        if skill.name != "SKILL.md" or not skill.is_file():
            raise _error(root, f"Skill {name!r} must point to an existing SKILL.md: {value!r}")
        skills[name] = skill
    schemas = _string_mapping(root, raw.get("schemas", {}), "schemas")
    for name, value in schemas.items():
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise _error(root, f"Invalid schema name {name!r}")
        if not _local_path(root, value, f"Schema {name!r}").is_file():
            raise _error(root, f"Schema {name!r} must point to an existing file: {value!r}")
    _validate_module_path(root, module)

    def optional_ref(field: str) -> str | None:
        attr = raw.get(field)
        return None if attr is None else _attribute_ref(root, module, attr, field)

    return PackManifest(
        id=pack_id,
        version=version,
        root=root,
        workflows=workflows,
        rules_ref=optional_ref("rules"),
        skills=skills,
        state_validator_ref=optional_ref("state_validator"),
        evidence_validator_ref=optional_ref("evidence_validator"),
        handlers_ref=optional_ref("handlers"),
        schemas=schemas,
    )


def _validate_module_path(root: Path, name: str) -> None:
    search = [str(root)]
    qualified = ""
    for part in name.split("."):
        qualified = f"{qualified}.{part}" if qualified else part
        spec = PathFinder.find_spec(qualified, search)
        if spec is None:
            raise _error(root, f"Cannot find local module {name!r}")
        search = list(spec.submodule_search_locations or ())
        paths = search + ([spec.origin] if spec.origin else [])
        for path in paths:
            try:
                ensure_repo_contained_path(root, path, label=f"Module {name!r}")
            except (ValueError, OSError, RuntimeError) as exc:
                raise _error(root, str(exc)) from exc


def _import_local_module(root: Path, name: str) -> ModuleType:
    # Scope module cache keys to the directory so different projects can use the
    # same module name. The synthetic package also supports relative imports.
    namespace = "_aek_local_pack_" + sha256(str(root).encode()).hexdigest()
    with _IMPORT_LOCK:
        if namespace not in sys.modules:
            package = ModuleType(namespace)
            package.__path__ = [str(root)]
            sys.modules[namespace] = package
        entry = str(root)
        sys.path.insert(0, entry)
        try:
            return import_module(f"{namespace}.{name}")
        except Exception as exc:
            raise _error(root, f"Cannot import local module {name!r}: {exc}") from exc
        finally:
            sys.path.remove(entry)


def _resolve_manifest(manifest: PackManifest) -> ResolvedPack:
    root = manifest.root
    imported = None

    def get_attr(ref: str) -> Any:
        nonlocal imported
        module, attr = ref.split(":", 1)
        if imported is None:
            imported = _import_local_module(root, module)
        try:
            return getattr(imported, attr)
        except AttributeError as exc:
            raise _error(root, f"Missing pack attribute {ref!r}") from exc

    def get_validator(ref: str | None, field: str) -> Callable[..., Any] | None:
        if ref is None:
            return None
        value = get_attr(ref)
        if not callable(value):
            raise _error(root, f"{field} attribute {ref!r} must resolve to a callable")
        return value

    workflows = {}
    for name, ref in manifest.workflows.items():
        workflow = get_attr(ref)
        if not isinstance(workflow, WorkflowSpec):
            raise _error(root, f"Workflow {name!r} attribute {ref!r} must resolve to a WorkflowSpec")
        step_ids = set()
        for step in workflow.steps:
            if step.id in step_ids:
                raise _error(root, f"Duplicate step id {step.id!r} in workflow {name!r}")
            step_ids.add(step.id)
        workflows[name] = workflow

    rules = get_attr(manifest.rules_ref) if manifest.rules_ref else ()
    if (
        not isinstance(rules, Sequence) or isinstance(rules, (str, bytes))
        or not all(isinstance(line, str) for line in rules)
    ):
        raise _error(root, "rules must resolve to a sequence of strings")

    handlers = get_attr(manifest.handlers_ref) if manifest.handlers_ref else {}
    if not isinstance(handlers, Mapping):
        raise _error(root, "handlers must resolve to a mapping of step ids to callables")
    for step_id, handler in handlers.items():
        if not isinstance(step_id, str) or not step_id or not callable(handler):
            raise _error(root, f"Handler for step {step_id!r} must resolve to a callable")

    return ResolvedPack(
        manifest=manifest,
        workflows=workflows,
        rules_lines=tuple(rules),
        state_validator=get_validator(manifest.state_validator_ref, "state_validator"),
        evidence_validator=get_validator(manifest.evidence_validator_ref, "evidence_validator"),
        handlers=(
            _EngineeringRunHandlers() if manifest.id == ENGINEERING_PACK_ID else dict(handlers)
        ),
    )


def resolve_pack(pack_dir: Path) -> ResolvedPack:
    """Validate the manifest and resolve its references to Python objects."""
    return _resolve_manifest(load_pack_manifest(pack_dir))


def resolve_enabled_packs(root: Path, config: ProjectConfig) -> list[ResolvedPack]:
    """Resolve selected packs in config order, checking ids and workflow names."""
    root = root.resolve()
    selections = config.raw.get("packs", [{"id": ENGINEERING_PACK_ID}])
    manifests = []
    pack_ids: set[str] = set()
    workflow_names: set[str] = set()
    skill_names: set[str] = set()
    for selection in selections:
        pack_id = selection["id"]
        if pack_id in pack_ids:
            raise _error(root, f"Duplicate pack id {pack_id!r}")
        pack_ids.add(pack_id)
        directory = (
            ENGINEERING_PACK_DIR if pack_id == ENGINEERING_PACK_ID
            else _local_path(root, selection["path"], f"Pack {pack_id!r}")
        )
        manifest = load_pack_manifest(directory)
        if manifest.id != pack_id:
            raise _error(root, f"Configured pack id {pack_id!r} does not match manifest id {manifest.id!r}")
        for name in manifest.workflows:
            if name in workflow_names:
                raise _error(root, f"Duplicate workflow name {name!r} in enabled packs")
            workflow_names.add(name)
        for name in manifest.skills:
            if name in skill_names:
                raise _error(root, f"Duplicate skill name {name!r} in enabled packs")
            skill_names.add(name)
        manifests.append(manifest)

    for name in config.workflows:
        if name not in workflow_names:
            raise _error(root, f"Configured workflow {name!r} is not provided by any selected pack")
    return [_resolve_manifest(manifest) for manifest in manifests]

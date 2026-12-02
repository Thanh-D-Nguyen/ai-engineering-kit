"""Ordered pack execution and content-based resume for .aek/runs records."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from importlib.resources import files
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING, Any, BinaryIO, Literal, NotRequired, TypedDict, cast

from aek import __version__
from aek.core.io import ensure_repo_contained_path, redact_secrets
from aek.core.schemas import validate_against_schema, validate_against_schema_dict
from aek.core.state import (
    TaskStateError,
    load_json_state,
    record_dir,
    save_json_state,
    sha256_file,
    sha256_text,
    utc_now_iso,
    validate_record_id,
)
from aek.core.workflows import StepSpec, WorkflowSpec, lookup_workflow
from aek.quality.gates import execute_deterministic_check_entry, save_evidence_file
from aek.quality.runner import run_deterministic_check

if TYPE_CHECKING:
    from aek.core.packs import PackManifest, ResolvedPack

RUNS_DIR = ".aek/runs"
RUN_EXIT_CODES = {
    "completed": 0,
    "failed": 1,
    "awaiting_agent": 2,
    "blocked_on_decision": 3,
    "rejected": 4,
}

_STEP_KINDS = ("tool", "agent", "decision")

# Keep the published contracts/run-state.schema.json in sync with this runtime copy.
# The contract directory is outside the installed package.
_RUN_STATE_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "AEK run state v1",
    "$ref": "#/$defs/run",
    "$defs": {
        "id": {"type": "string", "pattern": r"^(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"},
        "digest": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "date_time": {"type": "string", "format": "date-time"},
        "optional_date_time": {"anyOf": [{"$ref": "#/$defs/date_time"}, {"type": "null"}]},
        "fingerprint": {"type": "object", "additionalProperties": {"$ref": "#/$defs/digest"}},
        "files": {"type": "array", "items": {"type": "string", "minLength": 1}, "uniqueItems": True},
    },
}
_RUN_STATE_PROPERTIES: dict[str, dict[str, Any]] = {
    "run": {
        "schema_version": {"type": "integer", "const": 1},
        "run_id": {"$ref": "#/$defs/id"},
        "pack_id": {"type": "string", "minLength": 1},
        "pack_version": {"type": "string", "minLength": 1},
        "workflow": {"type": "string", "minLength": 1},
        "workflow_hash": {"$ref": "#/$defs/digest"},
        "aek_version": {"type": "string", "minLength": 1},
        "created_at": {"$ref": "#/$defs/date_time"},
        "updated_at": {"$ref": "#/$defs/date_time"},
        "status": {"enum": ["running", *RUN_EXIT_CODES]},
        "stop_step": {"anyOf": [{"$ref": "#/$defs/id"}, {"type": "null"}]},
        "stop_reason": {"type": ["string", "null"]},
        "steps": {"type": "array", "items": {"$ref": "#/$defs/step"}},
    },
    "step": {
        "id": {"$ref": "#/$defs/id"},
        "kind": {"enum": list(_STEP_KINDS)},
        "status": {"enum": ["pending", "running", *RUN_EXIT_CODES]},
        "declared_outputs": {"$ref": "#/$defs/files"},
        "inputs_fingerprint": {"$ref": "#/$defs/fingerprint"},
        "outputs_fingerprint": {"$ref": "#/$defs/fingerprint"},
        "outputs": {"$ref": "#/$defs/files"},
        "evidence_path": {"type": ["string", "null"]},
        "evidence_digest": {"anyOf": [{"$ref": "#/$defs/digest"}, {"type": "null"}]},
        "exit_code": {"type": ["integer", "null"]},
        "decision": {"anyOf": [{"$ref": "#/$defs/decision"}, {"type": "null"}]},
        "started_at": {"$ref": "#/$defs/optional_date_time"},
        "completed_at": {"$ref": "#/$defs/optional_date_time"},
        "invalidation_reason": {"type": ["string", "null"]},
    },
    "decision": {
        "step_id": {"$ref": "#/$defs/id"},
        "decision": {"enum": ["approve", "reject"]},
        "by": {"type": "string", "minLength": 1},
        "note": {"type": ["string", "null"]},
        "decided_at": {"$ref": "#/$defs/date_time"},
        "artifact_digest": {"$ref": "#/$defs/digest"},
        "approval_ref": {"type": "string", "minLength": 1},
        "verification": {"$ref": "#/$defs/verification"},
    },
    "verification": {
        "verified_by": {"type": "string", "minLength": 1},
        "acceptance": {
            "type": "object",
            "required": ["accepted"],
            "properties": {"accepted": {"const": True}},
        },
    },
}
for _name, _properties in _RUN_STATE_PROPERTIES.items():
    _RUN_STATE_SCHEMA["$defs"][_name] = {
        "type": "object",
        "additionalProperties": False,
        "required": [key for key in _properties if key not in {"approval_ref", "verification"}],
        "properties": _properties,
    }


class LocalArtifactInput(TypedDict):
    artifact: str
    select: NotRequired[Sequence[str]]


class RunArtifactInput(TypedDict):
    run: str
    artifact: str
    sha256: str
    approval_ref: str


RunInput = str | LocalArtifactInput | RunArtifactInput


@dataclass(frozen=True)
class RunStepSpec(StepSpec):
    """Optional declarations for a run step. Required evidence names output files."""

    inputs: tuple[RunInput, ...] = ()
    command: str | None = None
    kind: Literal["tool", "agent", "decision"] = "tool"
    output_schemas: dict[str, str] = field(default_factory=dict)
    verifier: str | None = None


@dataclass(frozen=True)
class StepContext:
    project_root: Path
    state: dict[str, Any]
    step: StepSpec


@dataclass(frozen=True)
class StepResult:
    """A pack handler's result. Fingerprint keys and refs are project-relative files."""

    inputs_fingerprint: dict[str, str] = field(default_factory=dict)
    outputs_fingerprint: dict[str, str] = field(default_factory=dict)
    evidence_refs: tuple[str, ...] = ()
    gates: dict[str, str] = field(default_factory=dict)
    exit_code: int | None = 0


def _digest(value: Any) -> str:
    return sha256_text(json.dumps(value, sort_keys=True, separators=(",", ":")))


def _run_file(root: Path, run_id: str, filename: str) -> Path:
    validate_record_id(run_id, label="run id")
    directory = record_dir(root, run_id, base_dir=RUNS_DIR)
    path = directory / filename
    target = ensure_repo_contained_path(root, path)
    if directory != root.resolve() / RUNS_DIR / run_id or target != path:
        raise ValueError(f"Run '{run_id}' state, evidence and lock paths must not be redirected.")
    return target


def _lock_file(handle: BinaryIO) -> None:
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def run_lock(root: Path, run_id: str) -> Iterator[None]:
    """Acquire a non-blocking writer lock. Closing the handle releases it."""
    path = _run_file(root, run_id, ".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        try:
            _lock_file(handle)
        except OSError as exc:
            raise TaskStateError(f"Cannot acquire lock for run '{run_id}': {exc}") from exc
        yield


def _artifact(root: Path, name: str) -> Path:
    if not isinstance(name, str) or not name or PureWindowsPath(name).anchor or name.startswith("run:"):
        raise ValueError(f"Run artifact must be a project-relative file: {name!r}")
    path = ensure_repo_contained_path(root, name)
    if path.is_relative_to(root.resolve() / RUNS_DIR):
        raise ValueError(f"Run artifact cannot refer to engine state: '{name}'")
    return path


def _fingerprint(root: Path, names: Sequence[str]) -> dict[str, str]:
    return {name: sha256_file(_artifact(root, name)) for name in names}


def _inputs(step: StepSpec) -> tuple[RunInput, ...]:
    return step.inputs if isinstance(step, RunStepSpec) else ()


def _projection_digest(root: Path, name: str, selection: Sequence[str]) -> str:
    try:
        data = json.loads(_artifact(root, name).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object with top-level item IDs")
        missing = [key for key in selection if key not in data]
        if missing:
            raise ValueError(f"missing selected item(s): {', '.join(map(repr, missing))}")
        projection = {key: data[key] for key in selection}
        return sha256_text(json.dumps(
            projection, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
        ))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot project JSON input '{name}': {exc}") from exc


def _reference_key(source: RunArtifactInput) -> str:
    return f"run:{source['run']}:{source['artifact']}"


def _reference_digest(
    root: Path, current_run: str, source: RunArtifactInput,
    packs: Mapping[str, ResolvedPack],
) -> str:
    run_id, name = source["run"], source["artifact"]
    label = f"Artifact '{name}' from run '{run_id}'"
    if run_id == current_run:
        raise ValueError(f"{label} must refer to a different run.")
    upstream = load_run_status(root, run_id)
    path = _artifact(root, name)
    if not path.is_file():
        raise ValueError(f"{label} is missing.")
    digest = sha256_file(path)
    if digest != source["sha256"].lower():
        raise ValueError(f"{label} SHA-256 mismatch: expected {source['sha256']}, got {digest}.")
    if not any(
        record["status"] == "completed" and record["outputs_fingerprint"].get(name) == digest
        for record in upstream["steps"]
    ):
        raise ValueError(f"{label} is not a recorded output at that SHA-256.")
    pack = packs.get(upstream["pack_id"])
    if pack is None:
        raise ValueError(f"{label} belongs to an unknown or disabled pack '{upstream['pack_id']}'.")
    workflow = upstream["workflow"]
    spec = lookup_workflow(pack.workflows, workflow)
    _assert_identity(upstream, _identity(pack, workflow, spec), spec)
    for step, record in zip(spec.steps, upstream["steps"], strict=True):
        decision = record["decision"]
        if decision is None:
            continue
        expected_ref = f"{step.id}:{decision['artifact_digest']}"
        if (
            record["kind"] == "decision" and record["status"] in {"blocked_on_decision", "completed"}
            and decision["step_id"] == record["id"]
            and decision["decision"] == "approve"
            and source["approval_ref"] == expected_ref
            and decision.get("approval_ref") == expected_ref
            and record["inputs_fingerprint"].get(name) == digest
            and decision["artifact_digest"] == _digest(record["inputs_fingerprint"])
            and _verifier(step) is not None
            and _decision_is_verified(root, pack, step, decision)
        ):
            return digest
    raise ValueError(f"{label} has no matching approval for approval_ref {source['approval_ref']!r}.")


def _input_fingerprints(
    root: Path, state: dict[str, Any], index: int, step: StepSpec, packs: Mapping[str, ResolvedPack],
) -> dict[str, str]:
    inputs = {}
    if _kind(step) == "decision":
        names = dict.fromkeys(step.required_evidence)
        for record in state["steps"][:index]:
            names.update(dict.fromkeys(record["outputs_fingerprint"]))
        inputs.update(_fingerprint(root, tuple(names)))
    # Explicit declarations take precedence over implicit whole-file decision inputs.
    for source in _inputs(step):
        if isinstance(source, str):
            inputs[source] = sha256_file(_artifact(root, source))
        elif "run" in source:
            reference = cast("RunArtifactInput", source)
            inputs[_reference_key(reference)] = _reference_digest(root, state["run_id"], reference, packs)
        else:
            local = cast("LocalArtifactInput", source)
            name = local["artifact"]
            inputs[name] = (
                _projection_digest(root, name, local["select"]) if "select" in local
                else sha256_file(_artifact(root, name))
            )
    return inputs


def _command(step: StepSpec) -> str | None:
    return step.command if isinstance(step, RunStepSpec) else None


def _kind(step: StepSpec) -> str:
    return step.kind if isinstance(step, RunStepSpec) else "tool"


def _verifier(step: StepSpec) -> str | None:
    return step.verifier if isinstance(step, RunStepSpec) else None


def _verify_decision(
    root: Path, pack: ResolvedPack, step: StepSpec, command: str, decision: dict[str, Any],
) -> dict[str, Any]:
    verifier = f"{pack.manifest.id}:{step.id}"
    request = {
        "step_id": step.id,
        "artifact_set_sha256": decision["artifact_digest"],
        "approver_identity": decision["by"],
        "decision": decision["decision"],
    }
    result = run_deterministic_check(root, {"command": command}, input_text=json.dumps(request) + "\n")
    if result.status != "PASS":
        if result.status == "NOT_RUN" or result.exit_code is None:
            raise TaskStateError(f"Approval verifier '{verifier}' unavailable: {result.reason}.")
        raise TaskStateError(f"Approval verifier '{verifier}' did not run successfully: {result.reason}.")
    try:
        acceptance = json.loads(result.stdout or "")
        safe_acceptance = json.loads(redact_secrets(json.dumps(acceptance, allow_nan=False)))
    except ValueError as exc:
        raise TaskStateError(f"Approval verifier '{verifier}' returned no valid acceptance record.") from exc
    if not isinstance(safe_acceptance, dict) or safe_acceptance.get("accepted") is not True:
        raise TaskStateError(f"Approval verifier '{verifier}' refused the decision.")
    return {"verified_by": verifier, "acceptance": safe_acceptance}


def _decision_is_verified(
    root: Path, pack: ResolvedPack, step: StepSpec, decision: dict[str, Any],
) -> bool:
    command = _verifier(step)
    if command is None:
        return True
    verification = decision.get("verification")
    if verification is None or verification["verified_by"] != f"{pack.manifest.id}:{step.id}":
        return False
    try:
        _verify_decision(root, pack, step, command, decision)
    except TaskStateError:
        return False
    return True


def _preflight(root: Path, pack: ResolvedPack, workflow: str) -> WorkflowSpec:
    spec = lookup_workflow(pack.workflows, workflow)
    seen: set[str] = set()
    requested = {skill for step in spec.steps for skill in step.skills}
    if spec.primary_skill:
        requested.add(spec.primary_skill)
    for skill in sorted(requested):
        validate_record_id(skill, label="skill id")
        declared = pack.manifest.skills.get(skill)
        if declared is not None:
            if ensure_repo_contained_path(pack.manifest.root, declared).is_file():
                continue
            raise ValueError(f"Workflow '{workflow}' references missing skill '{skill}'.")
        rel = f"skills/{skill}/SKILL.md"
        local = ensure_repo_contained_path(pack.manifest.root, rel)
        staged = ensure_repo_contained_path(root, f".aek/{rel}")
        bundled = files("aek.assets").joinpath("skills", skill, "SKILL.md")
        if not (local.is_file() or staged.is_file() or bundled.is_file()):
            raise ValueError(f"Workflow '{workflow}' references missing skill '{skill}'.")

    for step in spec.steps:
        validate_record_id(step.id, label="step id")
        if step.id in seen:
            raise ValueError(f"Duplicate step '{step.id}' in workflow '{workflow}'.")
        seen.add(step.id)
        kind = _kind(step)
        if kind not in _STEP_KINDS:
            raise ValueError(f"Step '{step.id}' has unsupported kind '{kind}'.")
        handler = pack.handlers.get(step.id)
        command = _command(step)
        if handler is not None and not callable(handler):
            raise ValueError(f"Handler for step '{step.id}' is not callable.")
        if command is not None and (kind != "tool" or not command.strip() or handler is not None):
            raise ValueError(f"Step '{step.id}' needs a single nonempty tool command or a handler.")
        if kind == "tool" and command is None and not callable(handler):
            raise ValueError(f"Step '{step.id}' has no handler or declared command.")
        if kind == "agent" and not step.required_evidence:
            raise ValueError(f"Agent step '{step.id}' must declare output files.")
        verifier = _verifier(step)
        if verifier is not None and (kind != "decision" or not verifier.strip()):
            raise ValueError(f"Step '{step.id}' must be a decision step with a nonempty verifier command.")
        if isinstance(step, RunStepSpec) and step.output_schemas and (
            kind == "decision" or step.output_schemas.keys() - set(step.required_evidence)
        ):
            raise ValueError(f"Step '{step.id}' may specify schemas only for declared output files.")
        built_in_gate = {"tool": "deterministic", "decision": "human"}.get(kind)
        if handler is None and set(step.quality_gates) - {built_in_gate}:
            raise ValueError(f"Step '{step.id}' declares a quality gate without a handler.")
        declared_inputs: dict[str, RunInput] = {}
        for source in _inputs(step):
            if isinstance(source, str):
                name = source
                _artifact(root, name)
            elif isinstance(source, dict) and set(source) == {"run", "artifact", "sha256", "approval_ref"}:
                reference = cast("RunArtifactInput", source)
                validate_record_id(reference["run"], label="referenced run id")
                _artifact(root, reference["artifact"])
                digest = reference["sha256"]
                if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                    raise ValueError(f"Step '{step.id}' cross-run input requires a hex SHA-256.")
                approval_ref = reference["approval_ref"]
                if not isinstance(approval_ref, str) or not approval_ref.strip():
                    raise ValueError(f"Step '{step.id}' cross-run input requires an approval_ref.")
                name = _reference_key(reference)
            elif isinstance(source, dict) and set(source) in ({"artifact"}, {"artifact", "select"}):
                local_input = cast("LocalArtifactInput", source)
                name = local_input["artifact"]
                _artifact(root, name)
                if "select" in local_input:
                    selection = local_input["select"]
                    if (not isinstance(selection, Sequence) or isinstance(selection, (str, bytes))
                        or any(not isinstance(key, str) for key in selection)):
                        raise ValueError(f"Step '{step.id}' select must be a sequence of JSON item IDs.")
            else:
                raise ValueError(
                    f"Step '{step.id}' inputs require a file, an artifact with optional select, "
                    "or a cross-run reference with run, artifact, sha256, and approval_ref."
                )
            if name in declared_inputs and declared_inputs[name] != source:
                raise ValueError(f"Step '{step.id}' has conflicting declarations for input '{name}'.")
            declared_inputs[name] = source
        for name in step.required_evidence:
            _artifact(root, name)
    return spec


def _new_step(step: StepSpec) -> dict[str, Any]:
    return {
        "id": step.id,
        "kind": _kind(step),
        "status": "pending",
        "declared_outputs": list(dict.fromkeys(step.required_evidence)) if _kind(step) != "decision" else [],
        "inputs_fingerprint": {},
        "outputs_fingerprint": {},
        "outputs": [],
        "evidence_path": None,
        "evidence_digest": None,
        "exit_code": None,
        "decision": None,
        "started_at": None,
        "completed_at": None,
        "invalidation_reason": None,
    }


def _validate_run_state(state: dict[str, Any]) -> None:
    validate_against_schema_dict(state, _RUN_STATE_SCHEMA, schema_name="run-state")


def load_run_status(root: Path, run_id: str) -> dict[str, Any]:
    """Read the last persisted snapshot without resolving or executing a pack."""
    path = _run_file(root, run_id, "state.json")
    state = load_json_state(
        root, path, validator=_validate_run_state, not_found_message=f"Run '{run_id}' does not exist.",
    )
    if state["run_id"] != run_id:
        raise TaskStateError(f"State does not match run '{run_id}'.")
    return state


def _identity(pack: ResolvedPack, workflow: str, spec: WorkflowSpec) -> dict[str, str]:
    declaration = asdict(spec)
    for step in declaration["steps"]:
        # Keep the M2 workflow hash when no new declarations are in use.
        for field_name in ("output_schemas", "verifier"):
            if not step.get(field_name):
                step.pop(field_name, None)
    return {
        "pack_id": pack.manifest.id,
        "pack_version": pack.manifest.version,
        "workflow": workflow,
        "workflow_hash": _digest(declaration),
        "aek_version": __version__,
    }


def _assert_identity(state: dict[str, Any], identity: dict[str, str], spec: WorkflowSpec) -> None:
    if any(state.get(key) != value for key, value in identity.items()):
        raise TaskStateError(f"Run '{state['run_id']}' has a different pack, workflow or version. Use a new run id.")
    if [(record["id"], record["kind"]) for record in state["steps"]] != [
        (step.id, _kind(step)) for step in spec.steps
    ]:
        raise TaskStateError(f"Step records do not match workflow for run '{state['run_id']}'.")


def _save(root: Path, state: dict[str, Any], pack: ResolvedPack) -> None:
    path = _run_file(root, state["run_id"], "state.json")

    def validate(snapshot: dict[str, Any]) -> None:
        _validate_run_state(snapshot)
        if pack.state_validator is not None:
            pack.state_validator(snapshot)

    save_json_state(root, path, state, validator=validate)


def _stop(
    root: Path,
    state: dict[str, Any],
    pack: ResolvedPack,
    status: str,
    step_id: str | None,
    reason: str | None,
) -> dict[str, Any]:
    state.update(status=status, stop_step=step_id, stop_reason=reason)
    _save(root, state, pack)
    return state


def _stale_reason(
    root: Path, state: dict[str, Any], record: dict[str, Any], inputs: dict[str, str],
) -> str | None:
    recorded_inputs = record["inputs_fingerprint"]
    if any(recorded_inputs.get(name) != digest for name, digest in inputs.items()):
        return "Step inputs changed."
    extra = {name: digest for name, digest in recorded_inputs.items() if name not in inputs}
    if _fingerprint(root, tuple(extra)) != extra:
        return "Step inputs changed."
    if record["status"] != "completed":
        return None
    outputs = record["outputs_fingerprint"]
    if _fingerprint(root, tuple(outputs)) != outputs:
        return "Step outputs changed or are missing."
    path = _run_file(root, state["run_id"], f"{record['id']}.evidence.json")
    if not path.is_file() or sha256_file(path) != record.get("evidence_digest"):
        return "Step evidence changed or is missing."
    return None


def _finish_step(
    root: Path,
    pack: ResolvedPack,
    state: dict[str, Any],
    step: StepSpec,
    record: dict[str, Any],
    inputs: dict[str, str],
    decision: dict[str, Any] | None,
    manifests: Mapping[str, PackManifest],
    packs: Mapping[str, ResolvedPack],
    index: int,
) -> str | None:
    """Persist evidence for a dispatched step and return a failure reason, if any."""
    kind = _kind(step)
    handler = pack.handlers.get(step.id)
    check = None
    if command := _command(step):
        check = execute_deterministic_check_entry(
            root, {"id": step.id, "kind": "deterministic", "command": command},
            required=True, inputs_fingerprint=inputs,
        )
        result = StepResult(gates={"deterministic": check["status"]}, exit_code=check["exit_code"])
    elif handler is not None:
        result = handler(StepContext(root, deepcopy(state), step))
        if not isinstance(result, StepResult):
            raise ValueError(f"Handler for step '{step.id}' must return StepResult.")
    else:
        result = StepResult()

    gates = dict(result.gates)
    if decision is not None:
        gates["human"] = "PASS"
    failed_gates = [gate for gate in step.quality_gates if gates.get(gate) != "PASS"]
    reason = None
    if result.exit_code != 0:
        reason = (check and check["reason"]) or f"Step exited with code {result.exit_code}."
    elif failed_gates:
        reason = f"Required gates did not pass: {', '.join(failed_gates)}."
    elif _input_fingerprints(root, state, index, step, packs) != inputs:
        reason = "Step inputs changed during execution."
    elif _fingerprint(root, tuple(result.inputs_fingerprint)) != result.inputs_fingerprint:
        reason = "Handler input fingerprints do not match current files."
    elif any(inputs[name] != result.inputs_fingerprint[name] for name in inputs.keys() & result.inputs_fingerprint):
        reason = "Handler input fingerprints conflict with step declarations."

    declared = step.required_evidence if kind != "decision" else ()
    refs = tuple(dict.fromkeys((*declared, *result.evidence_refs, *result.outputs_fingerprint)))
    outputs = _fingerprint(root, refs)
    missing = [name for name in refs if not _artifact(root, name).is_file()]
    if reason is None and missing:
        reason = f"Missing output files: {', '.join(missing)}."
    if reason is None and any(outputs[name] != digest for name, digest in result.outputs_fingerprint.items()):
        reason = "Handler output fingerprints do not match current files."
    if reason is None and isinstance(step, RunStepSpec):
        for name, schema in step.output_schemas.items():
            try:
                payload = json.loads(_artifact(root, name).read_text(encoding="utf-8"))
                validate_against_schema(payload, schema, manifests=manifests)
            except (OSError, ValueError) as exc:
                reason = redact_secrets(f"Output '{name}' did not validate against schema '{schema}': {exc}")
                break

    inputs = {**result.inputs_fingerprint, **inputs}
    evidence = {
        "run_id": state["run_id"],
        "step_id": step.id,
        "status": "FAIL" if reason else "PASS",
        "inputs_fingerprint": inputs,
        "outputs_fingerprint": outputs,
        "evidence_refs": list(refs),
        "gates": gates,
        "exit_code": result.exit_code,
        "check": check,
        "decision": decision,
        "reason": reason,
        "recorded_at": utc_now_iso(),
    }
    path = _run_file(root, state["run_id"], f"{step.id}.evidence.json")
    record["exit_code"] = result.exit_code
    save_evidence_file(root, path, evidence, validator=pack.evidence_validator)
    record.update(
        status="failed" if reason else "completed",
        inputs_fingerprint=inputs,
        outputs_fingerprint=outputs,
        outputs=list(refs),
        evidence_path=path.relative_to(root).as_posix(),
        evidence_digest=sha256_file(path),
        completed_at=None if reason else utc_now_iso(),
    )
    if reason is None:
        record["invalidation_reason"] = None
    return reason


def execute_run(
    root: Path, pack: ResolvedPack, workflow: str, run_id: str, *, agent_done: str | None = None,
    manifests: Mapping[str, PackManifest] | None = None,
    packs: Mapping[str, ResolvedPack] | None = None,
) -> dict[str, Any]:
    """Run the resolved workflow until it finishes, needs human input, or fails."""
    root = root.resolve()
    if packs is None:
        packs = {pack.manifest.id: pack}
    if manifests is None:
        manifests = {name: enabled.manifest for name, enabled in packs.items()}
    spec = _preflight(root, pack, workflow)
    identity = _identity(pack, workflow, spec)
    with run_lock(root, run_id):
        path = _run_file(root, run_id, "state.json")
        for step in spec.steps:
            _run_file(root, run_id, f"{step.id}.evidence.json")
        if path.exists():
            state = load_run_status(root, run_id)
            _assert_identity(state, identity, spec)
            if pack.state_validator is not None:
                pack.state_validator(state)
        else:
            state = {
                **identity, "schema_version": 1, "run_id": run_id, "created_at": utc_now_iso(),
                "status": "running", "stop_step": None,
                "steps": [_new_step(step) for step in spec.steps],
            }

        if agent_done is not None and (
            state["status"] != "awaiting_agent" or state["stop_step"] != agent_done
        ):
            raise TaskStateError(f"Run '{run_id}' is not awaiting agent step '{agent_done}'.")
        if state["status"] == "rejected":
            for step, record in zip(spec.steps, state["steps"], strict=True):
                if record["id"] == state["stop_step"] and record["kind"] == "decision":
                    decision = record["decision"]
                    if _verifier(step) is None or (
                        decision is not None and decision["decision"] == "reject"
                        and decision["step_id"] == step.id
                        and _decision_is_verified(root, pack, step, decision)
                    ):
                        return state
                    break

        for index, step in enumerate(spec.steps):
            record = state["steps"][index]
            kind = _kind(step)
            try:
                inputs = _input_fingerprints(root, state, index, step, packs)
            except (OSError, ValueError, TaskStateError) as exc:
                record.update(status="failed", completed_at=None)
                return _stop(
                    root, state, pack, "failed", step.id,
                    redact_secrets(f"Step '{step.id}' could not verify inputs: {exc}"),
                )
            decision = record["decision"] if kind == "decision" else None
            approved = (
                decision is not None
                and decision["step_id"] == step.id
                and decision["decision"] == "approve"
                and decision["artifact_digest"] == _digest(inputs)
                and _decision_is_verified(root, pack, step, decision)
            )
            # Recheck each step after earlier steps have restored their outputs.
            if record["status"] != "pending":
                reason = _stale_reason(root, state, record, inputs)
                if kind == "decision" and not approved and (
                    decision is not None or record["status"] == "completed"
                ):
                    if decision is not None and decision["artifact_digest"] != _digest(inputs):
                        reason = "Decision artifacts changed."
                    else:
                        reason = "Decision is missing valid approval."
                if reason is None and record["status"] == "completed":
                    continue
                if reason is not None:
                    record = _new_step(step)
                    record.update(invalidation_reason=reason, decision=decision if approved else None)
                    state["steps"][index] = record

            if kind == "decision" and not approved:
                record.update(status="blocked_on_decision", inputs_fingerprint=inputs, decision=None)
                record["started_at"] = record["started_at"] or utc_now_iso()
                reason = "Record a decision to continue."
                if decision is not None or record["invalidation_reason"]:
                    reason = "Decision artifacts or prerequisites changed. Record a fresh decision."
                if _verifier(step) is not None:
                    reason = "Record a verifier-accepted decision with 'aek decide' to continue."
                return _stop(root, state, pack, "blocked_on_decision", step.id, reason)

            if kind == "agent":
                ready = all(
                    _artifact(root, name).is_file() for name in step.required_evidence
                )
                needs_confirmation = record["invalidation_reason"] is not None
                if (
                    record["status"] != "awaiting_agent" or not ready
                    or (needs_confirmation and agent_done != step.id)
                ):
                    record.update(status="awaiting_agent", inputs_fingerprint=inputs)
                    record["started_at"] = record["started_at"] or utc_now_iso()
                    reason = "Provide the declared output files and run again."
                    if needs_confirmation:
                        reason = f"Provide or confirm the output files, then run with --agent-done {step.id}."
                    return _stop(root, state, pack, "awaiting_agent", step.id, reason)

            record.update(status="running", started_at=utc_now_iso(), inputs_fingerprint=inputs)
            _stop(root, state, pack, "running", step.id, None)
            try:
                reason = _finish_step(root, pack, state, step, record, inputs, decision, manifests, packs, index)
            except Exception as exc:  # noqa: BLE001 - pack callbacks may raise arbitrary errors.
                reason = redact_secrets(f"Step '{step.id}' failed: {exc}")
                record["status"] = "failed"
            if reason is not None:
                return _stop(root, state, pack, "failed", step.id, reason)
            _save(root, state, pack)

        return _stop(root, state, pack, "completed", None, None)


def record_decision(
    root: Path, pack: ResolvedPack, workflow: str, run_id: str, step_id: str,
    decision: str, identity: str, note: str | None = None,
    *, packs: Mapping[str, ResolvedPack] | None = None,
) -> dict[str, Any]:
    """Record a decision against the saved blocking artifact snapshot."""
    root = root.resolve()
    if packs is None:
        packs = {pack.manifest.id: pack}
    if decision not in {"approve", "reject"} or not identity.strip():
        raise ValueError("A decision requires approve or reject and a nonempty identity.")
    spec = lookup_workflow(pack.workflows, workflow)
    with run_lock(root, run_id):
        state = load_run_status(root, run_id)
        _assert_identity(state, _identity(pack, workflow, spec), spec)
        if pack.state_validator is not None:
            pack.state_validator(state)
        index = next((i for i, step in enumerate(spec.steps) if step.id == step_id), None)
        if state["status"] != "blocked_on_decision" or state["stop_step"] != step_id or index is None:
            raise TaskStateError(f"Run '{run_id}' is not blocked on decision step '{step_id}'.")
        record = state["steps"][index]
        if record["kind"] != "decision" or record["status"] != "blocked_on_decision":
            raise TaskStateError(f"Run '{run_id}' has no waiting decision record for step '{step_id}'.")
        step = spec.steps[index]
        artifacts = _input_fingerprints(root, state, index, step, packs)
        if artifacts != record["inputs_fingerprint"]:
            raise TaskStateError("Decision artifacts changed since the run stopped. Run 'aek run' again, then decide.")
        if decision == "approve" and any(
            not _artifact(root, name).is_file() for name in artifacts if not name.startswith("run:")
        ):
            raise TaskStateError("Cannot approve while decision artifacts are missing.")
        artifact_digest = _digest(artifacts)
        entry: dict[str, Any] = {
            "step_id": step_id, "decision": decision, "by": identity, "note": note,
            "decided_at": utc_now_iso(), "artifact_digest": artifact_digest,
            "approval_ref": f"{step_id}:{artifact_digest}",
        }
        if command := _verifier(step):
            entry["verification"] = _verify_decision(root, pack, step, command, entry)
            if artifacts != _input_fingerprints(root, state, index, step, packs):
                raise TaskStateError("Decision artifacts changed during verification. Run 'aek run' again, then decide.")
        record["decision"] = entry
        if decision == "reject":
            record.update(status="rejected", completed_at=utc_now_iso(), invalidation_reason=None)
            return _stop(root, state, pack, "rejected", step_id, "Decision rejected.")
        return _stop(root, state, pack, "blocked_on_decision", step_id, "Approval recorded. Run again to continue.")

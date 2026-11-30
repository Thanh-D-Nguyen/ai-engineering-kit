"""Manifest validation, local Python resolution, and registry invariants."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from aek.core.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.core.packs import (
    ENGINEERING_PACK_DIR,
    load_pack_manifest,
    resolve_enabled_packs,
    resolve_pack,
)
from aek.core.schemas import SchemaValidationError

FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "fixture-design"
TOOL_STEPS = ["survey_inputs", "draft_design", "review_gate", "render_deliverable"]
STEPS = TOOL_STEPS + ["agent-review", "decision-approve"]


def _pack(
    root: Path,
    pack_id: str = "test-pack",
    workflow: str = "example",
    rule_text: str = "example rules",
    **updates: object,
) -> Path:
    directory = root / pack_id
    directory.mkdir()
    (directory / "pack.yaml").write_text(
        yaml.safe_dump({
            "schema_version": 1,
            "id": pack_id,
            "version": "0.1.0",
            "aek": ">=0.1,<1.0",
            "module": "pack_module",
            "workflows": {workflow: "WORKFLOW"},
            "rules": "RULES",
            **updates,
        }),
        encoding="utf-8",
    )
    (directory / "pack_module.py").write_text(
        "from aek.core.workflows import StepSpec, WorkflowSpec\n"
        "STEP = StepSpec('step', 'Example')\n"
        f"WORKFLOW = WorkflowSpec({workflow!r}, (STEP,))\n"
        f"DUPLICATE = WorkflowSpec({workflow!r}, (STEP, STEP))\n"
        f"RULES = ({rule_text!r},)\n"
        "BAD_HANDLERS = {'step': 42}\n",
        encoding="utf-8",
    )
    return directory


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"schema_version": 2}, r"Unknown schema_version 2"),
        ({"schema_version": True}, r"Unknown schema_version True"),
        ({"id": None}, r"Missing or invalid pack id"),
        ({"aek": ">=0.1.1,<1.0"}, r"does not satisfy aek range"),
        ({"aek": ">=0.1,invalid"}, r"Invalid aek version range"),
        ({"module": "../elsewhere"}, r"module must be a dotted Python module name"),
        ({"workflows": {"example": "RULES"}}, r"Workflow 'example'.*WorkflowSpec"),
        ({"workflows": {"example": "ABSENT"}}, r"Missing pack attribute.*ABSENT"),
        ({"workflows": {"example": "DUPLICATE"}}, r"Duplicate step id 'step'"),
        ({"skills": {"review": "../outside/SKILL.md"}}, r"Path escapes.*Skill 'review'"),
        ({"skills": {"../review": "skills/SKILL.md"}}, r"Invalid skill name"),
        ({"skills": {"review": "missing/SKILL.md"}}, r"existing SKILL.md"),
        ({"skills": {"review": r"C:\outside\SKILL.md"}}, r"must be a relative path"),
        ({"rules": "WORKFLOW"}, r"rules must resolve to a sequence of strings"),
        ({"state_validator": "RULES"}, r"state_validator.*must resolve to a callable"),
        ({"evidence_validator": "RULES"}, r"evidence_validator.*must resolve to a callable"),
        ({"handlers": "RULES"}, r"handlers must resolve to a mapping"),
        ({"handlers": "BAD_HANDLERS"}, r"Handler for step 'step'.*callable"),
    ],
)
def test_invalid_manifest_or_exports(tmp_path: Path, updates: dict, message: str) -> None:
    with pytest.raises(SchemaValidationError, match=message):
        resolve_pack(_pack(tmp_path, **updates))


@pytest.mark.parametrize("target", ["pack.yaml", "pack_module.py", "skills"])
def test_manifest_paths_cannot_escape_through_symlinks(tmp_path: Path, target: str) -> None:
    skills = {"review": "skills/SKILL.md"} if target == "skills" else {}
    pack_dir = _pack(tmp_path, skills=skills)
    source = pack_dir / target
    if target == "skills":
        source.mkdir()
        (source / "SKILL.md").write_text("# Review\n", encoding="utf-8")
    outside = source.rename(tmp_path / target)
    try:
        source.symlink_to(outside, target_is_directory=outside.is_dir())
    except OSError:
        pytest.skip("Symlinks unavailable")
    with pytest.raises(SchemaValidationError, match=r"escapes repository root"):
        resolve_pack(pack_dir)


def test_manifest_and_bundled_registry_resolution(tmp_path: Path) -> None:
    fixture = tmp_path / FIXTURE.name
    shutil.copytree(FIXTURE, fixture)
    raw = build_default_project_config(tmp_path, workflows=["basic-design", "feature"])
    raw["packs"] = [{"id": "aek-engineering"}, {"id": fixture.name, "path": fixture.name}]
    write_project_config(tmp_path, raw)
    config = load_project_config(tmp_path, resolve_packs=False)
    engineering, design = resolve_enabled_packs(tmp_path, config)
    assert engineering.manifest.root == ENGINEERING_PACK_DIR
    assert list(engineering.workflows) == ["feature", "bugfix", "reverse-engineering"]
    assert "Selected skills: none" not in "\n".join(engineering.rules_lines)
    manifest = load_pack_manifest(fixture)
    assert manifest == design.manifest
    assert manifest.workflows == {"basic-design": "fixture_design:WORKFLOW"}
    assert manifest.rules_ref == "fixture_design:RULES_LINES"
    assert manifest.state_validator_ref == "fixture_design:validate_state"
    assert manifest.evidence_validator_ref == "fixture_design:validate_evidence"
    assert manifest.handlers_ref == "fixture_design:HANDLERS"
    assert manifest.skills == {"design-review": fixture / "skills" / "design-review" / "SKILL.md"}
    assert [step.id for step in design.workflows["basic-design"].steps] == STEPS
    assert list(design.handlers) == TOOL_STEPS
    assert callable(design.state_validator)
    assert callable(design.evidence_validator)


def test_distinct_local_packs_can_use_the_same_module_name(tmp_path: Path) -> None:
    first = _pack(tmp_path, "first", "one", "Rules from first")
    second = _pack(tmp_path, "second", "two", "Rules from second")
    path_before = sys.path[:]
    assert resolve_pack(first).rules_lines == ("Rules from first",)
    assert resolve_pack(second).rules_lines == ("Rules from second",)
    assert sys.path == path_before


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        ("pack", r"Duplicate pack id 'first'"),
        ("workflow", r"Duplicate workflow name 'example'"),
        ("unknown", r"Configured workflow 'missing' is not provided by any selected pack"),
        ("mismatch", r"Configured pack id 'other'.*manifest id 'second'"),
        ("escape", r"Path escapes.*Pack 'second'"),
    ],
)
def test_invalid_registry_selection(tmp_path: Path, mutate: str, message: str) -> None:
    _pack(tmp_path, "first")
    _pack(tmp_path, "second", "example" if mutate == "workflow" else "second")
    raw = build_default_project_config(tmp_path, workflows=["missing"] if mutate == "unknown" else [])
    second = {"id": "second", "path": "second"}
    if mutate == "pack":
        second = {"id": "first", "path": "second"}
    elif mutate == "mismatch":
        second["id"] = "other"
    elif mutate == "escape":
        second["path"] = "../second"
    raw["packs"] = [{"id": "first", "path": "first"}, second]
    write_project_config(tmp_path, raw)
    with pytest.raises(SchemaValidationError, match=message):
        load_project_config(tmp_path)


def test_external_pack_resolves_without_engineering(tmp_path: Path) -> None:
    shutil.copytree(FIXTURE, tmp_path / FIXTURE.name)
    script = """
import sys
from importlib.abc import MetaPathFinder
from pathlib import Path

class BlockEngineering(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "aek.packs" or fullname.startswith("aek.packs."):
            raise ModuleNotFoundError(fullname)

sys.meta_path.insert(0, BlockEngineering())
from importlib import import_module
try:
    import_module("aek.packs")
except ModuleNotFoundError:
    pass
else:
    raise AssertionError("import guard inactive")

from aek.core.config import build_default_project_config, load_project_config, write_project_config
from aek.core.packs import resolve_enabled_packs

root = Path(sys.argv[1])
raw = build_default_project_config(root, workflows=["basic-design"])
raw["packs"] = [{"id": "fixture-design", "path": "fixture-design"}]
write_project_config(root, raw)
config = load_project_config(root)
pack, = resolve_enabled_packs(root, config)
assert config.rules_lines == pack.rules_lines
assert list(pack.handlers) == ["survey_inputs", "draft_design", "review_gate", "render_deliverable"]
assert all(callable(handler) for handler in pack.handlers.values())
assert not any(name == "aek.packs" or name.startswith("aek.packs.") for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr

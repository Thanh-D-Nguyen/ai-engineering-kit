"""Persisted selections and pack rule rehydration on Base config loads."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from aek.adapters.base import render_agents_block
from aek.adapters.generic import GenericAdapter
from aek.core.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.core.packs import resolve_enabled_packs
from aek.core.schemas import SchemaValidationError

FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "fixture-design"


def test_external_pack_selection_roundtrip_and_rehydration(tmp_path: Path) -> None:
    shutil.copytree(FIXTURE, tmp_path / FIXTURE.name)
    raw = build_default_project_config(
        tmp_path, profile="studio", workflows=["basic-design"], adapters=["generic"]
    )
    raw["packs"] = [{"id": "fixture-design", "path": "fixture-design"}]
    path = write_project_config(tmp_path, raw)
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["packs"] == raw["packs"]

    config = load_project_config(tmp_path)
    assert config.raw == raw
    assert config.skills == ["design-review"]
    assert config.pack_skills == {
        "design-review": tmp_path.resolve() / FIXTURE.name / "skills" / "design-review" / "SKILL.md"
    }
    assert config.rules_lines is not None
    assert config.rules_lines[0] == "## Fixture design pack"
    assert config.rules_lines == load_project_config(tmp_path).rules_lines
    assert "## Fixture design pack" in render_agents_block(config)
    adapter = GenericAdapter()
    adapter.apply_sync(config, tmp_path)
    assert "## Fixture design pack" in (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    diagnostics = adapter.doctor_check(load_project_config(tmp_path), tmp_path)
    assert {item.component: item.level for item in diagnostics}["generic:AGENTS.md"] == "ok"
    assert not any(item.level == "error" for item in diagnostics)
    assert load_project_config(tmp_path, resolve_packs=False).rules_lines is None

    manifest_path = tmp_path / FIXTURE.name / "pack.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest["rules"] = None
    manifest_path.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    assert load_project_config(tmp_path).rules_lines == ()


def test_pack_rules_follow_selection_order(tmp_path: Path) -> None:
    shutil.copytree(FIXTURE, tmp_path / FIXTURE.name)
    raw = build_default_project_config(tmp_path)
    raw["packs"] = [{"id": FIXTURE.name, "path": FIXTURE.name}, {"id": "aek-engineering"}]
    write_project_config(tmp_path, raw)
    config = load_project_config(tmp_path)
    design, engineering = resolve_enabled_packs(tmp_path, config)
    assert design.rules_lines and engineering.rules_lines
    assert config.rules_lines == design.rules_lines + engineering.rules_lines


def test_absent_selection_keeps_base_load_plain_and_empty_selection_is_explicit(tmp_path: Path) -> None:
    raw = build_default_project_config(tmp_path)
    path = write_project_config(tmp_path, raw)
    config = load_project_config(tmp_path)
    assert "packs" not in config.raw
    assert "packs" not in yaml.safe_load(path.read_text(encoding="utf-8"))
    engineering, = resolve_enabled_packs(tmp_path, config)
    assert engineering.manifest.id == "aek-engineering"
    assert config.rules_lines is None

    raw["packs"] = []
    write_project_config(tmp_path, raw)
    config = load_project_config(tmp_path)
    assert config.rules_lines == ()
    assert resolve_enabled_packs(tmp_path, config) == []


@pytest.mark.parametrize("entry", [{"id": "fixture-design"}, {"id": "aek-engineering", "path": "."}])
def test_project_selector_rejects_wrong_path_shape(tmp_path: Path, entry: dict) -> None:
    raw = build_default_project_config(tmp_path)
    raw["packs"] = [entry]
    with pytest.raises(SchemaValidationError, match=r"packs\.0"):
        write_project_config(tmp_path, raw)


def test_plain_base_config_loads_and_renders_without_engineering(tmp_path: Path) -> None:
    raw = build_default_project_config(
        tmp_path, name="Studio", profile="studio", workflows=["basic-design"], skills=["design-review"]
    )
    write_project_config(tmp_path, raw)
    script = """
import sys
from importlib.abc import MetaPathFinder
from pathlib import Path

class BlockEngineering(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "aek.packs" or fullname.startswith("aek.packs."):
            raise ModuleNotFoundError(fullname)

sys.meta_path.insert(0, BlockEngineering())
from aek.adapters.base import render_agents_block
from aek.core.config import load_project_config

config = load_project_config(Path(sys.argv[1]))
assert config.rules_lines is None
assert config.workflows == ["basic-design"]
assert config.skills == ["design-review"]
assert not any(name == "aek.packs" or name.startswith("aek.packs.") for name in sys.modules)
sys.stdout.write(render_agents_block(config))
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "<!-- aek:begin -->\n"
        "## AEK Harness (profile: `studio` | project: `Studio`)\n\n"
        "- **Configured workflows:** basic-design.\n"
        "- **Selected skills:** design-review.\n"
        "- **Verification rule (non-negotiable):** run configured verification gates before "
        "completion; `NOT_RUN`, `PARTIAL`, or `FAIL` on any required gate never counts as `PASS`.\n"
        "<!-- aek:end -->"
    )

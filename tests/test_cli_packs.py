"""Pack config exercised through the v1 CLI and adapter projections."""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from aek.cli import main
from aek.core.config import build_default_project_config, write_project_config

FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "fixture-design"


def test_sync_and_status_with_engineering_and_external_packs(tmp_path, capsys):
    shutil.copytree(FIXTURE, tmp_path / FIXTURE.name)
    root = str(tmp_path)
    assert main(["init", "-C", root, "--adapter", "generic", "--no-sync"]) == 0
    project = tmp_path / ".aek" / "project.yaml"
    with project.open("a", encoding="utf-8") as stream:
        stream.write("packs: [{id: aek-engineering}, {id: fixture-design, path: fixture-design}]\n")

    assert main(["sync", "-C", root]) == 0
    agents = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "## Fixture design pack" in agents
    assert "aek plan --intent" in agents
    assert "## AEK Harness (profile: `standard`" in agents
    selected = next(line for line in agents.splitlines() if "**Selected skills:**" in line)
    assert "design-review" in selected
    assert main(["doctor", "-C", root]) == 0
    assert main(["plan", "-C", root, "--task", "pack-task"]) == 0
    capsys.readouterr()
    assert main(["status", "-C", root, "--task", "pack-task", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["task_id"] == "pack-task"


def test_external_only_pack_stages_skills_and_rejects_engineering_commands(tmp_path, capsys):
    shutil.copytree(FIXTURE, tmp_path / FIXTURE.name)
    root = str(tmp_path)
    raw = build_default_project_config(
        tmp_path, profile="studio", workflows=["basic-design"], adapters=["antigravity", "codex"]
    )
    raw["packs"] = [{"id": "fixture-design", "path": "fixture-design"}]
    write_project_config(tmp_path, raw)
    project = tmp_path / ".aek/project.yaml"
    original = project.read_bytes()
    assert main(["init", "-C", root, "--no-sync"]) == 0
    assert project.read_bytes() == original
    assert main(["approve", "-C", root, "--task", "example", "--gate", "human"]) == 1
    assert "engineering pack not enabled" in capsys.readouterr().err
    skill_dirs = [tmp_path / ".aek" / "skills", tmp_path / ".agents" / "skills"]
    targets = [directory / "design-review" / "SKILL.md" for directory in skill_dirs]

    assert main(["sync", "-C", root, "--dry-run"]) == 0
    assert "design-review/SKILL.md (pack skill projection)" in capsys.readouterr().out
    assert not any(target.exists() for target in targets)
    assert main(["sync", "-C", root]) == 0
    source = FIXTURE / "skills" / "design-review" / "SKILL.md"
    for target in targets:
        assert target.read_text(encoding="utf-8").startswith(source.read_text(encoding="utf-8"))
    entries = json.loads((tmp_path / ".agents" / "skills.json").read_text(encoding="utf-8"))["entries"]
    assert entries == [{"path": ".aek/skills", "include_only": ["design-review"]}]
    assert main(["doctor", "-C", root]) == 0
    assert main(["sync", "-C", root]) == 0
    assert "changed=[]" in capsys.readouterr().out

    targets[-1].unlink()
    assert main(["doctor", "-C", root]) == 1
    assert "[ERROR] codex:skill:design-review" in capsys.readouterr().out

    for command in ("plan", "verify", "status"):
        assert main([command, "-C", root]) == 1
        assert "engineering pack not enabled" in capsys.readouterr().err

    targets[-1].write_text("User-owned skill\n", encoding="utf-8")
    assert main(["sync", "-C", root]) == 1
    assert "Refusing to overwrite user-owned skill" in capsys.readouterr().err
    assert targets[-1].read_text(encoding="utf-8") == "User-owned skill\n"


@pytest.mark.parametrize("explicit_packs", [False, True])
def test_engineering_run_points_to_plan_and_verify(tmp_path, capsys, explicit_packs):
    root = str(tmp_path)
    assert main(["init", "-C", root, "--no-sync"]) == 0
    if explicit_packs:
        project = tmp_path / ".aek" / "project.yaml"
        raw = yaml.safe_load(project.read_text(encoding="utf-8"))
        raw["packs"] = [{"id": "aek-engineering"}]
        write_project_config(tmp_path, raw)
    assert main(["run", "-C", root, "--run", "example", "--workflow", "aek-engineering:feature"]) == 1
    assert "run via 'aek plan' and 'aek verify'" in capsys.readouterr().err
    assert not (tmp_path / ".aek" / "runs").exists()

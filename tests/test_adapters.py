"""Tests for conflict-safe Antigravity & Generic adapters and init idempotency."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aek.adapters import SUPPORTED_ADAPTERS, get_adapter
from aek.adapters.antigravity import AntigravityAdapter
from aek.adapters.base import (
    BEGIN_MARKER,
    END_MARKER,
    MANAGED_SKILL_MARKER,
    MAX_AGENTS_BLOCK_BYTES,
    ConflictError,
)
from aek.cli import main
from aek.packs.engineering.config import load_project_config


def test_agents_block_budget_preserves_user_content_and_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(fake_home))

    repo = tmp_path / "repo"
    repo.mkdir()
    user_agents = "# My Project Rules\n\nNever drop production tables.\n"
    (repo / "AGENTS.md").write_text(user_agents, encoding="utf-8")

    (repo / ".agents").mkdir()
    user_skills_cfg = {
        "inherits": [{"path": "/shared/team/skills.json"}],
        "entries": [{"path": "tools/custom-skills"}],
    }
    (repo / ".agents" / "skills.json").write_text(json.dumps(user_skills_cfg), encoding="utf-8")

    assert main(["init", "-C", str(repo), "--profile", "standard"]) == 0

    agents_text = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert user_agents in agents_text
    assert BEGIN_MARKER in agents_text and END_MARKER in agents_text
    block = agents_text[agents_text.index(BEGIN_MARKER) : agents_text.index(END_MARKER) + len(END_MARKER)]
    assert len(block.encode("utf-8")) <= MAX_AGENTS_BLOCK_BYTES

    skills_data = json.loads((repo / ".agents" / "skills.json").read_text(encoding="utf-8"))
    assert skills_data["inherits"] == [{"path": "/shared/team/skills.json"}]
    assert {"path": "tools/custom-skills"} in skills_data["entries"]
    assert {
        "path": ".aek/skills",
        "include_only": [
            "aek-feature",
            "aek-bugfix",
            "aek-reverse-engineering",
            "aek-systematic-debugging",
            "aek-verification-before-completion",
        ],
    } in skills_data["entries"]

    # Skills staged to gitignored .aek/skills, NOT .agents/skills/
    assert not (repo / ".agents" / "skills").exists()
    assert "skills/" in (repo / ".aek" / ".gitignore").read_text(encoding="utf-8")
    for s in ("aek-feature", "aek-bugfix", "aek-reverse-engineering"):
        assert (repo / ".aek" / "skills" / s / "SKILL.md").is_file()

    # Second init is idempotent (changes nothing)
    before_proj = (repo / ".aek" / "project.yaml").read_bytes()
    before_agents = (repo / "AGENTS.md").read_bytes()
    before_skills = (repo / ".agents" / "skills.json").read_bytes()
    assert main(["init", "-C", str(repo)]) == 0
    assert (repo / ".aek" / "project.yaml").read_bytes() == before_proj
    assert (repo / "AGENTS.md").read_bytes() == before_agents
    assert (repo / ".agents" / "skills.json").read_bytes() == before_skills

    # Conflicting flags without --force refuse overwrite
    assert main(["init", "-C", str(repo), "--profile", "regulated"]) == 1
    assert (repo / ".aek" / "project.yaml").read_bytes() == before_proj

    # Clean removal restores user content only
    assert main(["sync", "-C", str(repo), "--remove"]) == 0
    assert (repo / "AGENTS.md").read_text(encoding="utf-8").strip() == user_agents.strip()
    removed_skills = json.loads((repo / ".agents" / "skills.json").read_text(encoding="utf-8"))
    assert removed_skills["entries"] == [{"path": "tools/custom-skills"}]
    assert not (repo / ".aek" / "skills").exists()


def test_malformed_markers_and_bad_json_fail_without_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    assert main(["init", "-C", str(repo), "--no-sync"]) == 0
    cfg = load_project_config(repo)

    bad_agents = f"# Custom\n{BEGIN_MARKER}\nunclosed\n"
    (repo / "AGENTS.md").write_text(bad_agents, encoding="utf-8")
    adapter = AntigravityAdapter()
    with pytest.raises(ConflictError):
        adapter.apply_sync(cfg, repo)
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == bad_agents
    assert not (repo / ".agents" / "skills.json").exists()

    (repo / "AGENTS.md").write_text("# Clean\n", encoding="utf-8")
    (repo / ".agents").mkdir()
    (repo / ".agents" / "skills.json").write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ConflictError):
        adapter.apply_sync(cfg, repo)
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "# Clean\n"


def test_p1_3_doctor_warns_unverified_until_live_verified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0

    monkeypatch.setattr("aek.adapters.antigravity.SKILLS_LIVE_VERIFIED", False)
    capsys.readouterr()
    assert main(["doctor", "-C", str(repo), "--json"]) == 0
    unverified_out = json.loads(capsys.readouterr().out)
    assert unverified_out["adapters"][0]["verification_status"] == "UNVERIFIED"
    assert any(
        d["level"] == "warn" and "UNVERIFIED" in d["message"]
        for d in unverified_out["diagnostics"]
    )

    monkeypatch.setattr("aek.adapters.antigravity.SKILLS_LIVE_VERIFIED", True)
    capsys.readouterr()
    assert main(["doctor", "-C", str(repo), "--json"]) == 0
    verified_out = json.loads(capsys.readouterr().out)
    assert verified_out["adapters"][0]["verification_status"] == "VERIFIED"
    assert not any(
        "UNVERIFIED" in d["message"] for d in verified_out["diagnostics"]
    )


@pytest.mark.parametrize(
    ("adapter_name", "rules_rel", "skills_dir_rel", "expected_status"),
    [
        ("claude-code", "CLAUDE.md", ".claude/skills", "VERIFIED"),
        ("codex", "AGENTS.md", ".agents/skills", "VERIFIED"),
        ("copilot", ".github/copilot-instructions.md", ".github/skills", "UNVERIFIED"),
    ],
)
def test_directory_adapters_sync_preserve_conflict_and_remove(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    adapter_name: str,
    rules_rel: str,
    skills_dir_rel: str,
    expected_status: str,
) -> None:
    repo = tmp_path / f"repo-{adapter_name}"
    repo.mkdir()
    rules_path = repo / rules_rel
    rules_path.parent.mkdir(parents=True, exist_ok=True)
    user_rules = f"# Custom {adapter_name} rules\n\nKeep user rules intact.\n"
    rules_path.write_text(user_rules, encoding="utf-8")

    # Pre-existing user skill that AEK must never delete
    custom_skill = repo / skills_dir_rel / "user-custom" / "SKILL.md"
    custom_skill.parent.mkdir(parents=True, exist_ok=True)
    custom_skill.write_text("---\nname: user-custom\ndescription: Custom\n---\n", encoding="utf-8")

    assert main(["init", "-C", str(repo), "--profile", "rapid", "--adapter", adapter_name]) == 0

    text = rules_path.read_text(encoding="utf-8")
    assert user_rules in text
    block = text[text.index(BEGIN_MARKER) : text.index(END_MARKER) + len(END_MARKER)]
    assert len(block.encode("utf-8")) <= MAX_AGENTS_BLOCK_BYTES

    for skill_name in (
        "aek-feature",
        "aek-bugfix",
        "aek-reverse-engineering",
        "aek-systematic-debugging",
        "aek-verification-before-completion",
    ):
        staged = repo / skills_dir_rel / skill_name / "SKILL.md"
        assert staged.is_file()
        assert MANAGED_SKILL_MARKER in staged.read_text(encoding="utf-8")

    # Idempotent second sync
    before = rules_path.read_bytes()
    assert main(["sync", "-C", str(repo)]) == 0
    assert rules_path.read_bytes() == before

    # Doctor reflects exact capability & verification status
    capsys.readouterr()
    assert main(["doctor", "-C", str(repo), "--json"]) == 0
    doc_out = json.loads(capsys.readouterr().out)
    assert doc_out["healthy"] is True
    assert doc_out["adapters"][0]["verification_status"] == expected_status
    if expected_status == "UNVERIFIED":
        assert any(d["level"] == "warn" and "UNVERIFIED" in d["message"] for d in doc_out["diagnostics"])

    # Clean removal restores user rules & user skill while removing AEK artifacts only
    assert main(["sync", "-C", str(repo), "--remove"]) == 0
    assert rules_path.read_text(encoding="utf-8").strip() == user_rules.strip()
    assert custom_skill.is_file()
    assert not (repo / skills_dir_rel / "aek-feature").exists()


def test_directory_adapter_refuses_to_overwrite_user_owned_colliding_skill(tmp_path: Path) -> None:
    repo = tmp_path / "conflict-skill"
    repo.mkdir()
    assert main(["init", "-C", str(repo), "--no-sync", "--adapter", "codex"]) == 0
    cfg = load_project_config(repo)

    user_aek_feature = repo / ".agents" / "skills" / "aek-feature" / "SKILL.md"
    user_aek_feature.parent.mkdir(parents=True, exist_ok=True)
    user_aek_feature.write_text("# User custom skill without marker\n", encoding="utf-8")

    adapter = get_adapter("codex")
    with pytest.raises(ConflictError, match="user-owned skill"):
        adapter.apply_sync(cfg, repo)
    assert not (repo / "AGENTS.md").exists()
    assert user_aek_feature.read_text(encoding="utf-8") == "# User custom skill without marker\n"


def test_generic_adapter_doctor_reports_unverified_and_catches_malformed_markers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "gen-repo"
    repo.mkdir()
    assert main(["init", "-C", str(repo), "--adapter", "generic"]) == 0

    capsys.readouterr()
    assert main(["doctor", "-C", str(repo), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["adapters"][0]["adapter"] == "generic"
    assert out["adapters"][0]["verification_status"] == "UNVERIFIED"
    assert out["adapters"][0]["skills"] == "unsupported"
    assert any(d["level"] == "warn" and "UNVERIFIED" in d["message"] for d in out["diagnostics"])

    # Duplicate/malformed markers caught cleanly by doctor
    (repo / "AGENTS.md").write_text(f"{BEGIN_MARKER}\n{BEGIN_MARKER}\n{END_MARKER}\n", encoding="utf-8")
    assert main(["doctor", "-C", str(repo)]) == 1


def test_claude_code_unverified_fallback_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "claude-unverified"
    repo.mkdir()
    assert main(["init", "-C", str(repo), "--adapter", "claude-code"]) == 0

    monkeypatch.setattr("aek.adapters.claude_code.CLAUDE_LIVE_VERIFIED", False)
    capsys.readouterr()
    assert main(["doctor", "-C", str(repo), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["adapters"][0]["verification_status"] == "UNVERIFIED"
    assert any(d["level"] == "warn" and "UNVERIFIED" in d["message"] for d in out["diagnostics"])
    assert set(SUPPORTED_ADAPTERS) == {"antigravity", "claude-code", "codex", "copilot", "generic"}


@pytest.mark.parametrize(
    ("adapter", "rules", "skill"),
    [
        ("antigravity", "AGENTS.md", ".aek/skills/aek-bugfix/SKILL.md"),
        ("claude-code", "CLAUDE.md", ".claude/skills/aek-bugfix/SKILL.md"),
        ("codex", "AGENTS.md", ".agents/skills/aek-bugfix/SKILL.md"),
        ("copilot", ".github/copilot-instructions.md", ".github/skills/aek-bugfix/SKILL.md"),
        ("generic", "AGENTS.md", None),
    ],
)
def test_adapter_invokes_shared_workflow_and_gate(tmp_path: Path, adapter: str, rules: str, skill: str | None) -> None:
    import sys

    from conftest import init_git_repo

    from aek.core.io import quote_command_arg
    from aek.packs.engineering.config import write_project_config

    init_git_repo(tmp_path, files={"app.py": "pass\n"})
    assert main(["init", "-C", str(tmp_path), "--adapter", adapter, "--profile", "rapid"]) == 0
    raw = dict(load_project_config(tmp_path).raw)
    raw["required_adapter_capabilities"] = ["rules", "workflow", "quality_gates"] + (["skills"] if skill else [])
    raw["checks"] = [{"id": "smoke", "kind": "test", "command": f"{quote_command_arg(sys.executable)} -c \"print(0)\""}]
    write_project_config(tmp_path, raw)
    assert main(["sync", "-C", str(tmp_path)]) == 0
    rendered = (tmp_path / rules).read_bytes()
    assert b"aek plan" in rendered and b"aek verify" in rendered
    if skill:
        staged = (tmp_path / skill).read_bytes()
        assert b"aek-bugfix" in staged
    assert main(["sync", "-C", str(tmp_path)]) == 0
    assert (tmp_path / rules).read_bytes() == rendered
    if skill:
        assert (tmp_path / skill).read_bytes() == staged
    assert main(["doctor", "-C", str(tmp_path)]) == 0
    assert main(["plan", "-C", str(tmp_path), "--intent", "bugfix", "--task", "smoke", "--files", "app.py"]) == 0
    assert main(["verify", "-C", str(tmp_path), "--task", "smoke", "--strict"]) == 0


def test_required_skills_reject_generic_before_projection(tmp_path: Path, capsys) -> None:
    from aek.packs.engineering.config import write_project_config

    assert main(["init", "-C", str(tmp_path), "--adapter", "generic", "--no-sync"]) == 0
    config = dict(load_project_config(tmp_path).raw)
    config["required_adapter_capabilities"] = ["skills"]
    write_project_config(tmp_path, config)
    assert main(["sync", "-C", str(tmp_path)]) == 1
    assert "cannot provide required capability 'skills'" in capsys.readouterr().err
    assert main(["doctor", "-C", str(tmp_path)]) == 1
    assert not (tmp_path / "AGENTS.md").exists()

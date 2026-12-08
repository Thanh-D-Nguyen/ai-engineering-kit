"""Compatibility tests for v1 on-disk fixtures, CLI contracts, adapter preservation, and Base/pack seam."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import init_git_repo

from aek.adapters import get_adapter
from aek.adapters.base import BEGIN_MARKER, END_MARKER
from aek.cli import main
from aek.core.io import quote_command_arg
from aek.core.policy import PolicyDowngradeError, PolicySchema, apply_policy_overrides
from aek.core.state import (
    invalidate_stale_phases,
    mark_phase_completed,
    sha256_repo_file,
)
from aek.core.workflows import StepSpec, build_phase_record
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.gates import load_evidence
from aek.packs.engineering.state import load_task_state

REPO_ROOT = Path(__file__).resolve().parent.parent
V1_FIXTURE_ROOT = REPO_ROOT / "tests" / "fixtures" / "v1"


def _copy_lf_bytes(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes().replace(b"\r\n", b"\n"))


def test_v1_fixture_opens_and_behaves_identically_for_status_and_verify(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "v1-repo"
    repo.mkdir()

    for rel in ("pyproject.toml", "app.py", "tests/test_app.py"):
        _copy_lf_bytes(V1_FIXTURE_ROOT / "workspace" / rel, repo / rel)

    _copy_lf_bytes(V1_FIXTURE_ROOT / "project.yaml", repo / ".aek" / "project.yaml")
    _copy_lf_bytes(
        V1_FIXTURE_ROOT / "tasks" / "sample-v1-task" / "state.json",
        repo / ".aek" / "tasks" / "sample-v1-task" / "state.json",
    )
    _copy_lf_bytes(
        V1_FIXTURE_ROOT / "tasks" / "sample-v1-task" / "evidence.json",
        repo / ".aek" / "tasks" / "sample-v1-task" / "evidence.json",
    )

    cfg = load_project_config(repo)
    assert cfg.project_name == "v1-sample"
    assert cfg.profile == "standard"
    state = load_task_state(repo, "sample-v1-task")
    assert state["intent"] == "bugfix"
    evidence = load_evidence(repo, "sample-v1-task")
    assert evidence is not None
    assert evidence["overall_status"] == "PASS"

    capsys.readouterr()
    rc_status = main(["status", "-C", str(repo), "--task", "sample-v1-task", "--json"])
    assert rc_status == 0
    status_payload = json.loads(capsys.readouterr().out)
    assert set(status_payload.keys()) == {
        "task_id",
        "intent",
        "profile",
        "route_path",
        "complexity",
        "risk",
        "selected_skills",
        "escalations",
        "phases",
        "stale_phases",
        "workflow_progress",
        "evidence_status",
        "evidence_stale",
        "evidence_stale_reasons",
    }
    assert status_payload["task_id"] == "sample-v1-task"
    assert status_payload["intent"] == "bugfix"
    assert status_payload["route_path"] == "FAST"
    assert status_payload["evidence_status"] == "PARTIAL"
    assert status_payload["evidence_stale"] is True
    assert status_payload["stale_phases"] == []

    rc_verify = main(["verify", "-C", str(repo), "--task", "sample-v1-task", "--json"])
    assert rc_verify == 0
    verify_payload = json.loads(capsys.readouterr().out)
    assert verify_payload["overall_status"] == "PASS"
    assert verify_payload["stale"] is False
    assert verify_payload["deterministic"][0]["id"] == "pytest"
    assert verify_payload["deterministic"][0]["cached"] is False

    # Modifying target file invalidates v1 task phase and cached evidence identically to v0.1
    (repo / "app.py").write_bytes(b"def add(a: int, b: int) -> int:\n    return a + b + 0\n")
    capsys.readouterr()
    assert main(["status", "-C", str(repo), "--task", "sample-v1-task", "--json"]) == 0
    stale_payload = json.loads(capsys.readouterr().out)
    assert stale_payload["evidence_stale"] is True
    assert "verify" in stale_payload["stale_phases"]
    assert stale_payload["evidence_status"] == "PARTIAL"


def test_fast_plan_json_shape_exit_code_and_lightweight_execution(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "fast-repo"
    repo.mkdir()
    init_git_repo(repo, files={"app.py": "def add(a: int, b: int) -> int:\n    return a + b\n"})

    cfg_data = build_default_project_config(repo, name="fast-demo", profile="standard")
    py_exe = quote_command_arg(sys.executable)
    cfg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{py_exe} -c \"print('ok')\"", "required": True}
    ]
    write_project_config(repo, cfg_data)

    capsys.readouterr()
    rc_plan = main(
        [
            "plan",
            "-C",
            str(repo),
            "--task",
            "fast-v1",
            "--intent",
            "bugfix",
            "--files",
            "app.py",
            "--json",
        ]
    )
    assert rc_plan == 0
    plan_payload = json.loads(capsys.readouterr().out)
    assert set(plan_payload.keys()) == {
        "schema_version",
        "task_id",
        "title",
        "created_at",
        "updated_at",
        "base_commit",
        "intent",
        "profile",
        "classification",
        "route",
        "escalations",
        "context_manifest",
        "phases",
        "latest_evidence_path",
    }
    assert plan_payload["route"]["path"] == "FAST"
    assert [p["id"] for p in plan_payload["phases"]] == ["inspect", "modify", "verify"]

    rc_verify = main(["verify", "-C", str(repo), "--task", "fast-v1", "--json"])
    assert rc_verify == 0
    verify_payload = json.loads(capsys.readouterr().out)
    assert verify_payload["overall_status"] == "PASS"
    assert verify_payload["semantic"] == []
    assert verify_payload["human_decisions"] == []

    final_state = load_task_state(repo, "fast-v1")
    phase_status = {p["id"]: p["status"] for p in final_state["phases"]}
    assert phase_status == {"inspect": "skipped", "modify": "skipped", "verify": "completed"}


def test_standard_verify_json_shape_and_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "std-repo"
    repo.mkdir()
    init_git_repo(repo, files={"a.py": "x = 1\n", "b.py": "y = 2\n", "c.py": "z = 3\n"})

    cfg_data = build_default_project_config(repo, name="std-demo", profile="standard")
    py_exe = quote_command_arg(sys.executable)
    cfg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{py_exe} -c \"print('ok')\"", "required": True}
    ]
    write_project_config(repo, cfg_data)

    assert (
        main(
            [
                "plan",
                "-C",
                str(repo),
                "--task",
                "std-v1",
                "--intent",
                "feature",
                "--files",
                "a.py",
                "b.py",
                "c.py",
            ]
        )
        == 0
    )

    capsys.readouterr()
    rc_partial = main(["verify", "-C", str(repo), "--task", "std-v1", "--json"])
    assert rc_partial == 2
    partial_payload = json.loads(capsys.readouterr().out)
    expected_keys = {
        "schema_version",
        "task_id",
        "generated_at",
        "git_head",
        "working_tree_dirty",
        "profile",
        "route_path",
        "overall_status",
        "stale",
        "policy_overrides_digest",
        "deterministic",
        "semantic",
        "human_decisions",
    }
    assert set(partial_payload.keys()) == expected_keys
    assert partial_payload["route_path"] == "STANDARD"
    assert partial_payload["overall_status"] == "PARTIAL"
    assert partial_payload["semantic"][0]["id"] == "architecture-and-requirements"
    assert partial_payload["semantic"][0]["status"] == "NOT_RUN"

    rc_pass = main(
        [
            "verify",
            "-C",
            str(repo),
            "--task",
            "std-v1",
            "--record-semantic",
            "architecture-and-requirements=PASS",
            "--evidence-ref",
            "a.py:1",
            "--notes",
            "Reviewed",
            "--json",
        ]
    )
    assert rc_pass == 0
    pass_payload = json.loads(capsys.readouterr().out)
    assert set(pass_payload.keys()) == expected_keys
    assert pass_payload["overall_status"] == "PASS"

    cfg_data["checks"] = [
        {"id": "ok-test", "kind": "test", "command": f"{py_exe} -c \"import sys; sys.exit(1)\"", "required": True}
    ]
    write_project_config(repo, cfg_data)
    rc_fail = main(["verify", "-C", str(repo), "--task", "std-v1", "--no-cache", "--json"])
    assert rc_fail == 1
    fail_payload = json.loads(capsys.readouterr().out)
    assert fail_payload["overall_status"] == "FAIL"


def test_adapter_sync_preserves_user_files_byte_exact_lf_and_crlf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    repo = tmp_path / "adapter-repo"
    repo.mkdir()

    user_agents_bytes = b"# User Header\n\nKeep logic simple.\n\n<!-- user:note -->\nDo not alter.\n"
    user_claude_bytes = b"# Team Claude Rules\r\n\r\nKeep handlers pure.\r\n"
    user_skill_bytes = b"---\r\nname: my-custom-skill\r\n---\r\n\r\nUser skill.\r\n"
    user_skills_cfg = {
        "inherits": [{"path": "/shared/team/skills.json"}],
        "entries": [{"path": "tools/custom-skills"}],
    }

    (repo / "AGENTS.md").write_bytes(user_agents_bytes)
    (repo / "CLAUDE.md").write_bytes(user_claude_bytes)
    (repo / ".agents").mkdir()
    (repo / ".agents" / "skills.json").write_text(json.dumps(user_skills_cfg), encoding="utf-8")
    (repo / ".claude" / "skills" / "my-custom-skill").mkdir(parents=True)
    (repo / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").write_bytes(user_skill_bytes)

    assert (
        main(
            [
                "init",
                "-C",
                str(repo),
                "--profile",
                "standard",
                "--adapter",
                "antigravity",
                "--adapter",
                "claude-code",
            ]
        )
        == 0
    )
    assert main(["sync", "-C", str(repo)]) == 0

    marker_bytes = BEGIN_MARKER.encode("utf-8")
    agents_after = (repo / "AGENTS.md").read_bytes()
    assert agents_after.startswith(user_agents_bytes + b"\n" + marker_bytes)

    claude_after = (repo / "CLAUDE.md").read_bytes()
    assert claude_after.startswith(user_claude_bytes + b"\r\n" + marker_bytes)
    assert b"\n" not in claude_after.replace(b"\r\n", b"")

    assert (repo / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").read_bytes() == user_skill_bytes
    skills_cfg_after = json.loads((repo / ".agents" / "skills.json").read_text(encoding="utf-8"))
    assert skills_cfg_after["inherits"] == user_skills_cfg["inherits"]
    assert {"path": "tools/custom-skills"} in skills_cfg_after["entries"]

    assert main(["sync", "-C", str(repo), "--remove"]) == 0
    assert (repo / "CLAUDE.md").read_bytes() == user_claude_bytes
    assert (repo / "AGENTS.md").read_bytes() == user_agents_bytes
    assert (repo / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").read_bytes() == user_skill_bytes


def test_base_pack_separation_and_pack_agnostic_primitives(tmp_path: Path) -> None:
    base_files = [
        *sorted((REPO_ROOT / "src" / "aek" / "core").glob("*.py")),
        *sorted((REPO_ROOT / "src" / "aek" / "quality").glob("*.py")),
        *sorted((REPO_ROOT / "src" / "aek" / "adapters").glob("*.py")),
    ]
    base_rel_paths = {p.relative_to(REPO_ROOT).as_posix() for p in base_files}
    assert "src/aek/core/config.py" in base_rel_paths
    for adapter_mod in (
        "src/aek/adapters/__init__.py",
        "src/aek/adapters/antigravity.py",
        "src/aek/adapters/base.py",
        "src/aek/adapters/claude_code.py",
        "src/aek/adapters/codex.py",
        "src/aek/adapters/copilot.py",
        "src/aek/adapters/generic.py",
    ):
        assert adapter_mod in base_rel_paths

    forbidden_patterns = (
        r"(?<![A-Za-z0-9_-])feature(?![A-Za-z0-9_-])",
        r"(?<![A-Za-z0-9_-])bugfix(?![A-Za-z0-9_-])",
        r"(?<![A-Za-z0-9_-])reverse-engineering(?![A-Za-z0-9_-])",
        r"\bFAST\b",
        r"\bSTANDARD\b",
        r"\bDEEP\b",
        r"(?<![A-Za-z0-9_-])rapid(?![A-Za-z0-9_-])",
        r"(?<![A-Za-z0-9_-])standard(?![A-Za-z0-9_-])",
        r"(?<![A-Za-z0-9_-])regulated(?![A-Za-z0-9_-])",
        r"\bbase_commit\b",
        r"\bgit_head\b",
    )
    forbidden_token_rx = re.compile("|".join(forbidden_patterns))

    for path in base_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("aek.packs"), f"{path} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("aek.packs"), f"{path} imports from {node.module}"
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                match = forbidden_token_rx.search(node.value)
                assert match is None, (
                    f"{path}:{node.lineno} hardcodes pack/git token {match.group(0)!r} in {node.value!r}"
                )

    # Generic PolicySchema + apply_policy_overrides works with non-engineering schema
    custom_schema = PolicySchema(
        ordered_enums={"min_tier": {"LOW": 0, "HIGH": 1}},
        upper_bounded_ints=frozenset({"max_items"}),
        raise_only_bools=frozenset({"require_signoff"}),
        raise_only_lists=frozenset({"required_stages"}),
    )
    base_policy = {
        "min_tier": "HIGH",
        "max_items": 2,
        "require_signoff": True,
        "required_stages": ["render"],
    }
    raised = apply_policy_overrides(
        base_policy,
        {"max_items": 1, "required_stages": ["qa"]},
        schema=custom_schema,
        profile_label="Custom",
    )
    assert raised["max_items"] == 1
    assert raised["required_stages"] == ["render", "qa"]

    with pytest.raises(PolicyDowngradeError, match="Custom policy_overrides"):
        apply_policy_overrides(
            base_policy,
            {"min_tier": "LOW"},
            schema=custom_schema,
            profile_label="Custom",
        )

    # Generic phase completion and fingerprint invalidation work with arbitrary step IDs
    (tmp_path / "model.json").write_text('{"v": 1}\n', encoding="utf-8")
    step = StepSpec(
        id="render_deliverable",
        objective="Render output from model.",
        required_evidence=("deliverable_rendered",),
    )
    synth_state: dict[str, object] = {
        "route": {"path": "CUSTOM"},
        "phases": [build_phase_record(step)],
    }
    mark_phase_completed(
        synth_state,
        "render_deliverable",
        inputs_fingerprint={"model.json": sha256_repo_file(tmp_path, "model.json")},
        evidence=["out/deliverable.html"],
    )
    assert invalidate_stale_phases(
        synth_state,
        lambda _pid: {"model.json": sha256_repo_file(tmp_path, "model.json")},
    ) == []

    (tmp_path / "model.json").write_text('{"v": 2}\n', encoding="utf-8")
    stale = invalidate_stale_phases(
        synth_state,
        lambda _pid: {"model.json": sha256_repo_file(tmp_path, "model.json")},
    )
    assert stale == ["render_deliverable"]

    # End-to-end Base standalone execution on disk with aek.packs blocked
    standalone_root = tmp_path / "standalone"
    standalone_root.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    subprocess_script = f"""
import sys
from pathlib import Path
import pytest

sys.modules["aek.packs"] = None

from aek.adapters import get_adapter
from aek.adapters.base import render_agents_block
from aek.core.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.core.state import (
    invalidate_stale_phases,
    json_record_path,
    load_json_state,
    mark_phase_completed,
    save_json_state,
    sha256_repo_file,
)
from aek.core.workflows import (
    StepSpec,
    WorkflowSpec,
    build_phase_record,
    lookup_workflow_steps,
    select_skills_for_workflow,
    summarize_workflow_progress,
)
from aek.quality.gates import (
    aggregate_overall_status,
    load_evidence_file,
    save_evidence_file,
)

repo = Path({str(standalone_root)!r})
outside = Path({str(outside_dir)!r})

# 1. Config round-trip with non-engineering workflow/profile/skills and omitted defaults
cfg_data = build_default_project_config(
    repo,
    name="design-studio",
    profile="studio",
    workflows=["basic-design"],
    skills=["design-pack"],
)
write_project_config(repo, cfg_data)

def custom_resolver(profile_name, overrides=None, check_waiver=None):
    return {{"profile": profile_name, "strict_tokens": True, **(overrides or {{}})}}

cfg = load_project_config(repo, policy_resolver=custom_resolver)
assert cfg.profile == "studio"
assert cfg.workflows == ["basic-design"]
assert cfg.skills == ["design-pack"]
assert cfg.effective_policy["strict_tokens"] is True

omitted_repo = repo / "omitted-defaults"
omitted_repo.mkdir()
(omitted_repo / ".aek").mkdir()
(omitted_repo / ".aek" / "project.yaml").write_text(
    'schema_version: "1.0"\\nproject:\\n  name: minimal\\nprofile: custom\\n',
    encoding="utf-8",
)
omitted_cfg = load_project_config(omitted_repo, policy_resolver=custom_resolver)
assert omitted_cfg.workflows == []
assert omitted_cfg.skills == []

# 2. Single-track ordered WorkflowSpec + progress summary without intent/route keys
wf = WorkflowSpec(
    name="basic-design",
    steps=(
        StepSpec(
            id="brief",
            objective="Capture design brief.",
            required_evidence=("brief_captured",),
            skills=("design-pack",),
            read_only=True,
        ),
        StepSpec(
            id="render_deliverable",
            objective="Render design tokens and artifact.",
            required_evidence=("deliverable_rendered",),
            skills=("design-pack",),
        ),
    ),
)
assert [s.id for s in lookup_workflow_steps({{"basic-design": wf}}, "basic-design")] == [
    "brief",
    "render_deliverable",
]
assert select_skills_for_workflow(wf, ["design-pack", "other-skill"]) == ["design-pack"]

# 3. Custom state persistence & staleness on disk under .aek/runs/<id>/
(repo / "spec.json").write_text('{{"v": 1}}\\n', encoding="utf-8")
state_path = json_record_path(repo, "run-001", base_dir=".aek/runs", filename="state.json")
run_state = {{
    "run_id": "run-001",
    "workflow": "basic-design",
    "profile": "studio",
    "phases": [build_phase_record(s) for s in wf.steps],
}}
mark_phase_completed(
    run_state,
    "brief",
    inputs_fingerprint={{"spec.json": sha256_repo_file(repo, "spec.json")}},
    evidence=["notes/brief.md"],
)
save_json_state(repo, state_path, run_state)
reloaded_state = load_json_state(repo, state_path)
assert reloaded_state["workflow"] == "basic-design"
assert reloaded_state["phases"][0]["status"] == "completed"

progress = summarize_workflow_progress(reloaded_state)
assert progress["workflow"] == "basic-design"
assert progress["completed_steps"] == 1
assert progress["total_steps"] == 2
assert progress["next_step"] == "render_deliverable"
assert "path" not in progress

(repo / "spec.json").write_text('{{"v": 2}}\\n', encoding="utf-8")
assert invalidate_stale_phases(
    reloaded_state,
    lambda _pid: {{"spec.json": sha256_repo_file(repo, "spec.json")}},
) == ["brief"]

# Symlink escape rejected on Base state path helper
escape_repo = repo / "escape-check"
escape_repo.mkdir()
(escape_repo / ".aek").mkdir()
(escape_repo / ".aek" / "runs").symlink_to(outside, target_is_directory=True)
with pytest.raises(ValueError, match="escapes repository root"):
    json_record_path(escape_repo, "run-001", base_dir=".aek/runs", filename="state.json")

# 4. Non-Git evidence persistence on disk under .aek/runs/<id>/evidence.json
ev_path = json_record_path(repo, "run-001", base_dir=".aek/runs", filename="evidence.json")
det = [{{"id": "token-lint", "kind": "lint", "required": True, "status": "PASS"}}]
sem = [{{"id": "visual-polish", "required": True, "status": "PASS"}}]
hum = []
overall = aggregate_overall_status(det, sem, hum, stale=False)
assert overall == "PASS"
custom_evidence = {{
    "run_id": "run-001",
    "profile": "studio",
    "overall_status": overall,
    "deterministic": det,
    "semantic": sem,
    "human_decisions": hum,
}}
save_evidence_file(repo, ev_path, custom_evidence)
reloaded_ev = load_evidence_file(repo, ev_path)
assert reloaded_ev is not None
assert reloaded_ev["overall_status"] == "PASS"
assert "git_head" not in reloaded_ev
assert "route_path" not in reloaded_ev

# 5. Adapter block rendering & sync without aek.packs
default_block = render_agents_block(cfg)
for forbidden in ("feature", "bugfix", "reverse-engineering", "FAST", "STANDARD", "DEEP"):
    assert forbidden not in default_block
custom_rules = (
    "## Design Studio Harness",
    "",
    "- Follow basic-design workflow before rendering.",
)
generic = get_adapter("generic")
report = generic.apply_sync(cfg, repo, rules_lines=custom_rules)
assert report.changed == ["AGENTS.md"]
assert "Follow basic-design workflow" in (repo / "AGENTS.md").read_text(encoding="utf-8")
diags = generic.doctor_check(cfg, repo, rules_lines=custom_rules)
assert any(d.level == "ok" for d in diags)
"""
    proc = subprocess.run(
        [sys.executable, "-c", subprocess_script],
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Standalone Base subprocess failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"


def test_v1_engineering_managed_blocks_byte_identical_across_all_adapters(tmp_path: Path) -> None:
    expected_rules_by_adapter = {
        "antigravity": "AGENTS.md",
        "claude-code": "CLAUDE.md",
        "codex": "AGENTS.md",
        "copilot": ".github/copilot-instructions.md",
        "generic": "AGENTS.md",
    }
    expected_body = (
        f"{BEGIN_MARKER}\n"
        "## AEK Harness (profile: `standard` | project: `v1-bytes`)\n"
        "\n"
        "- **Before editing:** run `aek plan --intent <feature|bugfix|reverse-engineering> --files <paths>` "
        "in parallel with reading target files (not as a separate turn); on a `FAST` route, skip loading "
        "skill docs and skip `aek status` phase bookkeeping.\n"
        "- **Selected skills:** aek-feature, aek-bugfix, aek-reverse-engineering, aek-systematic-debugging, "
        "aek-verification-before-completion (load selectively on `STANDARD`/`DEEP` tasks or complex debugging; "
        "skip on simple `FAST` edits).\n"
        "- **Verification rule (non-negotiable):** run `aek verify` once after final edits (it executes "
        "configured test/lint checks directly — do not run a separate test command before it or `aek status` "
        "after a passing `aek verify`). `NOT_RUN`, `PARTIAL`, or `FAIL` on any required gate never counts as `PASS`.\n"
        "- **Resume/drift check:** run `aek status` only when resuming an existing task or inspecting scope escalations.\n"
        f"{END_MARKER}\n"
    )
    for adapter_name, rules_rel in expected_rules_by_adapter.items():
        repo = tmp_path / f"repo-{adapter_name}"
        repo.mkdir()
        cfg_data = build_default_project_config(
            repo,
            name="v1-bytes",
            profile="standard",
            adapters=[adapter_name],
        )
        write_project_config(repo, cfg_data)
        cfg = load_project_config(repo)
        get_adapter(adapter_name).apply_sync(cfg, repo)
        actual_bytes = (repo / rules_rel).read_bytes()
        assert actual_bytes == expected_body.encode("utf-8"), f"Managed block mismatch for {adapter_name}"

        # Also verify CRLF preservation yields exact CRLF block
        crlf_repo = tmp_path / f"crlf-{adapter_name}"
        crlf_repo.mkdir()
        rules_file = crlf_repo / rules_rel
        rules_file.parent.mkdir(parents=True, exist_ok=True)
        rules_file.write_bytes(b"# Existing\r\n")
        cfg_crlf_data = build_default_project_config(
            crlf_repo,
            name="v1-bytes",
            profile="standard",
            adapters=[adapter_name],
        )
        write_project_config(crlf_repo, cfg_crlf_data)
        cfg_crlf = load_project_config(crlf_repo)
        get_adapter(adapter_name).apply_sync(cfg_crlf, crlf_repo)
        expected_crlf = b"# Existing\r\n\r\n" + expected_body.replace("\n", "\r\n").encode("utf-8")
        assert rules_file.read_bytes() == expected_crlf, f"CRLF managed block mismatch for {adapter_name}"

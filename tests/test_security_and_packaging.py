"""Security regression tests (S1-S5) and install/upgrade/removal lifecycle tests."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest
from conftest import init_git_repo
from fixtures.py_textstats.build import materialize_py_textstats_fixture

from aek.adapters.base import bundled_skill_text
from aek.cli import main
from aek.core.context import ContextHints
from aek.core.glob import match_any_glob, posix_glob_match, resolve_repo_rel
from aek.core.io import atomic_write_text, redact_secrets
from aek.core.schemas import load_schema
from aek.core.state import sha256_repo_file
from aek.eval.grading import compute_diff_metrics, measure_context_injected_bytes
from aek.eval.harness import _create_aek_shim_dir, _verify_base_commit, run_eval
from aek.eval.runners import (
    AgentRunRequest,
    AntigravityRunner,
    ClaudeCodeRunner,
    CommandAgentRunner,
)
from aek.eval.spec import HeldConstantControls, load_fixture_spec
from aek.packs.engineering.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.packs.engineering.git_scope import GitFilesystemContextProvider
from aek.packs.engineering.router import RoutingInputs, classify_and_route
from aek.packs.engineering.state import task_dir


def test_s1_task_id_traversal_rejected_across_cli_and_eval(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo, files={"app.py": "x = 1\n"})
    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0

    for bad_id in ("../escape", "sub/task", "..", ".hidden", "bad\\task", ""):
        with pytest.raises(ValueError, match="Invalid task_id"):
            task_dir(repo, bad_id)

    for cmd_args in (
        ["plan", "-C", str(repo), "--task", "../escape", "--files", "app.py"],
        ["status", "-C", str(repo), "--task", "../escape"],
        ["verify", "-C", str(repo), "--task", "../escape"],
        ["approve", "-C", str(repo), "--task", "../escape", "--gate", "sensitive_path"],
    ):
        assert main(cmd_args) == 1

    assert not (repo / ".aek" / "escape").exists()

    # Eval fixture manifest rejects traversal task_id
    manifest = tmp_path / "eval-fixture.yaml"
    fx_repo = tmp_path / "fx-repo"
    fx_repo.mkdir()
    init_git_repo(fx_repo, files={"a.py": "x = 1\n"})
    manifest.write_text(
        json.dumps(
            {
                "fixture_name": "bad-task-id",
                "repo_path": str(fx_repo),
                "base_commit": "0123456789abcdef0123456789abcdef01234567",
                "tasks": [
                    {
                        "task_id": "../escape",
                        "prompt": "Fix it",
                        "acceptance_command": "echo ok",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid 'task_id'"):
        load_fixture_spec(manifest)

    # _verify_base_commit rejects non-hex option-like refs
    with pytest.raises(ValueError, match="Invalid base_commit"):
        _verify_base_commit(fx_repo, "--upload-pack=evil")


def test_s2_repo_root_path_containment_and_symlink_guards(tmp_path: Path) -> None:
    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = 'top'\n", encoding="utf-8")

    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(
        repo,
        files={
            "src/app.py": "x = 1\n",
            "src/auth/sec.py": "TOKEN = 1\n",
        },
    )
    cfg_data = build_default_project_config(repo, name="s2", profile="rapid")
    cfg_data["sensitive_paths"] = ["src/auth/**"]
    write_project_config(repo, cfg_data)
    cfg = load_project_config(repo)

    # Traversal and external absolute paths are rejected
    with pytest.raises(ValueError, match="escapes repository root"):
        resolve_repo_rel("../outside.py", repo)
    with pytest.raises(ValueError, match="escapes repository root"):
        resolve_repo_rel(str(outside), repo)
    with pytest.raises(ValueError, match="escapes repository root"):
        sha256_repo_file(repo, "../outside.py")

    # Dot-dot segment inside repo normalizes cleanly so sensitive_paths cannot be bypassed
    assert resolve_repo_rel("src/other/../auth/sec.py", repo) == "src/auth/sec.py"
    decision = classify_and_route(
        cfg,
        RoutingInputs(intent="feature", target_files=["src/other/../auth/sec.py"]),
    )
    assert decision.path == "DEEP"
    assert decision.sensitive_paths_matched == ["src/auth/sec.py"]

    assert main(["plan", "-C", str(repo), "--task", "t-escape", "--files", "../outside.py"]) == 1

    # Symlink escaping repo root is rejected by sha256_repo_file and skipped by context provider
    if hasattr(os, "symlink"):
        link_path = repo / "leak.py"
        try:
            link_path.symlink_to(outside)
        except OSError:
            pass
        else:
            with pytest.raises(ValueError, match="escapes repository root"):
                sha256_repo_file(repo, "leak.py")
            pointers = GitFilesystemContextProvider().discover(
                repo, ContextHints(target_files=["src/app.py"])
            )
            assert all(p.path != "leak.py" for p in pointers)

            # Eval grading helpers do not read through external symlinks
            metrics = compute_diff_metrics(repo, "HEAD", ["src/app.py"])
            assert "leak.py" in metrics.changed_paths
            assert metrics.lines_added == 0

            link_agents = repo / "AGENTS.md"
            link_agents.symlink_to(outside)
            assert measure_context_injected_bytes(repo, "aek") == 0

    # Bundled skill & schema loaders reject traversal names
    assert bundled_skill_text("../profiles/rapid.yaml") is None
    assert bundled_skill_text("aek-feature") is not None
    with pytest.raises(ValueError, match="Invalid schema name"):
        load_schema("../project")


def test_s3_command_quoting_option_injection_and_shim_permissions(tmp_path: Path) -> None:
    ws = tmp_path / "space dir"
    ws.mkdir()
    script = tmp_path / "echo_env.py"
    script.write_text(
        "import json, sys\nprint(json.dumps({'transcript': sys.argv[1]}))\n",
        encoding="utf-8",
    )
    runner = CommandAgentRunner(f'"{sys.executable}" "{script}" {{workspace}}')
    res = runner.run(
        AgentRunRequest(
            workspace=ws,
            prompt="hello",
            arm="native",
            model_id="m1",
            reasoning_effort=None,
            tool_permissions="plan",
            timeout_seconds=10,
            max_turns=None,
            env=dict(os.environ),
            allow_unisolated=True,
        )
    )
    assert res.exit_code == 0
    assert res.transcript_text == str(ws)

    for bad_flag in ("--evil", "-x", ""):
        req = AgentRunRequest(
            workspace=ws,
            prompt="hello",
            arm="native",
            model_id=bad_flag,
            reasoning_effort=None,
            tool_permissions="plan",
            timeout_seconds=10,
            max_turns=None,
            env={},
        )
        with pytest.raises(ValueError, match="Invalid model_id"):
            AntigravityRunner().build_command(req)
        with pytest.raises(ValueError, match="Invalid model_id"):
            ClaudeCodeRunner().build_command(req)

    req_bad_effort = AgentRunRequest(
        workspace=ws,
        prompt="hello",
        arm="native",
        model_id="valid-model",
        reasoning_effort="--inject",
        tool_permissions="plan",
        timeout_seconds=10,
        max_turns=None,
        env={},
    )
    with pytest.raises(ValueError, match="Invalid reasoning_effort"):
        AntigravityRunner().build_command(req_bad_effort)

    shim_dir = _create_aek_shim_dir(tmp_path / "shim-parent")
    if os.name != "nt":
        shim_mode = stat.S_IMODE((shim_dir / "aek").stat().st_mode)
        assert shim_mode == 0o700


def test_s4_secret_redaction_in_quality_and_eval_outputs(tmp_path: Path) -> None:
    sha = "a" * 64
    sample = (
        f"sha256={sha}\n"
        "Authorization: Bearer super_secret_bearer_token_12345\n"
        "token=ghp_1234567890abcdefghij1234567890abcd\n"
        "openai=sk-proj-abcdefghijklmnopqrstuvwxyz1234\n"
        "aws=AKIAIOSFODNN7EXAMPLE\n"
        "API_KEY=my_very_secret_api_key_value\n"
        "-----BEGIN RSA PRIVATE KEY-----\nMIIBOgIBAAJBALeaked\n-----END RSA PRIVATE KEY-----\n"
    )
    redacted = redact_secrets(sample)
    assert sha in redacted
    assert "super_secret_bearer_token_12345" not in redacted
    assert "ghp_1234567890" not in redacted
    assert "sk-proj-abcdef" not in redacted
    assert "AKIAIOSFODNN7EXAMPLE" not in redacted
    assert "my_very_secret_api_key_value" not in redacted
    assert "MIIBOgIBAAJBALeaked" not in redacted
    assert "[REDACTED_PRIVATE_KEY]" in redacted

    # Quality gate evidence.json output_tail redacts secrets
    repo = tmp_path / "sec-repo"
    repo.mkdir()
    init_git_repo(repo, files={"app.py": "x = 1\n"})
    cfg_data = build_default_project_config(repo, name="sec", profile="rapid")
    cfg_data["checks"] = [
        {
            "id": "leak",
            "kind": "test",
            "command": f'"{sys.executable}" -c "print(\'API_KEY=super_secret_test_token_999\')"',
        }
    ]
    write_project_config(repo, cfg_data)
    assert main(["plan", "-C", str(repo), "--task", "t-sec", "--files", "app.py"]) == 0
    assert main(["verify", "-C", str(repo), "--task", "t-sec"]) == 0
    ev = json.loads((repo / ".aek" / "tasks" / "t-sec" / "evidence.json").read_text(encoding="utf-8"))
    tail = ev["deterministic"][0]["output_tail"]
    assert "super_secret_test_token_999" not in tail
    assert "API_KEY=[REDACTED]" in tail

    # Eval harness redacts secrets before persisting transcript/raw_stdout/raw_stderr
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    fixture = load_fixture_spec(manifest)
    leaky_agent = tmp_path / "leaky_agent.py"
    leaky_agent.write_text(
        "import sys\n"
        "print('Authorization: Bearer live_eval_secret_token_xyz')\n"
        "print('PASSWORD=eval_secret_password_123', file=sys.stderr)\n",
        encoding="utf-8",
    )
    res = run_eval(
        fixture=fixture,
        controls=HeldConstantControls(
            agent_name="custom",
            agent_version="1.0",
            model_id="custom",
            reasoning_effort=None,
            tool_permissions="plan",
            aek_version="0.1.0",
            timeout_seconds=30,
            max_turns=None,
            budget_limit_usd=None,
            trials_per_arm=1,
        ),
        arms=("native",),
        run_mode="REAL",
        allow_unisolated=True,
        runner=CommandAgentRunner(f'"{sys.executable}" "{leaky_agent}"'),
        output_dir=tmp_path / "eval-out",
        profile="rapid",
        adapter="antigravity",
    )
    art_dir = Path(res.eval_run["trials"][0]["artifacts"]["transcript_path"]).parent
    for fname in ("transcript.txt", "raw_stdout.txt", "raw_stderr.txt"):
        txt = (art_dir / fname).read_text(encoding="utf-8")
        assert "live_eval_secret_token_xyz" not in txt
        assert "eval_secret_password_123" not in txt


def test_s5_atomic_write_preserves_existing_permissions_and_uses_umask_for_new_files(
    tmp_path: Path,
) -> None:
    if os.name == "nt":
        pytest.skip("POSIX file modes not applicable on Windows")

    existing = tmp_path / "existing.txt"
    existing.write_text("before\n", encoding="utf-8")
    existing.chmod(0o644)

    atomic_write_text(existing, "after\n")
    assert existing.read_text(encoding="utf-8") == "after\n"
    assert stat.S_IMODE(existing.stat().st_mode) == 0o644

    fresh = tmp_path / "fresh.txt"
    atomic_write_text(fresh, "hello\n")
    fresh_mode = stat.S_IMODE(fresh.stat().st_mode)
    assert fresh_mode & 0o111 == 0
    assert fresh_mode & 0o600 == 0o600


def test_install_upgrade_idempotency_and_byte_exact_removal(tmp_path: Path) -> None:
    repo = tmp_path / "user-proj"
    repo.mkdir()
    user_agents = "# Existing Project Rules\n\nKeep this file intact.\n"
    user_skills_json = json.dumps(
        {
            "inherits": [{"path": "/team/shared-skills.json"}],
            "entries": [{"path": "tools/custom-skills"}],
        },
        indent=2,
    ) + "\n"
    init_git_repo(
        repo,
        files={
            "AGENTS.md": user_agents,
            ".agents/skills.json": user_skills_json,
            "app.py": "def add(a, b):\n    return a + b\n",
        },
    )
    orig_agents_bytes = (repo / "AGENTS.md").read_bytes()
    orig_skills_bytes = (repo / ".agents" / "skills.json").read_bytes()

    # 1. Init + sync
    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0
    assert main(["doctor", "-C", str(repo)]) == 0

    # 2. Re-init & re-sync are byte-for-byte idempotent
    snap_proj = (repo / ".aek" / "project.yaml").read_bytes()
    snap_agents = (repo / "AGENTS.md").read_bytes()
    snap_skills = (repo / ".agents" / "skills.json").read_bytes()
    assert main(["init", "-C", str(repo)]) == 0
    assert main(["sync", "-C", str(repo)]) == 0
    assert (repo / ".aek" / "project.yaml").read_bytes() == snap_proj
    assert (repo / "AGENTS.md").read_bytes() == snap_agents
    assert (repo / ".agents" / "skills.json").read_bytes() == snap_skills

    # 3. Conflicting flags fail without overwriting
    assert main(["init", "-C", str(repo), "--profile", "regulated"]) == 1
    assert (repo / ".aek" / "project.yaml").read_bytes() == snap_proj

    # 4. Removal restores pre-existing files byte-for-byte
    assert main(["sync", "-C", str(repo), "--remove"]) == 0
    assert (repo / "AGENTS.md").read_bytes() == orig_agents_bytes
    assert (repo / ".agents" / "skills.json").read_bytes() == orig_skills_bytes
    assert not (repo / ".aek" / "skills").exists()


@pytest.mark.parametrize(("pattern", "path", "expected"), [
    (".aek/**", ".aek/improve/policy.yaml", True),
    (".aek/**", "aek/improve/policy.yaml", False),
    (".github/**", ".github/workflows/ci.yml", True),
    (".github/**", "github/workflows/ci.yml", False),
    (".env", "config/.env", True),
    (".env", "config/env", False),
    ("./src/**", "src/a.py", True),
    ("/src/*.py", "src/a.py", True),
    ("src/**", ".src/a.py", False),
])
def test_glob_keeps_leading_dot_names(pattern: str, path: str, expected: bool) -> None:
    """Pre-existing defect: leading dots were stripped from patterns (``.aek/**`` matched ``aek/``)."""
    assert posix_glob_match(path, pattern) is expected


def test_sensitive_dot_path_routes_as_sensitive() -> None:
    assert match_any_glob(".github/workflows/release.yml", [".github/**"], ignore_case=True)
    assert not match_any_glob("github/workflows/release.yml", [".github/**"], ignore_case=True)

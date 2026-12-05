"""Tests for Phase 5 eval fixture materializers, base-commit invariants, and brownfield adoption."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import run_git
from fixtures.brownfield_billing.build import materialize_brownfield_billing_fixture
from fixtures.py_ledger.build import materialize_py_ledger_fixture
from fixtures.ts_taskboard.build import materialize_ts_taskboard_fixture

from aek.adapters.base import (
    BEGIN_MARKER,
    END_MARKER,
    MAX_AGENTS_BLOCK_BYTES,
    render_agents_block,
)
from aek.cli import main
from aek.core.schemas import validate_against_schema
from aek.eval.grading import grade_workspace
from aek.eval.harness import setup_arm_workspace
from aek.eval.spec import load_fixture_spec
from aek.packs.engineering.config import load_project_config


@pytest.mark.parametrize(
    ("materializer", "expected_name", "expected_task_id"),
    [
        (materialize_py_ledger_fixture, "py-ledger", "multi-currency-ledger-report"),
        (materialize_ts_taskboard_fixture, "ts-taskboard", "dependency-graph-and-scheduling"),
        (materialize_brownfield_billing_fixture, "brownfield-billing", "fix-legacy-invoice-billing"),
    ],
)
def test_fixture_materialization_is_deterministic_and_base_commit_passes_regression_only(
    tmp_path: Path,
    materializer,
    expected_name: str,
    expected_task_id: str,
) -> None:
    m1 = materializer(tmp_path / "fx1")
    m2 = materializer(tmp_path / "fx2")

    spec1 = load_fixture_spec(m1)
    spec2 = load_fixture_spec(m2)

    assert spec1.fixture_name == expected_name
    assert spec1.base_commit == spec2.base_commit
    assert len(spec1.tasks) == 1
    assert spec1.tasks[0].task_id == expected_task_id

    head_sha = run_git(spec1.repo_path, "rev-parse", "HEAD").stdout.strip()
    assert spec1.base_commit == head_sha

    # At base_commit, regression tests must PASS and hidden acceptance tests must FAIL.
    wt = tmp_path / "grade-wt"
    run_git(spec1.repo_path, "worktree", "add", "--detach", str(wt), spec1.base_commit)
    try:
        res = grade_workspace(wt, spec1.tasks[0], "REAL")
        assert res.regression_status == "PASS", (
            f"Expected regression PASS on {expected_name}, got {res.regression_status}: "
            f"{res.regression_output}"
        )
        assert res.acceptance_status == "FAIL", (
            f"Expected hidden acceptance FAIL on {expected_name} at base_commit, got {res.acceptance_status}"
        )
    finally:
        run_git(spec1.repo_path, "worktree", "remove", "--force", str(wt))
        run_git(spec1.repo_path, "worktree", "prune")


def test_dry_run_eval_all_three_fixtures_and_five_arms_on_py_ledger(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ledger_manifest = materialize_py_ledger_fixture(tmp_path / "py-ledger")
    ts_manifest = materialize_ts_taskboard_fixture(tmp_path / "ts-taskboard")
    bf_manifest = materialize_brownfield_billing_fixture(tmp_path / "brownfield-billing")

    # py-ledger across all 5 arms (native, aek, 3 ablations)
    capsys.readouterr()
    rc = main(
        [
            "eval",
            "--fixture",
            str(ledger_manifest),
            "--dry-run",
            "--arm",
            "native",
            "--arm",
            "aek",
            "--arm",
            "ablation:no-routing",
            "--arm",
            "ablation:no-skills",
            "--arm",
            "ablation:no-gates",
            "--output",
            str(tmp_path / "out-ledger"),
            "--run-id",
            "dry-ledger-01",
            "--json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    validate_against_schema(payload["eval_run"], "eval-run")
    assert len(payload["eval_run"]["trials"]) == 5
    assert main(["eval", "--validate", str(tmp_path / "out-ledger" / "eval-run.json")]) == 0

    for name, manifest in (("ts", ts_manifest), ("bf", bf_manifest)):
        capsys.readouterr()
        out_dir = tmp_path / f"out-{name}"
        assert (
            main(
                [
                    "eval",
                    "--fixture",
                    str(manifest),
                    "--dry-run",
                    "--arm",
                    "native",
                    "--arm",
                    "aek",
                    "--output",
                    str(out_dir),
                    "--run-id",
                    f"dry-{name}-01",
                    "--json",
                ]
            )
            == 0
        )
        run_payload = json.loads(capsys.readouterr().out)
        validate_against_schema(run_payload["eval_run"], "eval-run")
        assert len(run_payload["eval_run"]["trials"]) == 2
        assert main(["eval", "--validate", str(out_dir / "eval-run.json")]) == 0
        spec = load_fixture_spec(manifest)
        wt_list = run_git(spec.repo_path, "worktree", "list", "--porcelain").stdout
        assert wt_list.count("worktree ") == 1


def test_brownfield_aek_init_preserves_existing_files_and_supports_clean_removal(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest = materialize_brownfield_billing_fixture(tmp_path / "bf")
    spec = load_fixture_spec(manifest)
    repo = spec.repo_path

    orig_agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    orig_skills_json = (repo / ".agents" / "skills.json").read_text(encoding="utf-8")
    orig_gitignore = (repo / ".gitignore").read_bytes()
    orig_setup = (repo / "setup.py").read_bytes()
    orig_readme = (repo / "README.md").read_bytes()
    orig_billing = (repo / "billing_legacy.py").read_bytes()
    orig_discounts = (repo / "discounts.py").read_bytes()
    orig_fmt = (repo / "invoice_fmt.py").read_bytes()

    assert main(["init", "-C", str(repo), "--profile", "rapid"]) == 0

    # Pre-existing legacy files untouched
    assert (repo / ".gitignore").read_bytes() == orig_gitignore
    assert (repo / "setup.py").read_bytes() == orig_setup
    assert (repo / "README.md").read_bytes() == orig_readme
    assert (repo / "billing_legacy.py").read_bytes() == orig_billing
    assert (repo / "discounts.py").read_bytes() == orig_discounts
    assert (repo / "invoice_fmt.py").read_bytes() == orig_fmt

    # AGENTS.md preserves legacy rules alongside bounded AEK block
    merged_agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert orig_agents in merged_agents
    assert BEGIN_MARKER in merged_agents and END_MARKER in merged_agents
    block = merged_agents[merged_agents.index(BEGIN_MARKER) : merged_agents.index(END_MARKER) + len(END_MARKER)]
    assert len(block.encode("utf-8")) <= MAX_AGENTS_BLOCK_BYTES

    # .agents/skills.json preserves legacy entry alongside .aek/skills
    skills_data = json.loads((repo / ".agents" / "skills.json").read_text(encoding="utf-8"))
    assert {"path": "ops/legacy-skills"} in skills_data["entries"]
    assert any(
        isinstance(e, dict) and e.get("path") == ".aek/skills"
        for e in skills_data["entries"]
    )

    # Auto-detected pytest check via setup.py + tests/
    cfg = load_project_config(repo)
    assert any(c["id"] == "pytest" and c["kind"] == "test" for c in cfg.checks)

    # Doctor passes
    capsys.readouterr()
    assert main(["doctor", "-C", str(repo), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["healthy"] is True

    # Re-running init is idempotent
    before_proj = (repo / ".aek" / "project.yaml").read_bytes()
    before_agents = (repo / "AGENTS.md").read_bytes()
    assert main(["init", "-C", str(repo)]) == 0
    assert (repo / ".aek" / "project.yaml").read_bytes() == before_proj
    assert (repo / "AGENTS.md").read_bytes() == before_agents

    # Clean removal restores user-owned AGENTS.md and .agents/skills.json
    assert main(["sync", "-C", str(repo), "--remove"]) == 0
    assert (repo / "AGENTS.md").read_text(encoding="utf-8").strip() == orig_agents.strip()
    restored_skills = json.loads((repo / ".agents" / "skills.json").read_text(encoding="utf-8"))
    assert restored_skills == json.loads(orig_skills_json)
    assert not (repo / ".aek" / "skills").exists()
    # Smoke tests still pass
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_smoke.py"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_fast_path_agents_block_preserves_budget_and_ablation_markers(tmp_path: Path) -> None:
    manifest = materialize_py_ledger_fixture(tmp_path / "fx")
    spec = load_fixture_spec(manifest)

    wt_aek = tmp_path / "wt-aek"
    run_git(spec.repo_path, "worktree", "add", "--detach", str(wt_aek), spec.base_commit)
    try:
        setup_arm_workspace(wt_aek, arm="aek", profile="rapid", adapter="antigravity")
        cfg = load_project_config(wt_aek)
        block = render_agents_block(cfg)
        assert len(block.encode("utf-8")) <= MAX_AGENTS_BLOCK_BYTES
        assert "- **Before editing:**" in block
        assert "- **Selected skills:**" in block
        assert "- **Verification rule (non-negotiable):**" in block
        assert "FAST" in block

        wt_nr = tmp_path / "wt-nr"
        wt_ns = tmp_path / "wt-ns"
        wt_ng = tmp_path / "wt-ng"
        for arm, wt in (
            ("ablation:no-routing", wt_nr),
            ("ablation:no-skills", wt_ns),
            ("ablation:no-gates", wt_ng),
        ):
            run_git(spec.repo_path, "worktree", "add", "--detach", str(wt), spec.base_commit)
            setup_arm_workspace(wt, arm=arm, profile="rapid", adapter="antigravity")

        assert "aek plan" not in (wt_nr / "AGENTS.md").read_text(encoding="utf-8")
        assert not (wt_ns / ".aek" / "skills").exists()
        assert "aek verify" not in (wt_ng / "AGENTS.md").read_text(encoding="utf-8")
    finally:
        for wt in (wt_aek, tmp_path / "wt-nr", tmp_path / "wt-ns", tmp_path / "wt-ng"):
            if wt.exists():
                run_git(spec.repo_path, "worktree", "remove", "--force", str(wt))
        run_git(spec.repo_path, "worktree", "prune")


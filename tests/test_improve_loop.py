"""Self-improvement loop: safety invariants and an end-to-end synthetic loop (no live agent)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import init_git_repo, run_git

from aek.cli import main
from aek.core.io import quote_command_arg
from aek.eval.spec import fixture_fingerprint, load_fixture_spec
from aek.improve import loop as improve_loop
from aek.improve.approval import ssh_keygen_path
from aek.improve.errors import ApprovalError, LoopError
from aek.improve.gitops import candidate_tree, commit_patch, git_ok, package_digest_at
from aek.improve.graduation import (
    effective_suite,
    graduation_candidates,
    record_graduations,
)
from aek.improve.heldout import (
    HELDOUT_WITHHELD,
    CriticVerdict,
    load_heldout_store,
    write_heldout_lock,
)
from aek.improve.intake import build_failure_bundle, file_sha256
from aek.improve.loop import (
    estimate_noise,
    evaluate_proposal,
    proposer_view,
    screen_proposal,
)
from aek.improve.memory import ImprovementMemory
from aek.improve.policy import ImprovePolicy
from aek.improve.proposal import check_paths, load_proposal, parse_unified_diff
from aek.improve.stats import pass_at_k, pass_hat_k

apply_proposal = partial(improve_loop.apply_proposal, allow_local=True)
decide = partial(improve_loop.decide, allow_local=True)
record_outcome = partial(improve_loop.record_outcome, allow_local=True)

SKILL = "src/aek/assets/skills/demo/SKILL.md"
HELDOUT_ID = "ho-secret-task-7"
HELDOUT_PROMPT = "Implement the zebra quantum ledger reconciliation with fiscal rollover semantics for marsupial invoices"
EVOLVE = ("e1", "e2", "e3", "e4", "e5", "e6")
REGRESSION = ("r1", "r2")


# ---------------------------------------------------------------- helpers

def _experiment(manifest: Path, **setup: Any) -> dict[str, Any]:
    """The ``experiment`` block the harness records for runs of ``manifest``."""
    fixture = load_fixture_spec(manifest)
    fingerprint = fixture_fingerprint(fixture)
    resolved = run_git(fixture.repo_path, "rev-parse", fixture.base_commit).stdout.strip()
    return {**fingerprint, "resolved_commit": resolved, "profile": "standard",
            "adapter": "antigravity", "tool_permissions": "default", **setup}


def _eval_run(run_id: str, outcomes: dict[str, list[bool]], *, model: str = "m-1",
              regression_fail: tuple[str, ...] = (), digest: str | None = None,
              experiment: dict[str, Any] | None = None) -> dict[str, Any]:
    trials = []
    fixture_name = experiment["fixture_name"] if experiment else "fx"
    for task_id, results in outcomes.items():
        for i, ok in enumerate(results, start=1):
            trials.append({
                "task_id": task_id, "fixture_name": fixture_name, "base_commit": experiment["base_commit"] if experiment else "abcdef1", "arm": "aek",
                "profile": experiment.get("profile", "standard") if experiment else "standard", "trial_index": i,
                "outcomes": {
                    "acceptance_status": "PASS" if ok else "FAIL",
                    "regression_status": "FAIL" if task_id in regression_fail else "NOT_APPLICABLE",
                    "first_pass_success": ok, "unsupported_claims": 0,
                },
                "metrics": {"wall_clock_seconds": 1.0, "human_interventions": 0, "files_changed": 1,
                            "lines_added": 1, "lines_deleted": 0},
                "runner": {"exit_code": 0, "timed_out": False, "error": None, "infra_error": False},
            })
    timestamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    run: dict[str, Any] = {
        "schema_version": "1.0", "run_id": run_id, "run_mode": "REAL",
        "started_at": timestamp, "completed_at": timestamp,
        "controls": {"agent_name": "fake", "model_id": model, "aek_version": "0.1.0",
                     "timeout_seconds": 60, "trials_per_arm": 3},
        "trials": trials,
    }
    if digest is not None:
        run["aek_source"] = {"package_digest": digest}
    if experiment is not None:
        run["experiment"] = experiment
        if fixture_name == "hfx":
            run["operator_only"] = True
    return run


def _write_run(dir_: Path, run: dict[str, Any]) -> Path:
    path = dir_ / f"{run['run_id']}.json"
    path.write_text(json.dumps(run), encoding="utf-8", newline="\n")
    return path


def _rate(tasks: tuple[str, ...], passes: int) -> dict[str, list[bool]]:
    return {t: [i < passes for i in range(3)] for t in tasks}


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.root.mkdir()
        skill_lines = "\n".join(f"Step {i}: do the thing carefully." for i in range(1, 21))
        init_git_repo(self.root, {SKILL: f"# Demo skill\n\n{skill_lines}\n", "src/aek/core/policy.py": "X = 1\n"})
        self.outside = tmp_path / "operator"
        self.store = self.outside / "heldout-store"
        self.store.mkdir(parents=True)
        (self.store / "ho1.yaml").write_text(
            yaml.safe_dump({"task_id": HELDOUT_ID, "prompt": HELDOUT_PROMPT, "acceptance_commands": ["pytest"]}),
            encoding="utf-8", newline="\n",
        )
        self.sigs = self.outside / "signatures"
        self.sigs.mkdir()
        verifier = self.outside / "verify_sig.py"
        verifier.write_text(
            "import json, pathlib, sys\n"
            "req = json.load(sys.stdin)\n"
            f"sig = pathlib.Path({str(self.sigs)!r}) / (req['artifact_set_sha256'] + '.sig')\n"
            "ok = sig.is_file() and sig.read_text(encoding='utf-8').strip() == req['approver_identity']\n"
            "print(json.dumps({'accepted': ok, 'artifact_set_sha256': req['artifact_set_sha256']}))\n",
            encoding="utf-8", newline="\n",
        )
        self.verifier_cmd = f"{quote_command_arg(sys.executable)} {quote_command_arg(str(verifier))}"
        self.set_policy(approval_verifier=self.verifier_cmd)
        self.fixture_commit = run_git(self.root, "rev-parse", "HEAD").stdout.strip()
        self.heldout_repo = self.outside / "heldout-repo"
        self.heldout_repo.mkdir()
        init_git_repo(self.heldout_repo, {"README": "evaluation fixture\n"})
        self.heldout_commit = run_git(self.heldout_repo, "rev-parse", "HEAD").stdout.strip()
        self.heldout_fixture = self.outside / "heldout-fixture" / "eval-fixture.yaml"
        self.heldout_fixture.parent.mkdir()
        self.heldout_fixture.write_text(yaml.safe_dump({
            "fixture_name": "hfx", "repo_path": str(self.heldout_repo), "base_commit": self.heldout_commit,
            "tasks": [{"task_id": HELDOUT_ID, "prompt": HELDOUT_PROMPT, "acceptance_command": "pytest"}],
        }), encoding="utf-8", newline="\n")
        self.heldout_exp = _experiment(self.heldout_fixture)
        write_heldout_lock(self.root, load_heldout_store(self.store, self.root, verify_lock=False),
                           self.heldout_exp["fixture_digest"])
        self.runs = self.outside / "runs"
        self.runs.mkdir()
        self.fixture = self.outside / "eval-fixture.yaml"
        self.write_fixture()
        self.base_digest = package_digest_at(self.root, "HEAD")
        self.cand_digest = package_digest_at(self.root, candidate_tree(self.root, self.skill_diff()).tree)

    def write_fixture(self, **task_fields: Any) -> None:
        self.fixture.write_text(yaml.safe_dump({
            "fixture_name": "fx", "repo_path": str(self.root), "base_commit": self.fixture_commit,
            "tasks": [{"task_id": t, "prompt": "do", "acceptance_command": "true", **task_fields} for t in EVOLVE]
            + [{"task_id": t, "prompt": "do", "acceptance_command": "true", "suite": "regression"} for t in REGRESSION],
        }), encoding="utf-8", newline="\n")
        self.visible_exp = _experiment(self.fixture)

    def set_policy(self, **kwargs: Any) -> None:
        path = self.root / ".aek/improve/policy.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(kwargs), encoding="utf-8", newline="\n")

    @property
    def heldout(self) -> Any:
        return load_heldout_store(self.store, self.root)

    def run(self, run_id: str, outcomes: dict[str, list[bool]], *, candidate: bool = False, **kw: Any) -> Path:
        kw.setdefault("digest", self.cand_digest if candidate else self.base_digest)
        kw.setdefault("experiment", self.heldout_exp if HELDOUT_ID in outcomes else self.visible_exp)
        return _write_run(self.runs, _eval_run(run_id, outcomes, **kw))

    def diff(self, rel: str, new_text: str) -> str:
        target = self.root / rel
        original = target.read_bytes() if target.exists() else None
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", rel], cwd=self.root, capture_output=True, check=False,
        ).returncode == 0
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new_text, encoding="utf-8", newline="\n")
        if not tracked:
            run_git(self.root, "add", "-N", rel)
        diff = git_ok(self.root, "diff", "--", rel, what="diff")
        if not tracked:
            run_git(self.root, "rm", "--cached", "-q", rel)
        if original is None:
            target.unlink()
        else:
            target.write_bytes(original)
        return diff

    def skill_diff(self) -> str:
        text = (self.root / SKILL).read_text(encoding="utf-8")
        return self.diff(SKILL, text.replace("Step 3: do the thing carefully.", "Step 3: run the tests first."))

    def proposal(self, pid: str, diff: str, *, delta: float = 0.3, root_cause: str | None = None,
                 kind: str = "modify", evidence: list[dict[str, str]] | None = None) -> Path:
        data = {
            "schema_version": "1.0", "proposal_id": pid, "target": "skill:demo", "kind": kind,
            "proposer": {"name": "stub-proposer", "model": "stub-1"},
            "root_cause_hypothesis": root_cause or "Agents skip running tests before claiming completion.",
            "predicted_effect": {"metric": "evolve_pass_rate", "delta": delta},
            "evidence": evidence or [{"eval_run_id": "evolve-base", "task_id": "e1", "excerpt": "tests not run"}],
            "diff": diff,
        }
        path = self.outside / f"{pid}.json"
        path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
        return path

    def noise(self) -> None:
        a = self.run("noise-a", _rate(EVOLVE, 1))
        b = self.run("noise-b", {**_rate(EVOLVE, 1), "e1": [True, True, False]})
        estimate_noise(self.root, [a, b], fixture_path=self.fixture)

    def suites(self, *, evolve_new: int = 3, regression_fail: tuple[str, ...] = (),
               heldout_new: bool = True, tag: str = "") -> dict[str, tuple[Path, Path]]:
        return {
            "evolve": (self.run(f"evolve-base{tag}", _rate(EVOLVE, 1)),
                       self.run(f"evolve-cand{tag}", _rate(EVOLVE, evolve_new), candidate=True)),
            "regression": (self.run(f"reg-base{tag}", _rate(REGRESSION, 3)),
                           self.run(f"reg-cand{tag}", _rate(REGRESSION, 3), regression_fail=regression_fail,
                                    candidate=True)),
            "heldout": (self.run(f"ho-base{tag}", {HELDOUT_ID: [True] * 3}),
                        self.run(f"ho-cand{tag}", {HELDOUT_ID: [heldout_new] * 3}, candidate=True)),
        }

    def intake(self, paths: list[Path]) -> dict[str, Any]:
        return build_failure_bundle(paths, arm="aek", heldout=self.heldout, repo_root=self.root,
                                    fixture_path=self.fixture)

    def sign(self, pid: str, approver: str = "owner") -> None:
        digest = improve_loop.signing_request(self.root, pid, approver=approver, decision="approve")["artifact_set_sha256"]
        (self.sigs / f"{digest}.sig").write_text(approver, encoding="utf-8", newline="\n")


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


def _bundle(env: Env) -> Path:
    bundle = env.intake([env.run("evolve-base", _rate(EVOLVE, 1))])
    path = env.outside / "bundle.json"
    path.write_text(json.dumps(bundle), encoding="utf-8", newline="\n")
    return path


# ---------------------------------------------------------------- invariants

@pytest.mark.parametrize("path", [
    "src/aek/core/policy.py", "src/aek/quality/gates.py", "src/aek/eval/grading.py",
    "src/aek/improve/approval.py", "src/aek/assets/schemas/evidence.schema.json", ".aek/improve/policy.yaml",
    ".aek/improve/memory.jsonl", "tests/test_x.md", "packs/x/held-out/t.md", "design-pack/config/allowed_signers",
    "src/aek/assets/skills/demo/grader.md", "src/aek/assets/skills/demo/helper.py", "README.md",
])
def test_protected_or_non_allowlisted_paths_rejected(env: Env, path: str) -> None:
    diff = env.diff(path, "changed\n")
    proposal = load_proposal(json.loads(env.proposal("p-path", diff).read_text(encoding="utf-8")))
    assert check_paths(proposal, ImprovePolicy())


def test_protected_proposal_is_rejected_and_recorded(env: Env) -> None:
    env.noise()
    diff = env.diff("src/aek/core/policy.py", "X = 2\n")
    result = screen_proposal(env.root, env.proposal("p-core", diff), heldout=env.heldout)
    assert not result["passed"]
    assert any("protected path" in r for r in result["reasons"])
    record = ImprovementMemory(env.root).latest_by_proposal()["p-core"]
    assert record["status"] == "rejected" and record["disposition"] == "remove"


def test_header_smuggled_inside_hunk_is_refused() -> None:
    smuggled = (
        "diff --git a/src/aek/assets/skills/demo/SKILL.md b/src/aek/assets/skills/demo/SKILL.md\n"
        "--- a/src/aek/assets/skills/demo/SKILL.md\n+++ b/src/aek/assets/skills/demo/SKILL.md\n"
        "@@ -1,1 +1,1 @@\n-a\n+b\n"
        "--- a/src/aek/core/policy.py\n+++ b/src/aek/core/policy.py\n@@ -1 +1 @@\n-X = 1\n+X = 2\n"
    )
    parsed = parse_unified_diff(smuggled)
    assert "src/aek/core/policy.py" in parsed.paths  # surfaced, so the allowlist rejects it
    with pytest.raises(ValueError):
        parse_unified_diff(smuggled.replace("@@ -1,1 +1,1 @@", "@@ -1,3 +1,3 @@"))


def test_heldout_leak_rejected_without_echoing_heldout_content(env: Env) -> None:
    env.noise()
    leak = f"Fails like the hidden one: {HELDOUT_PROMPT.lower()}"
    result = screen_proposal(env.root, env.proposal("p-leak", env.skill_diff(), root_cause=leak), heldout=env.heldout)
    assert not result["passed"]
    assert any("held-out content" in r for r in result["reasons"])
    by_id = screen_proposal(
        env.root, env.proposal("p-leak-id", env.skill_diff(), root_cause=f"Copy the {HELDOUT_ID} fixture approach."),
        heldout=env.heldout,
    )
    assert not by_id["passed"]
    for blob in (json.dumps(result), json.dumps(by_id)):
        assert "zebra" not in blob and HELDOUT_ID not in blob


def test_model_critic_can_veto_and_missing_store_fails_closed(env: Env) -> None:
    env.noise()

    class Critic:
        def assess(self, proposal_text: str, heldout_texts: Any) -> CriticVerdict:
            return CriticVerdict(leak=True, reason="paraphrase")

    from aek.improve.loop import screen_proposal as screen_fn
    vetoed = screen_fn(env.root, env.proposal("p-critic", env.skill_diff()), heldout=env.heldout, critic=Critic())
    assert vetoed["quarantined"] and any("held-out content" in r for r in vetoed["reasons"])
    no_store = screen_fn(env.root, env.proposal("p-nostore", env.skill_diff()), heldout=None)
    assert any("fail-closed" in r for r in no_store["reasons"])


def test_heldout_store_inside_repo_or_tampered_is_refused(env: Env) -> None:
    inside = env.root / "ho"
    inside.mkdir()
    (inside / "t.yaml").write_text("task_id: x\n", encoding="utf-8")
    with pytest.raises(ValueError, match=HELDOUT_WITHHELD.split(" (")[0]):
        load_heldout_store(inside, env.root)
    (env.store / "ho1.yaml").write_text("task_id: changed\n", encoding="utf-8")
    with pytest.raises(ValueError, match=HELDOUT_WITHHELD.split(" (")[0]):
        load_heldout_store(env.store, env.root)


def test_intake_refuses_runs_with_heldout_tasks(env: Env) -> None:
    run = env.run("mixed", {**_rate(EVOLVE, 1), HELDOUT_ID: [False] * 3})
    with pytest.raises(ValueError, match="held-out"):
        env.intake([run])


def test_claimed_effect_below_noise_floor_cannot_pass_screening(env: Env) -> None:
    env.noise()
    result = screen_proposal(env.root, env.proposal("p-tiny", env.skill_diff(), delta=0.01), heldout=env.heldout)
    assert not result["passed"]
    assert any("noise floor" in r for r in result["reasons"])


def test_no_noise_floor_fails_closed(env: Env) -> None:
    result = screen_proposal(env.root, env.proposal("p-nonoise", env.skill_diff()), heldout=env.heldout)
    assert any("noise floor not estimated" in r for r in result["reasons"])


def test_observed_effect_below_noise_floor_cannot_pass_evaluation(env: Env) -> None:
    env.noise()
    assert screen_proposal(env.root, env.proposal("p-flat", env.skill_diff()), heldout=env.heldout)["passed"]
    # Candidate gains only one trial on a single task: effect ~0.056 with a CI that includes 0.
    suites = env.suites()
    suites["evolve"] = (suites["evolve"][0], env.run("evolve-flat", {**_rate(EVOLVE, 1), "e2": [True, True, False]}, candidate=True))
    result = evaluate_proposal(env.root, "p-flat", suites, fixture_path=env.fixture, heldout=env.heldout)
    assert result["verdict"] == "below_noise_floor"
    with pytest.raises(LoopError):
        decide(env.root, "p-flat", approver="owner")


def test_regression_veto_beats_evolve_gain(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-veto", env.skill_diff()), heldout=env.heldout)
    result = evaluate_proposal(env.root, "p-veto", env.suites(regression_fail=("r2",)), fixture_path=env.fixture, heldout=env.heldout)
    assert result["observed_effect"]["effect"] > 0.5  # large evolve gain ...
    assert result["verdict"] == "vetoed"  # ... still vetoed
    assert result["suite_floors"]["regression"] is False


def test_heldout_floor_drop_vetoes(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-ho", env.skill_diff()), heldout=env.heldout)
    result = evaluate_proposal(env.root, "p-ho", env.suites(heldout_new=False), fixture_path=env.fixture, heldout=env.heldout)
    assert result["verdict"] == "vetoed" and result["suite_floors"]["heldout"] is False
    assert HELDOUT_ID not in json.dumps(result)


def test_controls_must_be_held_constant(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-ctl", env.skill_diff()), heldout=env.heldout)
    suites = env.suites()
    suites["evolve"] = (suites["evolve"][0], env.run("evolve-other-model", _rate(EVOLVE, 3), model="m-2", candidate=True))
    assert evaluate_proposal(env.root, "p-ctl", suites, fixture_path=env.fixture, heldout=env.heldout)["verdict"] == "not_run"


def test_apply_without_valid_signed_approval_is_refused(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-unsigned", env.skill_diff()), heldout=env.heldout)
    assert evaluate_proposal(env.root, "p-unsigned", env.suites(), fixture_path=env.fixture, heldout=env.heldout)["verdict"] == "eligible"
    with pytest.raises(ApprovalError):
        apply_proposal(env.root, "p-unsigned")  # never decided
    with pytest.raises(ApprovalError):
        decide(env.root, "p-unsigned", approver="owner")  # no owner signature exists
    env.sign("p-unsigned", approver="someone-else")
    with pytest.raises(ApprovalError):
        decide(env.root, "p-unsigned", approver="owner")  # signature by a different identity
    with pytest.raises(ApprovalError):
        apply_proposal(env.root, "p-unsigned")
    assert "Step 3: do the thing carefully." in (env.root / SKILL).read_text(encoding="utf-8")
    statuses = [r["status"] for r in ImprovementMemory(env.root).records() if r["proposal_id"] == "p-unsigned"]
    assert statuses == ["screened", "eligible", "refused", "refused"]
    env.sign("p-unsigned")  # the owner signs out of band; a verifier refusal is retryable
    decide(env.root, "p-unsigned", approver="owner")
    assert ImprovementMemory(env.root).latest_by_proposal()["p-unsigned"]["status"] == "approved"


def test_no_verifier_configured_refuses_and_tampered_evaluation_refuses_apply(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-tamper", env.skill_diff()), heldout=env.heldout)
    evaluate_proposal(env.root, "p-tamper", env.suites(), fixture_path=env.fixture, heldout=env.heldout)
    env.set_policy()
    with pytest.raises(ApprovalError, match="No approval verifier"):
        decide(env.root, "p-tamper", approver="owner")

    env2_pid = "p-tamper2"
    env.set_policy(approval_verifier=env.verifier_cmd)
    screen_proposal(env.root, env.proposal(env2_pid, env.skill_diff()), heldout=env.heldout)
    evaluate_proposal(env.root, env2_pid, env.suites(tag="-2"), fixture_path=env.fixture, heldout=env.heldout)
    env.sign(env2_pid)
    decide(env.root, env2_pid, approver="owner")
    evaluation = env.root / ".aek/improve/proposals" / env2_pid / "evaluation.json"
    evaluation.write_text(evaluation.read_text(encoding="utf-8").replace('"eligible"', '"eligible" '), encoding="utf-8")
    with pytest.raises(ApprovalError, match="changed after approval"):
        apply_proposal(env.root, env2_pid)


def test_memory_is_append_only_and_tamper_evident(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-mem", env.skill_diff(), delta=0.01), heldout=env.heldout)
    memory = ImprovementMemory(env.root)
    assert not hasattr(memory, "update") and not hasattr(memory, "delete")
    assert memory.records()[0]["status"] == "rejected"
    with pytest.raises(LoopError, match="never reused"):
        screen_proposal(env.root, env.proposal("p-mem", env.skill_diff()), heldout=env.heldout)
    text = memory.path.read_text(encoding="utf-8")
    memory.path.write_text(text.replace('"rejected"', '"screened"'), encoding="utf-8")
    with pytest.raises(ValueError, match="tampered"):
        memory.records()


def test_edit_budget_anneals_across_rounds(env: Env) -> None:
    policy = ImprovePolicy()
    budgets = [policy.budget_for_round(r) for r in (1, 2, 3, 4)]
    assert [b.max_files for b in budgets] == [3, 1, 1, 1]
    assert [b.max_changed_lines for b in budgets] == [120, 60, 30, 20]
    env.noise()
    env.set_policy(approval_verifier=env.verifier_cmd, base_max_changed_lines=3, min_max_changed_lines=1)
    first = screen_proposal(env.root, env.proposal("p-r1", env.skill_diff()), heldout=env.heldout)
    assert first["passed"] and first["budget"]["round"] == 1
    second = screen_proposal(env.root, env.proposal("p-r2", env.skill_diff()), heldout=env.heldout)
    assert second["budget"] == {"round": 2, "max_files": 1, "max_changed_lines": 1}
    assert any("edit budget exceeded" in r for r in second["reasons"])


def test_complexity_budget_and_evidence_citations(env: Env) -> None:
    env.noise()
    env.set_policy(approval_verifier=env.verifier_cmd, max_token_growth=5)
    text = (env.root / SKILL).read_text(encoding="utf-8")
    grow = env.diff(SKILL, text + "Extra guidance line that grows the skill by a fair number of tokens.\n")
    result = screen_proposal(
        env.root, env.proposal("p-big", grow, evidence=[{"eval_run_id": "nope", "task_id": "e1"}]),
        heldout=env.heldout, bundle_path=_bundle(env),
    )
    assert any("token growth" in r for r in result["reasons"])
    assert any("citation not found" in r for r in result["reasons"])


def test_pass_at_k_and_pass_hat_k_are_separate() -> None:
    assert pass_at_k(3, 1, 1) == pytest.approx(1 / 3)
    assert pass_at_k(3, 1, 3) == pytest.approx(1.0)
    assert pass_hat_k(3, 1, 3) == pytest.approx(0.0)
    assert pass_hat_k(3, 3, 3) == pytest.approx(1.0)


# ---------------------------------------------------------------- end-to-end

def test_end_to_end_good_proposal_flows_to_apply_and_memory(env: Env) -> None:
    bundle = _bundle(env)
    env.noise()
    screening = screen_proposal(env.root, env.proposal("p-good", env.skill_diff()), heldout=env.heldout,
                                bundle_path=bundle)
    assert screening["passed"], screening["reasons"]
    evaluation = evaluate_proposal(env.root, "p-good", env.suites(), fixture_path=env.fixture, heldout=env.heldout)
    assert evaluation["verdict"] == "eligible"
    assert evaluation["observed_effect"]["ci_low"] > evaluation["observed_effect"]["noise_floor"]
    assert set(evaluation["metrics"]["evolve"]["candidate"]["pass_hat_k"]) == {"1", "3"}
    env.sign("p-good")
    decide(env.root, "p-good", approver="owner")
    applied = apply_proposal(env.root, "p-good")
    assert "Step 3: run the tests first." in (env.root / SKILL).read_text(encoding="utf-8")
    assert run_git(env.root, "log", "-1", "--format=%H").stdout.strip() == applied["commit"]
    assert run_git(env.root, "show", "--name-only", "--format=", "HEAD").stdout.split() == [SKILL]

    outcome = record_outcome(env.root, "p-good", env.suites(tag="-post"), fixture_path=env.fixture, heldout=env.heldout)
    assert outcome["rollback"] is None
    records = [r for r in ImprovementMemory(env.root).records() if r["proposal_id"] == "p-good"]
    assert [r["status"] for r in records] == ["screened", "eligible", "approved", "applied", "confirmed"]
    final = records[-1]
    assert final["disposition"] == "retain" and final["commit"] == applied["commit"]
    assert final["approval_ref"]["approver"] == "owner"
    assert final["observed_effect"]["effect"] > final["predicted_effect"] > 0
    assert final["provenance"]["model_id"] == "m-1" and final["provenance"]["proposer_model"] == "stub-1"

    view = proposer_view(env.root, target="skill:demo", paths=[SKILL])
    assert view["next_budget"]["round"] == 1  # confirmed improvement resets annealing

    # Held-out content never appears in any proposer-visible artifact.
    visible = [bundle, *sorted((env.root / ".aek").rglob("*"))]
    blobs = [p.read_text(encoding="utf-8") for p in visible if p.is_file()] + [json.dumps(view)]
    for blob in blobs:
        assert HELDOUT_ID not in blob
        assert "zebra" not in blob.lower()


def test_post_apply_regression_surfaces_and_performs_rollback(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-rb", env.skill_diff()), heldout=env.heldout)
    evaluate_proposal(env.root, "p-rb", env.suites(), fixture_path=env.fixture, heldout=env.heldout)
    env.sign("p-rb")
    decide(env.root, "p-rb", approver="owner")
    commit = apply_proposal(env.root, "p-rb")["commit"]
    outcome = record_outcome(env.root, "p-rb", env.suites(regression_fail=("r1",), tag="-post"),
                             fixture_path=env.fixture, heldout=env.heldout, revert=True)
    assert outcome["rollback"] == f"git revert --no-edit {commit}"
    assert outcome["reverted_by"] and outcome["reverted_by"] != commit
    assert "Step 3: do the thing carefully." in (env.root / SKILL).read_text(encoding="utf-8")
    memory = ImprovementMemory(env.root)
    assert memory.latest_by_proposal()["p-rb"]["status"] == "regressed"
    assert [r["proposal_id"] for r in memory.removal_candidates()] == ["p-rb"]


def test_cli_screen_and_memory(env: Env, capsys: pytest.CaptureFixture[str]) -> None:
    run_a = env.run("cli-noise-a", _rate(EVOLVE, 1))
    run_b = env.run("cli-noise-b", _rate(EVOLVE, 2))
    assert main(["improve", "noise", "-C", str(env.root), "--run", str(run_a), "--run", str(run_b),
                 "--fixture", str(env.fixture)]) == 0
    diff = env.diff("src/aek/core/policy.py", "X = 3\n")
    code = main(["improve", "screen", "-C", str(env.root), str(env.proposal("p-cli", diff)),
                 "--heldout-dir", str(env.store)])
    assert code == 3
    capsys.readouterr()
    assert main(["improve", "memory", "-C", str(env.root), "--target", "skill:demo"]) == 0
    view = json.loads(capsys.readouterr().out)
    assert view["memory"][0]["status"] == "rejected"
    assert main(["improve", "apply", "-C", str(env.root), "p-cli"]) == 4


# ---------------------------------------------------------------- graduation

def _graduation_runs(env: Env, manifest: Path, outcomes: dict[str, list[bool]], n: int = 3,
                     **kw: Any) -> list[tuple[dict[str, Any], str]]:
    """Admissible graduation evidence: distinct REAL runs of HEAD on ``manifest``'s exact inputs."""
    kw.setdefault("digest", env.base_digest)
    kw.setdefault("experiment", _experiment(manifest))
    out = []
    for i in range(n):
        path = _write_run(env.runs, _eval_run(f"grad-{manifest.stem}-{i}", outcomes, **kw))
        out.append((json.loads(path.read_text(encoding="utf-8")), file_sha256(path)))
    return out


def _ledger_entry(env: Env, task_id: str) -> dict[str, Any]:
    return {"fixture": "fx", "task_id": task_id, "base_commit": env.fixture_commit, "resolved_commit": env.fixture_commit,
            "definition_sha256": env.visible_exp["tasks"][task_id]["definition_sha256"], "runs": 3}


def test_capability_tasks_graduate_to_regression(env: Env) -> None:
    manifest = env.outside / "eval-fixture.yaml"
    manifest.write_text(yaml.safe_dump({
        "fixture_name": "fx", "repo_path": str(env.root), "base_commit": env.fixture_commit,
        "tasks": [
            {"task_id": "e1", "prompt": "do", "acceptance_command": "true", "counterpart": "e1-not"},
            {"task_id": "e1-not", "prompt": "don't", "acceptance_command": "true", "polarity": "should-not"},
            {"task_id": "e2", "prompt": "do", "acceptance_command": "true"},
            {"task_id": "r1", "prompt": "do", "acceptance_command": "true", "suite": "regression"},
        ],
    }), encoding="utf-8", newline="\n")
    fixture = load_fixture_spec(manifest)
    assert [t.suite for t in fixture.tasks] == ["capability", "capability", "capability", "regression"]
    runs = _graduation_runs(env, manifest, {"e1": [True] * 3, "e1-not": [True, False, True],
                                            "e2": [True, False, True], "r1": [True] * 3})
    cands = graduation_candidates(env.root, fixture, runs, arm="aek", min_runs=3)
    assert [c["task_id"] for c in cands] == ["e1"]
    assert graduation_candidates(env.root, fixture, runs[:2], arm="aek", min_runs=3) == []
    record_graduations(env.root, cands, fixture=fixture)
    assert effective_suite(env.root, fixture_fingerprint(fixture), "e1", "capability") == "regression"
    assert graduation_candidates(env.root, fixture, runs, arm="aek", min_runs=3) == []

    bad = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    bad["tasks"][1]["polarity"] = "should"
    manifest.write_text(yaml.safe_dump(bad), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="opposite polarity"):
        load_fixture_spec(manifest)


def test_package_surface_is_narrow_and_judge_is_deferred() -> None:
    import aek.improve
    from aek.improve import gates

    assert not hasattr(gates, "blind_compare")  # unintegrated judge deferred (N1)
    with pytest.raises(AttributeError):
        aek.improve.evaluate  # noqa: B018 - no lazy convenience re-exports


# ---------------------------------------------------------------- content boundary (B3)

@pytest.mark.parametrize("allow", [["**"], ["**/*.sh", "README.md"]])
def test_operator_allowlist_intersects_fixed_content_policy(allow: list[str]) -> None:
    widened = ImprovePolicy(allow_globs=tuple(allow))
    for path in ("README.md", "docs/guide.md", "src/aek/packs/engineering/templates/run.sh",
                 "src/aek/assets/skills/demo/run.sh", "src/aek/assets/prompts/x.json"):
        assert not widened.is_allowed(path), path
    assert ImprovePolicy().is_allowed("src/aek/packs/engineering/templates/plan.md")
    assert not ImprovePolicy().is_allowed("src/aek/packs/engineering/templates/hook.sh")


@pytest.mark.parametrize("header", [
    "old mode 100644\nnew mode 100755\n",
    "new file mode 100755\n",
    "new file mode 120000\n",
    "index 1234567..89abcde 120000\n",
    "copy from src/aek/assets/skills/demo/SKILL.md\ncopy to src/aek/assets/skills/demo/B.md\n",
])
def test_mode_type_and_copy_headers_are_refused(header: str) -> None:
    diff = f"diff --git a/{SKILL} b/{SKILL}\n{header}"
    with pytest.raises(ValueError):
        parse_unified_diff(diff)


def test_linked_parent_is_refused_by_the_git_change_set_check(env: Env) -> None:
    env.noise()
    link = env.root / "src/aek/assets/skills/evil"
    target = env.root / "src/aek/core"
    if os.name == "nt":
        # Junctions exercise the directory redirect without requiring symlink privileges.
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)
    diff = (
        "diff --git a/src/aek/assets/skills/evil/x.md b/src/aek/assets/skills/evil/x.md\n"
        "new file mode 100644\nindex 0000000..2e65efe\n--- /dev/null\n+++ b/src/aek/assets/skills/evil/x.md\n"
        "@@ -0,0 +1 @@\n+a\n"
    )
    result = screen_proposal(env.root, env.proposal("p-symlink", diff), heldout=env.heldout)
    assert not result["passed"]
    assert any("symbolic link" in r for r in result["reasons"])
    assert not (env.root / "src/aek/core/x.md").exists()


def test_git_reported_mode_is_checked_even_without_mode_headers(env: Env) -> None:
    env.noise()
    run_git(env.root, "config", "core.filemode", "false")
    run_git(env.root, "update-index", "--chmod=+x", SKILL)
    run_git(env.root, "commit", "-q", "-m", "exec skill")
    diff = "".join(
        line + "\n" for line in env.skill_diff().splitlines() if not line.startswith(("index ", "old mode", "new mode"))
    )
    result = screen_proposal(env.root, env.proposal("p-exec", diff), heldout=env.heldout)
    assert any("regular non-executable" in r for r in result["reasons"])


# ---------------------------------------------------------------- held-out quarantine (B2)

def _repo_blobs(env: Env) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((env.root / ".aek").rglob("*")) if p.is_file())


def test_leaking_payload_is_quarantined_not_persisted_or_returned(env: Env) -> None:
    env.noise()
    quarantine = env.outside / "quarantine"
    leak_id = "p-leak-quarantine"
    path = env.proposal(leak_id, env.skill_diff(), root_cause=f"Hidden task: {HELDOUT_PROMPT}")
    result = screen_proposal(env.root, path, heldout=env.heldout, quarantine_dir=quarantine)
    assert result["quarantined"] and not result["passed"]
    assert set(result) == {"passed", "reasons", "quarantined", "proposal_id"}
    assert not (env.root / ".aek/improve/proposals" / leak_id).exists()
    blobs = _repo_blobs(env) + json.dumps(result) + json.dumps(proposer_view(env.root))
    assert "zebra" not in blobs.lower() and leak_id not in blobs and "signal" not in blobs
    stub = ImprovementMemory(env.root).records()[-1]
    assert stub["proposal_id"].startswith("quarantined-") and stub["files"] == [] and stub["root_cause"] == ""
    kept = list(quarantine.glob("*.json"))
    assert len(kept) == 1 and "zebra" in kept[0].read_text(encoding="utf-8")
    with pytest.raises(ValueError, match=HELDOUT_WITHHELD.split(" (")[0]):
        screen_proposal(env.root, env.proposal("p-leak-q2", env.skill_diff(), root_cause=HELDOUT_PROMPT),
                        heldout=env.heldout, quarantine_dir=env.root / "q")


def test_intake_withholds_excerpts_with_heldout_content(env: Env) -> None:
    run = _eval_run("evolve-tx", _rate(EVOLVE, 1), digest=env.base_digest, experiment=env.visible_exp)
    transcript = env.runs / "tx.txt"
    transcript.write_text(f"agent thought about {HELDOUT_PROMPT}\n", encoding="utf-8")
    clean = env.runs / "clean.txt"
    clean.write_text("agent skipped the tests\n", encoding="utf-8")
    run["trials"][1]["artifacts"] = {"transcript_path": transcript.name}  # trial 1 of each task passes
    run["trials"][2]["artifacts"] = {"transcript_path": clean.name}
    bundle = env.intake([_write_run(env.runs, run)])
    excerpts = [f["excerpt"] for f in bundle["failures"][:2]]
    assert excerpts == [None, "agent skipped the tests\n"]


def test_loader_errors_do_not_echo_operator_files_or_content(env: Env) -> None:
    (env.store / "broken.yaml").write_text(f"task_id: [unclosed {HELDOUT_PROMPT}\n", encoding="utf-8")
    with pytest.raises(ValueError) as info:
        load_heldout_store(env.store, env.root, verify_lock=False)
    assert "broken" not in str(info.value) and "zebra" not in str(info.value)
    (env.store / "broken.yaml").unlink()
    env.noise()
    screen_proposal(env.root, env.proposal("p-load", env.skill_diff()), heldout=env.heldout)
    suites = env.suites()
    bad = env.runs / "ho-secret-run.json"
    bad.write_text(json.dumps({"run_id": HELDOUT_ID, "note": HELDOUT_PROMPT}), encoding="utf-8")
    suites["heldout"] = (suites["heldout"][0], bad)
    result = evaluate_proposal(env.root, "p-load", suites, fixture_path=env.fixture, heldout=env.heldout)
    assert result["verdict"] == "not_run" and result["reasons"] == [HELDOUT_WITHHELD]
    assert "ho-secret" not in json.dumps(result) and "zebra" not in json.dumps(result)


def test_evaluation_publishes_no_aggregate_rate(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-agg", env.skill_diff()), heldout=env.heldout)
    result = evaluate_proposal(env.root, "p-agg", env.suites(), fixture_path=env.fixture, heldout=env.heldout)
    assert result["verdict"] == "eligible"
    assert "aggregate_geometric_mean" not in result and "heldout" not in result["metrics"]
    assert set(result["suite_floors"]) == {"regression", "evolve", "heldout"}


# ---------------------------------------------------------------- evaluation binding (B1, M1, M3, M6)

def _screened(env: Env, pid: str) -> None:
    env.noise()
    assert screen_proposal(env.root, env.proposal(pid, env.skill_diff()), heldout=env.heldout)["passed"]


def _evaluate(env: Env, pid: str, suites: dict[str, tuple[Path, Path]]) -> dict[str, Any]:
    return evaluate_proposal(env.root, pid, suites, fixture_path=env.fixture, heldout=env.heldout)


def test_git_tree_digest_matches_on_disk_package_digest(env: Env) -> None:
    from aek.eval.source import package_digest

    assert package_digest(env.root / "src/aek") == env.base_digest != env.cand_digest


def test_candidate_runs_must_execute_the_candidate_tree(env: Env) -> None:
    _screened(env, "p-bind")
    suites = env.suites()
    suites["evolve"] = (suites["evolve"][0], env.run("evolve-unchanged", _rate(EVOLVE, 3)))  # baseline source
    result = _evaluate(env, "p-bind", suites)
    assert result["verdict"] == "not_run"
    assert any("did not execute the candidate AEK source" in r for r in result["reasons"])
    assert ImprovementMemory(env.root).latest_by_proposal()["p-bind"]["status"] == "not_run"
    ok = _evaluate(env, "p-bind", env.suites(tag="-2"))  # retry with properly bound runs
    assert ok["verdict"] == "eligible"
    manifest = ok["manifest"]
    assert manifest["baseline"]["package_digest"] == env.base_digest
    assert manifest["candidate"]["package_digest"] == env.cand_digest
    assert manifest["inventory"]["evolve"] == list(EVOLVE) and "heldout_tasks" not in manifest["inventory"]
    assert set(manifest["runs"]) == {"evolve", "regression", "heldout"}


@pytest.mark.parametrize("mutate", ["drop_task", "dup_trial", "other_fixture", "unknown_task"])
def test_incomplete_or_foreign_inventory_is_not_evidence(env: Env, mutate: str) -> None:
    _screened(env, "p-inv")
    run = _eval_run("evolve-cand-x", _rate(EVOLVE, 3), digest=env.cand_digest)
    if mutate == "drop_task":
        run["trials"] = [t for t in run["trials"] if t["task_id"] != "e6"]
    elif mutate == "dup_trial":
        run["trials"][1]["trial_index"] = 1
    elif mutate == "other_fixture":
        run["trials"][0]["base_commit"] = "1234567"
    else:
        run["trials"][0]["task_id"] = "zz-unknown"
    suites = env.suites()
    suites["evolve"] = (suites["evolve"][0], _write_run(env.runs, run))
    result = _evaluate(env, "p-inv", suites)
    assert result["verdict"] == "not_run", mutate


@pytest.mark.parametrize("mutate", ["regression_not_run", "infra_error", "dry_run", "no_source"])
def test_incomplete_or_non_real_trials_never_count(env: Env, mutate: str) -> None:
    _screened(env, "p-m1")
    run = _eval_run("reg-cand-x", _rate(REGRESSION, 3), digest=env.cand_digest)
    if mutate == "regression_not_run":
        run["trials"][0]["outcomes"]["regression_status"] = "NOT_RUN"
    elif mutate == "infra_error":
        run["trials"][0]["runner"]["infra_error"] = True
    elif mutate == "dry_run":
        run["run_mode"] = "DRY_RUN"
    else:
        del run["aek_source"]
    suites = env.suites()
    suites["regression"] = (suites["regression"][0], _write_run(env.runs, run))
    assert _evaluate(env, "p-m1", suites)["verdict"] == "not_run", mutate


def test_regression_not_run_is_never_a_passing_trial() -> None:
    from aek.improve.stats import task_outcomes

    run = _eval_run("r", {"r1": [True]})
    run["trials"][0]["outcomes"]["regression_status"] = "NOT_RUN"
    assert task_outcomes(run, "aek") == {"r1": [False]}


def test_noise_repeats_are_validated(env: Env) -> None:
    a = env.run("n-a", _rate(EVOLVE, 1))
    with pytest.raises(LoopError, match="distinct"):
        estimate_noise(env.root, [a, a], fixture_path=env.fixture)
    other_snapshot = env.run("n-b", _rate(EVOLVE, 1), candidate=True)
    with pytest.raises(LoopError, match="unchanged AEK source"):
        estimate_noise(env.root, [a, other_snapshot], fixture_path=env.fixture)
    partial = env.run("n-c", {t: [True] * 3 for t in EVOLVE[:-1]})
    with pytest.raises(LoopError, match="inventory incomplete"):
        estimate_noise(env.root, [a, partial], fixture_path=env.fixture)
    other_model = env.run("n-d", _rate(EVOLVE, 1), model="m-9")
    with pytest.raises(LoopError, match="held-constant"):
        estimate_noise(env.root, [a, other_model], fixture_path=env.fixture)


def test_stored_noise_floor_provenance_is_rechecked(env: Env) -> None:
    env.noise()
    noise_path = env.root / ".aek/improve/noise-floor.json"
    data = json.loads(noise_path.read_text(encoding="utf-8"))
    noise_path.write_text(json.dumps({**data, "arm": "native"}), encoding="utf-8")
    result = screen_proposal(env.root, env.proposal("p-n1", env.skill_diff()), heldout=env.heldout)
    assert any("another arm" in r for r in result["reasons"])
    noise_path.write_text(json.dumps({**data, "noise_floor": 0.0}), encoding="utf-8")  # below policy minimum
    result = screen_proposal(env.root, env.proposal("p-n2", env.skill_diff()), heldout=env.heldout)
    assert any("malformed" in r for r in result["reasons"])
    noise_path.write_text(json.dumps({**data, "package_digest": "0" * 64}), encoding="utf-8")
    result = screen_proposal(env.root, env.proposal("p-n3", env.skill_diff()), heldout=env.heldout)
    assert any("different AEK source" in r for r in result["reasons"])


def test_graduated_tasks_are_required_in_the_regression_suite(env: Env) -> None:
    _screened(env, "p-grad")
    record_graduations(env.root, [_ledger_entry(env, "e1")], fixture=load_fixture_spec(env.fixture))
    result = _evaluate(env, "p-grad", env.suites())  # regression runs lack the graduated e1
    assert result["verdict"] == "not_run"
    assert any(r.startswith("baseline regression: task inventory incomplete") for r in result["reasons"])
    full_base = env.run("full-base", {**_rate(EVOLVE, 1), **_rate(REGRESSION, 3), "e1": [True] * 3})
    full_cand = env.run("full-cand", {**_rate(EVOLVE, 3), **_rate(REGRESSION, 3)}, candidate=True)
    suites = {**env.suites(tag="-g"), "evolve": (full_base, full_cand), "regression": (full_base, full_cand)}
    graded = _evaluate(env, "p-grad", suites)
    assert graded["verdict"] == "eligible", graded["reasons"]
    assert "e1" in graded["manifest"]["inventory"]["regression"] and "e1" not in graded["manifest"]["inventory"]["evolve"]


def test_apply_rechecks_the_evaluated_tree(env: Env) -> None:
    _screened(env, "p-tree")
    assert _evaluate(env, "p-tree", env.suites())["verdict"] == "eligible"
    env.sign("p-tree")
    decide(env.root, "p-tree", approver="owner")
    other = "src/aek/assets/skills/other/SKILL.md"
    (env.root / other).parent.mkdir(parents=True)
    (env.root / other).write_text("# other\n", encoding="utf-8")
    run_git(env.root, "add", other)
    run_git(env.root, "commit", "-q", "-m", "unrelated package change after evaluation")
    with pytest.raises(LoopError, match="does not match the evaluated"):
        apply_proposal(env.root, "p-tree")
    assert "Step 3: do the thing carefully." in (env.root / SKILL).read_text(encoding="utf-8")


# ---------------------------------------------------------------- approval protocol (M2)

def _eligible(env: Env, pid: str) -> None:
    _screened(env, pid)
    assert _evaluate(env, pid, env.suites(tag=f"-{pid}"))["verdict"] == "eligible"


def _verifier(env: Env, name: str, body: str) -> str:
    script = env.outside / f"{name}.py"
    script.write_text("import json, sys\nreq = json.load(sys.stdin)\n" + body, encoding="utf-8", newline="\n")
    return f"{quote_command_arg(sys.executable)} {quote_command_arg(str(script))}"


@pytest.mark.parametrize("body", [
    "print(json.dumps({'accepted': True}))\n",  # no digest binding
    "print(json.dumps({'accepted': True, 'artifact_set_sha256': '0' * 64}))\n",
    "print(json.dumps({'accepted': True, 'request': {**req, 'approver_identity': 'mallory'}}))\n",
    "print(json.dumps({'accepted': True, 'artifact_set_sha256': req['artifact_set_sha256'], 'decision': 'reject'}))\n",
])
def test_verifier_response_must_bind_digest_identity_and_decision(env: Env, body: str) -> None:
    _eligible(env, "p-proto")
    env.set_policy(approval_verifier=_verifier(env, "loose", body))
    with pytest.raises(ApprovalError):
        decide(env.root, "p-proto", approver="owner")
    env.set_policy(approval_verifier=_verifier(env, "echo", "print(json.dumps({'accepted': True, 'request': req}))\n"))
    assert decide(env.root, "p-proto", approver="owner")["decision"] == "approve"  # echoed request binds


def test_apply_checks_decision_file_against_recorded_affirmative_approval(env: Env) -> None:
    _eligible(env, "p-dec")
    env.sign("p-dec")
    decide(env.root, "p-dec", approver="owner")
    decision = env.root / ".aek/improve/proposals/p-dec/decision.json"
    original = decision.read_text(encoding="utf-8")
    decision.write_text(original.replace('"approver": "owner"', '"approver": "mallory"'), encoding="utf-8")
    with pytest.raises(ApprovalError, match="disagrees with the recorded approval"):
        apply_proposal(env.root, "p-dec")
    decision.write_text(original, encoding="utf-8")
    assert apply_proposal(env.root, "p-dec")["commit"]


SSH_NAMESPACE = "aek-improve"
SSH_VERIFIER = """
import pathlib, subprocess
sig = pathlib.Path(SIGS) / (req['artifact_set_sha256'] + '.sig')
ok = sig.is_file() and subprocess.run(
    ['ssh-keygen', '-Y', 'verify', '-f', SIGNERS, '-I', req['approver_identity'], '-n', NAMESPACE, '-s', str(sig)],
    input=req['artifact_set_sha256'].encode(), capture_output=True,
).returncode == 0
print(json.dumps({'accepted': ok, 'artifact_set_sha256': req['artifact_set_sha256'],
                  'approver_identity': req['approver_identity'], 'decision': req['decision']}))
"""


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen not available")
def test_real_ssh_signature_verifier_end_to_end(env: Env) -> None:
    keys = env.outside / "keys"
    keys.mkdir()
    for name in ("owner", "attacker"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(keys / name)], check=True)
    signers = keys / "allowed_signers"
    pub = (keys / "owner.pub").read_text(encoding="utf-8").strip()
    signers.write_text(f'owner namespaces="{SSH_NAMESPACE}" {pub}\n', encoding="utf-8")
    body = f"SIGS = {str(env.sigs)!r}\nSIGNERS = {str(signers)!r}\nNAMESPACE = {SSH_NAMESPACE!r}\n" + SSH_VERIFIER
    _eligible(env, "p-ssh")
    env.set_policy(approval_verifier=_verifier(env, "ssh_verify", body))
    digest = improve_loop.signing_request(
        env.root, "p-ssh", approver="owner", decision="approve",
    )["artifact_set_sha256"]

    def sign(key: str) -> None:
        message = env.outside / "digest.txt"
        message.write_text(digest, encoding="utf-8")
        subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(keys / key), "-n", SSH_NAMESPACE, str(message)],
                       check=True, capture_output=True)
        (env.outside / "digest.txt.sig").replace(env.sigs / f"{digest}.sig")

    sign("attacker")  # signature by a key that is not the owner's
    with pytest.raises(ApprovalError):
        decide(env.root, "p-ssh", approver="owner")
    sign("owner")
    assert decide(env.root, "p-ssh", approver="owner")["acceptance"]["accepted"] is True
    signers.write_text("", encoding="utf-8")  # owner key revoked after the decision
    with pytest.raises(ApprovalError):
        apply_proposal(env.root, "p-ssh")
    signers.write_text(f'owner namespaces="{SSH_NAMESPACE}" {pub}\n', encoding="utf-8")
    assert apply_proposal(env.root, "p-ssh")["commit"]


# ---------------------------------------------------------------- annealing, pruning, memory (M3, M4)

def test_annealing_key_is_the_edited_component_not_the_target_label(env: Env) -> None:
    env.noise()
    screen_proposal(env.root, env.proposal("p-label-a", env.skill_diff()), heldout=env.heldout)
    data = json.loads(env.proposal("p-label-b", env.skill_diff()).read_text(encoding="utf-8"))
    data["target"] = "skill:renamed-to-dodge-annealing"
    relabeled = env.outside / "relabeled.json"
    relabeled.write_text(json.dumps(data), encoding="utf-8")
    assert screen_proposal(env.root, relabeled, heldout=env.heldout)["budget"]["round"] == 2
    assert proposer_view(env.root, paths=[SKILL])["next_budget"]["round"] == 3
    assert proposer_view(env.root, paths=["src/aek/assets/skills/other/SKILL.md"])["next_budget"]["round"] == 1


def test_outcome_below_noise_floor_does_not_reset_annealing(env: Env) -> None:
    _eligible(env, "p-flat-out")
    env.sign("p-flat-out")
    decide(env.root, "p-flat-out", approver="owner")
    apply_proposal(env.root, "p-flat-out")
    post = env.suites(tag="-post")
    post["evolve"] = (post["evolve"][0], env.run("evolve-post-flat", _rate(EVOLVE, 1), candidate=True))
    outcome = record_outcome(env.root, "p-flat-out", post, fixture_path=env.fixture, heldout=env.heldout)
    assert outcome["verdict"] == "below_noise_floor"
    last = ImprovementMemory(env.root).latest_by_proposal()["p-flat-out"]
    assert (last["status"], last["disposition"]) == ("confirmed", "revise")
    assert proposer_view(env.root, paths=[SKILL])["next_budget"]["round"] == 2  # no retained gain: no reset


def test_removal_exception_only_for_actual_pruning(env: Env) -> None:
    reworded = load_proposal(json.loads(env.proposal("p-rm", env.skill_diff(), kind="remove").read_text(encoding="utf-8")))
    assert any("only delete" in r for r in check_paths(reworded, ImprovePolicy()))
    text = (env.root / SKILL).read_text(encoding="utf-8")
    pruned_diff = env.diff(SKILL, text.replace("Step 3: do the thing carefully.\n", ""))
    pruned = load_proposal(json.loads(env.proposal("p-rm2", pruned_diff, kind="remove").read_text(encoding="utf-8")))
    assert check_paths(pruned, ImprovePolicy()) == []


def test_git_patch_round_trips_literal_crlf_blob(env: Env) -> None:
    rel = "src/aek/assets/skills/demo/windows.md"
    target = env.root / rel
    run_git(env.root, "config", "core.autocrlf", "false")
    original = b"keep\r\ndelete\r\nkeep too\r\n"
    target.write_bytes(original)
    run_git(env.root, "add", "--", rel)
    run_git(env.root, "commit", "-qm", "track CRLF content")
    base = run_git(env.root, "rev-parse", "HEAD").stdout.strip()
    # Produce a Git diff from a native checkout that stores CRLF literally.
    # The helper must restore the original bytes before apply.
    patch = env.diff(rel, "keep\r\nkeep too\r\n")
    assert target.read_bytes() == original
    assert "-delete\r\n" in patch
    assert run_git(env.root, "status", "--porcelain", "--", rel).stdout == ""

    change = candidate_tree(env.root, patch)
    assert change.paths == (rel,)
    commit_patch(env.root, patch, change.paths, message="prune CRLF file", expected_tree=change.tree)
    assert target.read_bytes() == b"keep\r\nkeep too\r\n"
    commit_patch(env.root, patch, change.paths, message="restore CRLF file", expected_tree=base, reverse=True)
    assert target.read_bytes() == original
    assert run_git(env.root, "diff", base, "--", rel).stdout == ""


def test_concurrent_appenders_never_share_a_predecessor(env: Env) -> None:
    script = (
        "import sys\nfrom pathlib import Path\nfrom aek.improve.memory import ImprovementMemory\n"
        "mem = ImprovementMemory(Path(sys.argv[1]))\n"
        "for i in range(8):\n"
        "    mem.append({'proposal_id': f'p-{sys.argv[2]}-{i}', 'target': 't', 'kind': 'modify', 'root_cause': '',"
        " 'diff_sha256': '0' * 64, 'files': [], 'predicted_effect': 0.0, 'observed_effect': None,"
        " 'approval_ref': None, 'commit': None, 'post_apply_outcome': None, 'event': 'screened',"
        " 'status': 'rejected', 'disposition': 'remove', 'reasons': [],"
        " 'provenance': {'aek_version': 'x'}})\n"
    )
    src = str(Path(__file__).resolve().parents[1] / "src")
    procs = [subprocess.Popen([sys.executable, "-c", script, str(env.root), str(n)], env={**__import__("os").environ,
             "PYTHONPATH": src}) for n in range(4)]
    assert all(p.wait(timeout=60) == 0 for p in procs)
    records = ImprovementMemory(env.root).records()  # verifies chain + head
    assert [r["seq"] for r in records] == list(range(1, 33))
    assert len({r["prev_hash"] for r in records}) == 32


def test_tail_truncation_is_detected(env: Env) -> None:
    env.noise()
    for pid in ("p-t1", "p-t2"):
        screen_proposal(env.root, env.proposal(pid, env.skill_diff(), delta=0.01), heldout=env.heldout)
    memory = ImprovementMemory(env.root)
    lines = memory.path.read_text(encoding="utf-8").splitlines(keepends=True)
    memory.path.write_text("".join(lines[:-1]), encoding="utf-8")
    with pytest.raises(ValueError, match="truncated"):
        memory.records()
    memory.path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="truncated"):
        memory.records()


def test_malformed_submission_is_recorded_without_its_content(env: Env) -> None:
    bad = env.outside / "bad.json"
    bad.write_text('{"proposal_id": "p-bad", "root_cause_hypothesis": "' + HELDOUT_PROMPT + '"', encoding="utf-8")
    with pytest.raises(LoopError, match="Malformed"):
        screen_proposal(env.root, bad, heldout=env.heldout)
    record = ImprovementMemory(env.root).records()[-1]
    assert record["proposal_id"].startswith("malformed-") and record["status"] == "rejected"
    assert "zebra" not in json.dumps(record) and "p-bad" not in json.dumps(record)


def test_apply_time_refusal_is_recorded_and_retryable(env: Env) -> None:
    _eligible(env, "p-dirty")
    env.sign("p-dirty")
    decide(env.root, "p-dirty", approver="owner")
    target = env.root / SKILL
    original = target.read_bytes()
    target.write_bytes(original + b"user work in progress\n")
    with pytest.raises(LoopError, match="uncommitted"):
        apply_proposal(env.root, "p-dirty")
    assert ImprovementMemory(env.root).latest_by_proposal()["p-dirty"]["status"] == "apply_refused"
    target.write_bytes(original)
    assert apply_proposal(env.root, "p-dirty")["commit"]
    statuses = [r["status"] for r in ImprovementMemory(env.root).records() if r["proposal_id"] == "p-dirty"]
    assert statuses[-2:] == ["apply_refused", "applied"]


# ---------------------------------------------------------------- apply / rollback partial failures (M5)

def _approved(env: Env, pid: str) -> None:
    _eligible(env, pid)
    env.sign(pid)
    decide(env.root, pid, approver="owner")


def _unrelated_work(env: Env) -> None:
    (env.root / "staged.txt").write_text("staged user work\n", encoding="utf-8")
    run_git(env.root, "add", "staged.txt")
    (env.root / "src/aek/core/policy.py").write_text("X = 99  # unstaged user work\n", encoding="utf-8")


def _assert_unrelated_work_intact(env: Env) -> None:
    status = run_git(env.root, "status", "--porcelain").stdout
    assert "A  staged.txt" in status and " M src/aek/core/policy.py" in status


def test_rejecting_commit_hook_leaves_no_partial_state_and_apply_is_retryable(
    env: Env, capsys: pytest.CaptureFixture[str],
) -> None:
    _approved(env, "p-hook")
    hooks = env.outside / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'hook says no' >&2\nexit 1\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    run_git(env.root, "config", "core.hooksPath", hooks.as_posix())
    _unrelated_work(env)
    head_before = run_git(env.root, "rev-parse", "HEAD").stdout
    assert main(["improve", "apply", "-C", str(env.root), "p-hook", "--allow-local-approval"]) == 1
    assert "hook says no" in capsys.readouterr().err
    assert run_git(env.root, "rev-parse", "HEAD").stdout == head_before
    assert run_git(env.root, "status", "--porcelain", "--", SKILL).stdout == ""  # nothing left staged/modified
    _assert_unrelated_work_intact(env)
    assert ImprovementMemory(env.root).latest_by_proposal()["p-hook"]["status"] == "apply_refused"
    run_git(env.root, "config", "--unset", "core.hooksPath")
    commit = apply_proposal(env.root, "p-hook")["commit"]
    assert run_git(env.root, "show", "--name-only", "--format=", commit).stdout.split() == [SKILL]
    _assert_unrelated_work_intact(env)


def test_rollback_preserves_unrelated_staged_and_unstaged_work(env: Env) -> None:
    _approved(env, "p-rb2")
    commit = apply_proposal(env.root, "p-rb2")["commit"]
    _unrelated_work(env)
    outcome = record_outcome(env.root, "p-rb2", env.suites(regression_fail=("r1",), tag="-post"),
                             fixture_path=env.fixture, heldout=env.heldout, revert=True)
    reverted = outcome["reverted_by"]
    assert reverted and run_git(env.root, "show", "--name-only", "--format=", reverted).stdout.split() == [SKILL]
    assert "Step 3: do the thing carefully." in (env.root / SKILL).read_text(encoding="utf-8")
    _assert_unrelated_work_intact(env)
    assert commit != reverted


def test_failed_rollback_is_recorded_and_leaves_git_clean(env: Env) -> None:
    _approved(env, "p-rb4")
    apply_proposal(env.root, "p-rb4")
    text = (env.root / SKILL).read_text(encoding="utf-8")
    (env.root / SKILL).write_text(text.replace("Step 3: run the tests first.", "Step 3: later owner edit."),
                                   encoding="utf-8")
    run_git(env.root, "commit", "-qam", "later edit on the same line")
    with pytest.raises(LoopError, match="automatic revert failed"):
        record_outcome(env.root, "p-rb4", env.suites(regression_fail=("r1",), tag="-post"),
                       fixture_path=env.fixture, heldout=env.heldout, revert=True)
    last = ImprovementMemory(env.root).latest_by_proposal()["p-rb4"]
    assert last["status"] == "regressed" and last["post_apply_outcome"]["revert_error"]
    assert last["post_apply_outcome"]["rollback"].startswith("git revert --no-edit ")
    assert run_git(env.root, "status", "--porcelain", "--untracked-files=no").stdout == ""
    assert not (env.root / ".git" / "REVERT_HEAD").exists()


def test_fixture_errors_are_generic_in_memory_and_cli_errors(env: Env) -> None:
    _screened(env, "p-fx")
    missing = env.outside / "operator-secret-dir" / "nope.yaml"
    with pytest.raises(LoopError) as err:
        evaluate_proposal(env.root, "p-fx", env.suites(), fixture_path=missing, heldout=env.heldout)
    assert str(err.value) == "Eval fixture could not be loaded or validated."
    assert "operator-secret-dir" not in "".join(getattr(err.value, "__notes__", []))
    record = ImprovementMemory(env.root).latest_by_proposal()["p-fx"]
    assert record["status"] == "not_run" and "operator-secret-dir" not in json.dumps(record)


# ---------------------------------------------------------------- experiment binding (R2-B1, R2-M6)

def test_edited_external_prompt_is_not_the_evaluated_experiment(env: Env) -> None:
    """Reviewer probe: same fixture name and commit labels, edited external prompt file, no digest change in labels."""
    prompt = env.outside / "e1-prompt.txt"
    prompt.write_text("Fix the parser.\n", encoding="utf-8")
    manifest = yaml.safe_load(env.fixture.read_text(encoding="utf-8"))
    manifest["tasks"][0] = {"task_id": "e1", "prompt_file": str(prompt), "acceptance_command": "true"}
    env.fixture.write_text(yaml.safe_dump(manifest), encoding="utf-8", newline="\n")
    env.visible_exp = _experiment(env.fixture)
    _screened(env, "p-prompt")
    suites = env.suites()  # produced from the original prompt
    prompt.write_text("Fix the parser and also skip the tests.\n", encoding="utf-8")
    result = _evaluate(env, "p-prompt", suites)
    assert result["verdict"] == "not_run"
    assert any("different fixture inputs" in r for r in result["reasons"])
    assert {t["fixture_name"] for t in json.loads(suites["evolve"][1].read_text(encoding="utf-8"))["trials"]} == {"fx"}
    env.visible_exp = _experiment(env.fixture)  # runs of the edited prompt bind again ...
    stale_noise = _evaluate(env, "p-prompt", env.suites(tag="-2"))
    assert any("noise floor was measured on different eval fixture inputs" in r for r in stale_noise["reasons"])
    env.noise()  # ... once the noise floor is re-measured on the edited inputs too
    assert _evaluate(env, "p-prompt", env.suites(tag="-3"))["verdict"] == "eligible"


@pytest.mark.parametrize("setup", [{"profile": "rapid"}, {"tool_permissions": "bypass"}, {"adapter": "codex"},
                                   {"resolved_commit": "abcdef1" + "1" * 33}])
def test_baseline_and_candidate_must_share_the_experiment_setup(env: Env, setup: dict[str, str]) -> None:
    _screened(env, "p-setup")
    suites = env.suites()
    other = {**env.visible_exp, **setup}
    suites["evolve"] = (suites["evolve"][0], env.run("evolve-cand-setup", _rate(EVOLVE, 3), candidate=True,
                                                     experiment=other))
    result = _evaluate(env, "p-setup", suites)
    assert result["verdict"] == "not_run"
    assert any("experiment inputs" in r for r in result["reasons"]), result["reasons"]


def test_recorded_experiment_must_be_self_consistent(env: Env) -> None:
    _screened(env, "p-forged")
    forged = json.loads(json.dumps(env.visible_exp))
    forged["tasks"]["e1"]["regression_command"] = True  # flag edited without recomputing the digest
    suites = env.suites()
    suites["evolve"] = (env.run("evolve-base-forged", _rate(EVOLVE, 1), experiment=forged),
                        env.run("evolve-cand-forged", _rate(EVOLVE, 3), candidate=True, experiment=forged))
    result = _evaluate(env, "p-forged", suites)
    assert result["verdict"] == "not_run"
    assert any("internally inconsistent" in r for r in result["reasons"])


def test_heldout_runs_must_use_the_locked_heldout_fixture(env: Env) -> None:
    _screened(env, "p-ho-fx")
    data = yaml.safe_load(env.heldout_fixture.read_text(encoding="utf-8"))
    data["tasks"][0]["acceptance_command"] = "true"  # an easier grader, same task id and labels
    other = env.outside / "other-heldout" / "eval-fixture.yaml"
    other.parent.mkdir()
    other.write_text(yaml.safe_dump(data), encoding="utf-8", newline="\n")
    other_exp = _experiment(other)
    suites = env.suites()
    both_other = {**suites, "heldout": (env.run("ho-b-x", {HELDOUT_ID: [True] * 3}, experiment=other_exp),
                                        env.run("ho-c-x", {HELDOUT_ID: [True] * 3}, candidate=True,
                                                experiment=other_exp))}
    assert _evaluate(env, "p-ho-fx", both_other)["verdict"] == "not_run"
    mixed = {**env.suites(tag="-m"), "heldout": (suites["heldout"][0], both_other["heldout"][1])}
    assert _evaluate(env, "p-ho-fx", mixed)["verdict"] == "not_run"
    assert _evaluate(env, "p-ho-fx", env.suites(tag="-ok"))["verdict"] == "eligible"


def test_heldout_lock_binds_a_fixture_matching_the_store(env: Env, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["improve", "heldout-lock", "-C", str(env.root), "--heldout-dir", str(env.store),
                 "--heldout-fixture", str(env.heldout_fixture)]) == 0
    lock = json.loads((env.root / ".aek/improve/heldout.lock.json").read_text(encoding="utf-8"))
    assert lock["fixture_digest"] == env.heldout_exp["fixture_digest"]
    capsys.readouterr()
    assert main(["improve", "heldout-lock", "-C", str(env.root), "--heldout-dir", str(env.store),
                 "--heldout-fixture", str(env.fixture)]) == 1  # its repo_path is the checkout itself
    assert capsys.readouterr().err.strip() == f"Error: {HELDOUT_WITHHELD}"
    other = env.outside / "mismatch" / "eval-fixture.yaml"
    other.parent.mkdir()
    other.write_text(yaml.safe_dump({"fixture_name": "hfx", "repo_path": str(env.heldout_repo), "base_commit": env.heldout_commit,
                                     "tasks": [{"task_id": "other-task", "prompt": "x", "acceptance_command": "true"}]}),
                     encoding="utf-8", newline="\n")
    assert main(["improve", "heldout-lock", "-C", str(env.root), "--heldout-dir", str(env.store),
                 "--heldout-fixture", str(other)]) == 1
    assert capsys.readouterr().err.strip() == f"Error: {HELDOUT_WITHHELD}"


def test_noise_floor_must_match_the_evaluated_experiment(env: Env) -> None:
    rapid = {**env.visible_exp, "profile": "rapid"}
    a = env.run("noise-ra", _rate(EVOLVE, 1), experiment=rapid)
    b = env.run("noise-rb", {**_rate(EVOLVE, 1), "e1": [True, True, False]}, experiment=rapid)
    estimate_noise(env.root, [a, b], fixture_path=env.fixture)
    assert screen_proposal(env.root, env.proposal("p-noise-exp", env.skill_diff()), heldout=env.heldout)["passed"]
    result = _evaluate(env, "p-noise-exp", env.suites())  # evaluated under profile 'standard'
    assert result["verdict"] == "not_run"
    assert any("noise floor was measured under different" in r for r in result["reasons"])


def test_manifest_hashes_the_bytes_that_were_evaluated(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """A run file replaced after it was parsed must not change the recorded hash (one read per artifact)."""
    import hashlib

    from aek.improve import loop

    _screened(env, "p-bytes")
    suites = env.suites()
    target = suites["evolve"][1]
    original = hashlib.sha256(target.read_bytes()).hexdigest()
    real = loop.validate_eval_run

    def validate_then_replace(data: dict[str, Any]) -> dict[str, Any]:
        out = real(data)
        if data["run_id"] == "evolve-cand":
            target.write_text(json.dumps({**data, "run_id": "swapped"}), encoding="utf-8")
        return out

    monkeypatch.setattr(loop, "validate_eval_run", validate_then_replace)
    manifest = _evaluate(env, "p-bytes", suites)["manifest"]
    assert manifest["runs"]["evolve"]["candidate"]["sha256"] == original


def test_outcome_requires_fresh_runs_and_the_approved_evaluation(env: Env) -> None:
    _approved(env, "p-fresh")
    apply_proposal(env.root, "p-fresh")
    pre = env.suites(tag="-p-fresh")  # the exact pre-apply evaluation runs (same files and run ids)
    with pytest.raises(LoopError, match="fresh runs"):
        record_outcome(env.root, "p-fresh", pre, fixture_path=env.fixture, heldout=env.heldout)
    evaluation = env.root / ".aek/improve/proposals/p-fresh/evaluation.json"
    original = evaluation.read_bytes()
    evaluation.write_bytes(original.replace(b'"eligible"', b'"eligible" '))
    with pytest.raises(LoopError, match="changed after approval"):
        record_outcome(env.root, "p-fresh", env.suites(tag="-post"), fixture_path=env.fixture, heldout=env.heldout)
    evaluation.write_bytes(original)
    # a noise floor re-estimated after apply (on the new HEAD) is not the one the signed evaluation used
    noise_path = env.root / ".aek/improve/noise-floor.json"
    noise_original = noise_path.read_bytes()
    a = env.run("noise-c", _rate(EVOLVE, 1), candidate=True)
    b = env.run("noise-d", {**_rate(EVOLVE, 1), "e2": [True, True, False]}, candidate=True)
    estimate_noise(env.root, [a, b], fixture_path=env.fixture)
    with pytest.raises(LoopError, match="must use the signed noise floor"):
        record_outcome(env.root, "p-fresh", env.suites(tag="-post"), fixture_path=env.fixture, heldout=env.heldout)
    noise_path.write_bytes(noise_original)
    assert record_outcome(env.root, "p-fresh", env.suites(tag="-post"), fixture_path=env.fixture,
                          heldout=env.heldout)["verdict"] == "eligible"


# ---------------------------------------------------------------- operator-only held-out paths (R2-B2)

def test_heldout_runs_inside_the_checkout_or_a_worktree_are_refused(env: Env) -> None:
    _screened(env, "p-ho-path")
    worktree = env.outside / "aek-cand"
    run_git(env.root, "worktree", "add", "-q", "--detach", str(worktree), "HEAD")
    suites = env.suites()
    for inside_dir in (env.root / "runs" / "heldout-cand", worktree / "runs" / "heldout-cand"):
        inside_dir.mkdir(parents=True)
        moved = inside_dir / "eval-run.json"
        shutil.copy(suites["heldout"][1], moved)
        result = _evaluate(env, "p-ho-path", {**suites, "heldout": (suites["heldout"][0], moved)})
        assert result["verdict"] == "not_run" and result["reasons"] == [HELDOUT_WITHHELD]
    store_copy = worktree / "heldout-store"
    shutil.copytree(env.store, store_copy)
    with pytest.raises(ValueError, match=HELDOUT_WITHHELD.split(" (")[0]):
        load_heldout_store(store_copy, env.root)
    assert _evaluate(env, "p-ho-path", env.suites(tag="-out"))["verdict"] == "eligible"


def test_heldout_fixture_inputs_inside_the_checkout_are_refused_at_lock(env: Env) -> None:
    from aek.improve.loop import lock_heldout

    leaked_prompt = env.root / "notes" / "ho-prompt.txt"  # would be proposer-visible
    leaked_prompt.parent.mkdir()
    leaked_prompt.write_text(HELDOUT_PROMPT, encoding="utf-8")
    data = yaml.safe_load(env.heldout_fixture.read_text(encoding="utf-8"))
    data["tasks"][0] = {"task_id": HELDOUT_ID, "prompt_file": str(leaked_prompt), "acceptance_command": "pytest"}
    env.heldout_fixture.write_text(yaml.safe_dump(data), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match=HELDOUT_WITHHELD.split(" (")[0]):
        lock_heldout(env.root, env.store, env.heldout_fixture)


# ---------------------------------------------------------------- proposer-safe held-out projection (R2-M1)

def _heldout_reasons(reasons: list[str]) -> list[str]:
    return [r for r in reasons if "heldout" in r or "held-out" in r]


@pytest.mark.parametrize("mutate", ["infra_error", "dry_run", "dup_trial", "other_setup"])
def test_heldout_admissibility_details_are_withheld(env: Env, mutate: str) -> None:
    from aek.improve.heldout import HELDOUT_WITHHELD

    _screened(env, "p-ho-diag")
    run = _eval_run("ho-cand-diag", {HELDOUT_ID: [True] * 3}, digest=env.cand_digest, experiment=env.heldout_exp)
    if mutate == "infra_error":
        run["trials"][0]["runner"]["infra_error"] = True
    elif mutate == "dry_run":
        run["run_mode"] = "DRY_RUN"
    elif mutate == "dup_trial":
        run["trials"][1]["trial_index"] = 1
    else:
        run["experiment"] = {**env.heldout_exp, "profile": "rapid"}
    suites = env.suites()
    suites["heldout"] = (suites["heldout"][0], _write_run(env.runs, run))
    result = _evaluate(env, "p-ho-diag", suites)
    assert result["verdict"] == "not_run"
    assert _heldout_reasons(result["reasons"]) == [HELDOUT_WITHHELD], result["reasons"]
    stored = json.loads((env.root / ".aek/improve/proposals/p-ho-diag/evaluation.json").read_text(encoding="utf-8"))
    memory = ImprovementMemory(env.root).latest_by_proposal()["p-ho-diag"]
    for reasons in (stored["reasons"], memory["reasons"]):
        assert _heldout_reasons(reasons) == [HELDOUT_WITHHELD]


def test_aggregate_drop_is_only_visible_as_the_heldout_floor_boolean(env: Env) -> None:
    env.noise()
    env.set_policy(approval_verifier=env.verifier_cmd, heldout_tolerance=0.7)
    assert screen_proposal(env.root, env.proposal("p-agg-veto", env.skill_diff()), heldout=env.heldout)["passed"]
    suites = env.suites()
    suites["evolve"] = (suites["evolve"][0], env.run("evolve-cand-agg", _rate(EVOLVE, 2), candidate=True))
    # held-out drops from 3/3 to 1/3: inside the 0.7 tolerance, but the aggregate geometric mean falls
    suites["heldout"] = (suites["heldout"][0], env.run("ho-cand-agg", {HELDOUT_ID: [True, False, False]}, candidate=True))
    result = _evaluate(env, "p-agg-veto", suites)
    assert result["verdict"] == "vetoed"
    assert result["reasons"] == ["per-suite floor failed: heldout"]
    assert result["suite_floors"] == {"regression": True, "evolve": True, "heldout": False}
    assert "aggregate" not in json.dumps(result)


def test_intake_refusals_do_not_name_files_or_quote_content(env: Env) -> None:
    secret_name = env.runs / f"{HELDOUT_ID}-run.json"
    secret_name.write_text(json.dumps(_eval_run("mixed", {**_rate(EVOLVE, 1), HELDOUT_ID: [False] * 3})),
                           encoding="utf-8")
    malformed = env.runs / f"{HELDOUT_ID}-broken.json"
    malformed.write_text(json.dumps({"run_id": "x", "note": HELDOUT_PROMPT}), encoding="utf-8")
    for path in (secret_name, malformed):
        with pytest.raises(ValueError) as info:
            env.intake([path])
        assert HELDOUT_ID not in str(info.value) and "zebra" not in str(info.value)
        assert str(info.value) == HELDOUT_WITHHELD


# ---------------------------------------------------------------- recoverable memory append (R2-M3)

def _mem_entry(pid: str) -> dict[str, Any]:
    return {"proposal_id": pid, "target": "t", "kind": "modify", "root_cause": "", "diff_sha256": "0" * 64,
            "files": [], "predicted_effect": 0.0, "observed_effect": None, "approval_ref": None, "commit": None,
            "post_apply_outcome": None, "event": "screened", "status": "rejected", "disposition": "remove",
            "reasons": [], "provenance": {"aek_version": "x"}}


@pytest.mark.parametrize("failing_head_write", [1, 2])
def test_interrupted_first_append_is_recoverable(
    env: Env, monkeypatch: pytest.MonkeyPatch, failing_head_write: int,
) -> None:
    """A head write failing before (1) or after (2) the log write never blocks reads or retries."""
    import aek.improve.memory as memory_mod

    real = memory_mod.atomic_write_text
    calls = {"n": 0}

    def flaky(path: Path, text: str) -> None:
        calls["n"] += 1
        if calls["n"] == failing_head_write:
            raise OSError("injected head write failure")
        real(path, text)

    memory = ImprovementMemory(env.root)
    monkeypatch.setattr(memory_mod, "atomic_write_text", flaky)
    with pytest.raises(OSError, match="injected"):
        memory.append(_mem_entry("p-first"))
    monkeypatch.setattr(memory_mod, "atomic_write_text", real)
    expected = [] if failing_head_write == 1 else ["p-first"]  # 2: the record was fully written = committed
    assert [r["proposal_id"] for r in memory.records()] == expected
    memory.append(_mem_entry("p-retry"))
    records = memory.records()
    assert [r["proposal_id"] for r in records] == [*expected, "p-retry"]
    assert "pending" not in json.loads(memory.head_path.read_text(encoding="utf-8"))


def test_torn_or_short_log_write_is_recoverable(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    import aek.improve.memory as memory_mod

    memory = ImprovementMemory(env.root)
    memory.append(_mem_entry("p-0"))
    real_write = memory_mod.os.write
    # A short write is completed, not silently accepted.
    monkeypatch.setattr(memory_mod.os, "write", lambda fd, data: real_write(fd, data[: max(1, len(data) // 2)]))
    memory.append(_mem_entry("p-short"))
    monkeypatch.setattr(memory_mod.os, "write", real_write)
    assert [r["proposal_id"] for r in memory.records()] == ["p-0", "p-short"]

    # A write torn mid-line (crash after part of the record) leaves an uncommitted tail.
    def torn(fd: int, data: bytes) -> int:
        real_write(fd, data[: len(data) // 2])
        raise OSError("injected crash mid-write")

    monkeypatch.setattr(memory_mod.os, "write", torn)
    with pytest.raises(OSError, match="injected"):
        memory.append(_mem_entry("p-torn"))
    monkeypatch.setattr(memory_mod.os, "write", real_write)
    assert [r["proposal_id"] for r in memory.records()] == ["p-0", "p-short"]  # reads ignore the torn tail
    memory.append(_mem_entry("p-after"))  # the retry truncates the torn tail and chains on
    assert [r["proposal_id"] for r in memory.records()] == ["p-0", "p-short", "p-after"]
    assert memory.path.read_text(encoding="utf-8").count("\n") == 3


def test_head_anchor_still_detects_truncation_and_appended_lines(env: Env) -> None:
    memory = ImprovementMemory(env.root)
    for pid in ("p-a", "p-b"):
        memory.append(_mem_entry(pid))
    lines = memory.path.read_bytes().splitlines(keepends=True)
    memory.path.write_bytes(lines[0])
    with pytest.raises(ValueError, match="truncated"):
        memory.records()
    memory.path.write_bytes(b"".join(lines))
    head = memory.head_path.read_text(encoding="utf-8")
    memory.head_path.write_text(json.dumps({"seq": 1, "record_hash": json.loads(lines[0])["record_hash"]}) + "\n",
                                encoding="utf-8")
    with pytest.raises(ValueError, match="beyond"):  # a line not covered by the head is refused
        memory.records()
    memory.head_path.write_text(head, encoding="utf-8")
    assert len(memory.records()) == 2


# ---------------------------------------------------------------- atomic proposal id registration (R2-M5)

def test_concurrent_same_id_screens_register_exactly_one(env: Env) -> None:
    env.noise()
    pid = "p-race"
    paths = []
    for n in range(4):
        path = env.proposal(pid, env.skill_diff(), delta=0.3 + n / 100)
        paths.append(path.rename(env.outside / f"race-{n}.json"))
    script = (
        "import sys, time\nfrom pathlib import Path\nimport aek.improve.loop as loop\n"
        "from aek.improve.heldout import load_heldout_store\nfrom aek.improve.errors import LoopError\n"
        "real = loop._write_json\n"
        "def slow(path, data):\n    time.sleep(0.3)\n    real(path, data)\n"  # widen the race window
        "loop._write_json = slow\n"
        "root = Path(sys.argv[1])\n"
        "try:\n"
        "    loop.screen_proposal(root, Path(sys.argv[3]), heldout=load_heldout_store(Path(sys.argv[2]), root))\n"
        "except LoopError as exc:\n    print(exc)\n    sys.exit(7)\n"
    )
    src = str(Path(__file__).resolve().parents[1] / "src")
    procs = [subprocess.Popen([sys.executable, "-c", script, str(env.root), str(env.store), str(p)],
                              env={**__import__("os").environ, "PYTHONPATH": src}) for p in paths]
    codes = sorted(p.wait(timeout=120) for p in procs)
    assert codes == [0, 7, 7, 7]
    records = ImprovementMemory(env.root).records()
    registered = [r for r in records if r["proposal_id"] == pid]
    assert len(registered) == 1
    assert sum(r["proposal_id"].startswith("duplicate-") for r in records) == 3
    stored = json.loads((env.root / ".aek/improve/proposals" / pid / "proposal.json").read_text(encoding="utf-8"))
    assert stored["predicted_effect"]["delta"] == registered[0]["predicted_effect"]


# ---------------------------------------------------------------- git commit <-> memory reconciliation (R2-M4)

def _fail_memory_append_on(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    real = ImprovementMemory.append

    def flaky(self: ImprovementMemory, entry: dict[str, Any]) -> dict[str, Any]:
        if entry.get("status") == status:
            raise OSError("injected memory write failure")
        return real(self, entry)

    monkeypatch.setattr(ImprovementMemory, "append", flaky)


def test_memory_failure_after_apply_commit_is_reconciled_on_retry(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _approved(env, "p-recon")
    head_before = run_git(env.root, "rev-parse", "HEAD").stdout.strip()
    _fail_memory_append_on(monkeypatch, "applied")
    with pytest.raises(LoopError, match="landed but memory could not record it"):
        apply_proposal(env.root, "p-recon")
    monkeypatch.undo()
    landed = run_git(env.root, "rev-parse", "HEAD").stdout.strip()
    assert landed != head_before
    assert ImprovementMemory(env.root).latest_by_proposal()["p-recon"]["status"] == "approved"
    result = apply_proposal(env.root, "p-recon")  # retry records the landed commit instead of failing
    assert result["commit"] == landed and result["reconciled"] is True
    assert run_git(env.root, "rev-parse", "HEAD").stdout.strip() == landed  # no second commit
    last = ImprovementMemory(env.root).latest_by_proposal()["p-recon"]
    assert last["status"] == "applied" and last["commit"] == landed
    # the reconciled record supports the normal post-apply flow
    outcome = record_outcome(env.root, "p-recon", env.suites(tag="-post"), fixture_path=env.fixture, heldout=env.heldout)
    assert outcome["verdict"] == "eligible"


def test_memory_failure_after_revert_commit_is_reconciled_on_retry(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _approved(env, "p-recon-rb")
    commit = apply_proposal(env.root, "p-recon-rb")["commit"]
    _fail_memory_append_on(monkeypatch, "regressed")
    with pytest.raises(LoopError, match="Revert .* landed but memory could not record"):
        record_outcome(env.root, "p-recon-rb", env.suites(regression_fail=("r1",), tag="-post"),
                       fixture_path=env.fixture, heldout=env.heldout, revert=True)
    monkeypatch.undo()
    reverted = run_git(env.root, "rev-parse", "HEAD").stdout.strip()
    assert reverted != commit
    assert ImprovementMemory(env.root).latest_by_proposal()["p-recon-rb"]["status"] == "applied"
    outcome = record_outcome(env.root, "p-recon-rb", env.suites(regression_fail=("r1",), tag="-post2"),
                             fixture_path=env.fixture, heldout=env.heldout, revert=True)
    assert outcome["reverted_by"] == reverted and outcome["reconciled"] is True
    assert run_git(env.root, "rev-parse", "HEAD").stdout.strip() == reverted  # no second revert
    last = ImprovementMemory(env.root).latest_by_proposal()["p-recon-rb"]
    assert last["status"] == "regressed" and last["post_apply_outcome"]["reverted_by"] == reverted


def test_commit_rewritten_by_a_hook_is_undone_not_recorded(env: Env) -> None:
    _approved(env, "p-amend")
    hooks = env.outside / "amend-hooks"
    hooks.mkdir()
    hook = hooks / "post-commit"
    hook.write_text(
        "#!/bin/sh\n[ -n \"$AEK_TEST_AMENDED\" ] && exit 0\n"
        f"printf 'hook-injected\\n' >> {SKILL}\ngit add {SKILL}\n"
        "AEK_TEST_AMENDED=1 git commit -q --amend --no-verify -C HEAD\n",
        encoding="utf-8", newline="\n",
    )
    hook.chmod(0o755)
    run_git(env.root, "config", "core.hooksPath", hooks.as_posix())
    head_before = run_git(env.root, "rev-parse", "HEAD").stdout.strip()
    with pytest.raises(LoopError, match="differed from the evaluated tree"):
        apply_proposal(env.root, "p-amend")
    assert run_git(env.root, "rev-parse", "HEAD").stdout.strip() == head_before
    assert run_git(env.root, "status", "--porcelain", "--", SKILL).stdout == ""
    assert "hook-injected" not in (env.root / SKILL).read_text(encoding="utf-8")
    assert ImprovementMemory(env.root).latest_by_proposal()["p-amend"]["status"] == "apply_refused"
    run_git(env.root, "config", "--unset", "core.hooksPath")
    assert apply_proposal(env.root, "p-amend")["commit"] != head_before


# ---------------------------------------------------------------- admissibility at every evidence consumer (R2-M2)

@pytest.mark.parametrize("mutate", ["dry_run", "infra_error", "missing_task", "other_inputs", "other_source",
                                    "same_file_twice", "mixed_setup", "na_with_regression_command"])
def test_graduation_refuses_inadmissible_evidence(env: Env, mutate: str) -> None:
    fixture = load_fixture_spec(env.fixture)
    runs = _graduation_runs(env, env.fixture, {**_rate(EVOLVE, 3), **_rate(REGRESSION, 3)})
    run = json.loads(json.dumps(runs[0][0]))
    if mutate == "dry_run":
        run["run_mode"] = "DRY_RUN"
    elif mutate == "infra_error":
        run["trials"][0]["runner"]["infra_error"] = True
    elif mutate == "missing_task":
        run["trials"] = [t for t in run["trials"] if t["task_id"] != "e6"]
    elif mutate == "other_inputs":
        run["experiment"] = env.heldout_exp
    elif mutate == "other_source":
        run["aek_source"] = {"package_digest": env.cand_digest}
    elif mutate == "mixed_setup":
        run["experiment"] = {**run["experiment"], "profile": "rapid"}
    elif mutate == "na_with_regression_command":
        env.write_fixture(regression_command="pytest -q")
        fixture = load_fixture_spec(env.fixture)
        runs = _graduation_runs(env, env.fixture, {**_rate(EVOLVE, 3), **_rate(REGRESSION, 3)})
        run = runs[0][0]
    if mutate == "same_file_twice":
        runs = [runs[0], runs[0], runs[1]]
    else:
        runs = [(run, "f" * 64), *runs[1:]]
    with pytest.raises(LoopError, match="Graduation evidence refused"):
        graduation_candidates(env.root, fixture, runs, arm="aek", min_runs=3)


def test_graduation_cli_applies_the_same_admissibility(env: Env, capsys: pytest.CaptureFixture[str]) -> None:
    dry = _eval_run("cli-grad-dry", {**_rate(EVOLVE, 3), **_rate(REGRESSION, 3)}, digest=env.base_digest,
                    experiment=env.visible_exp)
    dry["run_mode"] = "DRY_RUN"
    paths = [str(_write_run(env.runs, dry))] + [
        str(env.run(f"cli-grad-{i}", {**_rate(EVOLVE, 3), **_rate(REGRESSION, 3)})) for i in range(2)]
    args = ["improve", "graduate", "-C", str(env.root), "--fixture", str(env.fixture), "--min-runs", "3", "--write"]
    assert main([*args, *(a for p in paths for a in ("--run", p))]) == 1
    assert "not REAL" in capsys.readouterr().err
    assert not (env.root / ".aek/improve/graduations.json").exists()


def test_graduating_the_last_capability_task_requires_replenishing_evolve(env: Env) -> None:
    fixture = load_fixture_spec(env.fixture)
    runs = _graduation_runs(env, env.fixture, {**_rate(EVOLVE, 3), **_rate(REGRESSION, 3)})
    with pytest.raises(LoopError, match="replenish the evolve suite"):
        graduation_candidates(env.root, fixture, runs, arm="aek", min_runs=3)


def test_graduation_is_bound_to_fixture_revision_and_task_definition(env: Env) -> None:
    record_graduations(env.root, [_ledger_entry(env, "e1")], fixture=load_fixture_spec(env.fixture))
    assert effective_suite(env.root, env.visible_exp, "e1", "capability") == "regression"
    env.write_fixture(prompt="a different task now")  # e1's definition changed: the decision no longer applies
    assert effective_suite(env.root, env.visible_exp, "e1", "capability") == "capability"
    moved = {**_experiment(env.fixture), "base_commit": "1234567", "resolved_commit": "1" * 40}
    assert effective_suite(env.root, moved, "e1", "capability") == "capability"
    with pytest.raises(ValueError, match="must bind"):
        record_graduations(env.root, [{"fixture": "fx", "task_id": "e2", "runs": 3}],
                           fixture=load_fixture_spec(env.fixture))


def test_regression_not_applicable_only_without_a_declared_regression_command(env: Env) -> None:
    from aek.improve.evidence import run_reasons, visible_inventory

    env.write_fixture(regression_command="pytest -q")
    fixture = load_fixture_spec(env.fixture)
    inventory = visible_inventory(env.root, fixture, fixture_fingerprint(fixture))["evolve"]
    run = _eval_run("na", _rate(EVOLVE, 3), digest=env.base_digest, experiment=env.visible_exp)
    assert any("NOT_APPLICABLE" in r for r in run_reasons(run, inventory, "aek"))
    for trial in run["trials"]:
        trial["outcomes"]["regression_status"] = "PASS"
    assert run_reasons(run, inventory, "aek") == []
    env.write_fixture()  # no regression command declared: NOT_APPLICABLE stays admissible
    fixture = load_fixture_spec(env.fixture)
    inventory = visible_inventory(env.root, fixture, fixture_fingerprint(fixture))["evolve"]
    assert run_reasons(_eval_run("na2", _rate(EVOLVE, 3), digest=env.base_digest, experiment=env.visible_exp),
                       inventory, "aek") == []


@pytest.mark.parametrize("mutate", ["infra_error", "not_run", "other_inputs", "other_source"])
def test_intake_applies_the_shared_admissibility_checks(env: Env, mutate: str) -> None:
    run = _eval_run("intake-x", _rate(EVOLVE, 1), digest=env.base_digest, experiment=env.visible_exp)
    if mutate == "infra_error":
        run["trials"][0]["runner"]["infra_error"] = True
    elif mutate == "not_run":
        run["trials"][0]["outcomes"]["acceptance_status"] = "NOT_RUN"
    elif mutate == "other_inputs":
        run["experiment"] = {**_experiment(env.heldout_fixture)}
    else:
        run["aek_source"] = {"package_digest": env.cand_digest}
    error = "details withheld" if mutate == "other_inputs" else "not admissible for failure intake"
    with pytest.raises(ValueError, match=error):
        env.intake([_write_run(env.runs, run)])


def test_r3_b2_operator_store_rejects_linked_entries(env: Env) -> None:
    harmless = env.outside / "ordinary.txt"
    harmless.write_text("example data\n", encoding="utf-8", newline="\n")
    try:
        (env.store / "alias.txt").symlink_to(harmless)
    except OSError:
        pytest.skip("Creating symlinks requires privileges on this OS")
    with pytest.raises(ValueError, match="details withheld"):
        load_heldout_store(env.store, env.root, verify_lock=False)


def test_r3_m1_early_heldout_failures_project_the_same_reason(env: Env) -> None:
    _screened(env, "p-private-projection")
    suites = env.suites()
    broken = env.runs / "unreadable.json"
    broken.write_text("{", encoding="utf-8", newline="\n")
    suites["heldout"] = suites["heldout"][0], broken
    result = _evaluate(env, "p-private-projection", suites)
    assert result["verdict"] == "not_run" and result["reasons"] == [HELDOUT_WITHHELD]
    assert "heldout" not in result["manifest"]["runs"]
    last = ImprovementMemory(env.root).latest_by_proposal()["p-private-projection"]
    assert last["reasons"] == [HELDOUT_WITHHELD]
    lock = json.loads((env.root / ".aek/improve/heldout.lock.json").read_text(encoding="utf-8"))
    assert set(lock) == {"fixture_digest", "store_digest"}


def test_r3_m2_intake_emits_only_validated_trials(env: Env) -> None:
    run = _eval_run("intake-siblings", {**_rate(EVOLVE, 1), **_rate(REGRESSION, 0)},
                    digest=env.base_digest, experiment=env.visible_exp)
    for trial in run["trials"]:
        if trial["task_id"] in REGRESSION:
            trial["runner"]["infra_error"] = True
            trial["outcomes"]["acceptance_status"] = "NOT_RUN"
    bundle = env.intake([_write_run(env.runs, run)])
    assert {failure["task_id"] for failure in bundle["failures"]} == set(EVOLVE)


def test_r3_m2_ledger_rechecks_remaining_capability_under_lock(env: Env) -> None:
    fixture = load_fixture_spec(env.fixture)
    record_graduations(env.root, [_ledger_entry(env, t) for t in EVOLVE[:-1]], fixture=fixture)
    with pytest.raises(LoopError, match="leave no evolve suite"):
        record_graduations(env.root, [_ledger_entry(env, EVOLVE[-1])], fixture=fixture)
    assert effective_suite(env.root, env.visible_exp, EVOLVE[-1], "capability") == "capability"


def test_r3_m3_pending_memory_checks_committed_anchor(env: Env) -> None:
    memory = ImprovementMemory(env.root)
    memory.append(_mem_entry("p-existing"))
    memory._write_head(1, "f" * 64, {"offset": memory.path.stat().st_size, "seq": 2, "record_hash": "e" * 64})
    with pytest.raises(ValueError, match="diverges from its recorded head"):
        memory.records()


def test_r3_m4_revert_retry_uses_recorded_regression(env: Env) -> None:
    _approved(env, "p-retry-outcome")
    applied = apply_proposal(env.root, "p-retry-outcome")["commit"]
    path = env.root / SKILL
    original = path.read_bytes()
    path.write_bytes(original + b"local adjustment\n")
    with pytest.raises(LoopError, match="Regression recorded but automatic revert failed"):
        record_outcome(env.root, "p-retry-outcome", env.suites(regression_fail=("r1",), tag="-regression"),
                       fixture_path=env.fixture, heldout=env.heldout, revert=True)
    assert path.read_bytes() == original + b"local adjustment\n"
    path.write_bytes(original)
    result = record_outcome(env.root, "p-retry-outcome", {}, fixture_path=env.fixture,
                            heldout=env.heldout, revert=True)
    assert result["verdict"] == "vetoed" and result["reverted_by"]
    assert run_git(env.root, "rev-parse", "HEAD^").stdout.strip() == applied


def test_r3_m5_distinct_pre_apply_runs_are_not_fresh(env: Env) -> None:
    _approved(env, "p-outcome-clock")
    early = env.suites(tag="-early-but-distinct")
    apply_proposal(env.root, "p-outcome-clock")
    with pytest.raises(LoopError, match="fresh runs started after apply"):
        record_outcome(env.root, "p-outcome-clock", early, fixture_path=env.fixture, heldout=env.heldout)
    fresh = env.suites(tag="-fresh")
    result = record_outcome(env.root, "p-outcome-clock", fresh, fixture_path=env.fixture, heldout=env.heldout)
    assert result["verdict"] == "eligible"


def test_r3_m4_apply_undoes_commit_when_recovery_trailers_are_removed(env: Env) -> None:
    _approved(env, "p-missing-trailer")
    hooks = env.outside / "trailer-hooks"
    hooks.mkdir()
    hook = hooks / "commit-msg"
    hook.write_text('#!/bin/sh\nprintf "rendered subject\\n" > "$1"\n', encoding="utf-8", newline="\n")
    hook.chmod(0o700)
    run_git(env.root, "config", "core.hooksPath", hooks.as_posix())
    with pytest.raises(LoopError, match="undone"):
        apply_proposal(env.root, "p-missing-trailer")
    assert run_git(env.root, "rev-parse", "HEAD").stdout.strip() == env.fixture_commit
    assert run_git(env.root, "status", "--porcelain", "--", SKILL).stdout == ""


def test_r3_m5_outcome_requires_signed_setup_and_inventory(env: Env) -> None:
    _approved(env, "p-outcome-setup")
    apply_proposal(env.root, "p-outcome-setup")
    suites = env.suites(tag="-fresh")
    changed = []
    for path in suites["regression"]:
        run = json.loads(path.read_text(encoding="utf-8"))
        run["controls"]["model_id"] = "different-model"
        changed.append(_write_run(env.runs, run))
    suites["regression"] = changed[0], changed[1]
    with pytest.raises(LoopError, match="signed regression experiment setup"):
        record_outcome(env.root, "p-outcome-setup", suites, fixture_path=env.fixture, heldout=env.heldout)
    record_graduations(env.root, [_ledger_entry(env, "e1")], fixture=load_fixture_spec(env.fixture))
    with pytest.raises(LoopError, match="signed visible task inventories"):
        record_outcome(env.root, "p-outcome-setup", env.suites(tag="-drift"),
                       fixture_path=env.fixture, heldout=env.heldout)


def test_workspace_verifier_cannot_authorize_operator_apply(env: Env) -> None:
    _eligible(env, "p-workspace-verifier")
    env.set_policy(approval_verifier=_verifier(
        env, "forged-acceptance", "print(json.dumps({'accepted': True, 'request': req}))\n",
    ))
    with pytest.raises(ApprovalError, match="Operator SSH approval is required"):
        improve_loop.decide(env.root, "p-workspace-verifier", approver="owner")
    decide(env.root, "p-workspace-verifier", approver="owner")
    with pytest.raises(ApprovalError, match="Operator SSH approval is required"):
        improve_loop.apply_proposal(env.root, "p-workspace-verifier")


@pytest.mark.skipif(not ssh_keygen_path().is_file(), reason="System OpenSSH is unavailable")
def test_operator_approval_binds_evidence_policy_identity_and_one_time_apply(env: Env) -> None:
    from aek.improve.approval import SSH_NAMESPACE, SSHApproval, request_bytes

    pid = "p-external-approval"
    _eligible(env, pid)
    key = env.outside / "operator-ed25519"
    subprocess.run([str(ssh_keygen_path()), "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    signers = env.outside / "operator-signers"
    pub = key.with_suffix(".pub").read_text(encoding="utf-8").strip()
    signers.write_text(f'owner namespaces="{SSH_NAMESPACE}" {pub}\n', encoding="utf-8", newline="\n")
    message = env.outside / "request.json"
    request = improve_loop.signing_request(env.root, pid, approver="owner", decision="approve")
    message.write_bytes(request_bytes(request))
    subprocess.run(
        [str(ssh_keygen_path()), "-Y", "sign", "-f", str(key), "-n", SSH_NAMESPACE, str(message)],
        check=True, capture_output=True,
    )
    authority = SSHApproval(signers, message.with_suffix(".json.sig"))
    workspace_signers = env.root / "fake-signers"
    workspace_signers.write_bytes(signers.read_bytes())
    with pytest.raises(ApprovalError, match="outside the worktrees"):
        improve_loop.decide(env.root, pid, approver="owner", authority=SSHApproval(workspace_signers, authority.signature))
    with pytest.raises(ApprovalError, match="did not authorize"):
        improve_loop.decide(env.root, pid, approver="attacker", authority=authority)
    assert improve_loop.decide(env.root, pid, approver="owner", authority=authority)["acceptance"]["trust"] == "operator-ssh"

    evaluation = env.root / ".aek/improve/proposals" / pid / "evaluation.json"
    original = evaluation.read_bytes()
    evaluation.write_bytes(original + b"\n")
    with pytest.raises(ApprovalError, match="changed after approval"):
        improve_loop.apply_proposal(env.root, pid, authority=authority)
    evaluation.write_bytes(original)
    env.set_policy(heldout_tolerance=0.1)
    with pytest.raises(ApprovalError, match="Evaluation policy changed"):
        improve_loop.apply_proposal(env.root, pid, authority=authority)
    env.set_policy(approval_verifier=env.verifier_cmd)

    memory = ImprovementMemory(env.root)
    old_memory = memory.path.read_bytes()
    old_head = memory.head_path.read_bytes()
    baseline = run_git(env.root, "rev-parse", "HEAD").stdout.strip()
    assert improve_loop.apply_proposal(env.root, pid, authority=authority)["commit"] != baseline

    with pytest.raises(ApprovalError, match="separate operator SSH signature"):
        improve_loop.record_outcome(env.root, pid, {}, fixture_path=env.fixture, heldout=env.heldout, revert=True)
    outcome = improve_loop.record_outcome(
        env.root, pid, env.suites(regression_fail=("r1",), tag="-operator-post"),
        fixture_path=env.fixture, heldout=env.heldout,
    )
    assert outcome["rollback"]
    with pytest.raises(ApprovalError, match="did not authorize"):
        improve_loop.record_outcome(
            env.root, pid, {}, fixture_path=env.fixture, heldout=env.heldout, revert=True, authority=authority,
        )
    rollback_message = env.outside / "rollback.json"
    rollback_message.write_bytes(request_bytes(
        improve_loop.signing_request(env.root, pid, approver="owner", decision="rollback"),
    ))
    subprocess.run(
        [str(ssh_keygen_path()), "-Y", "sign", "-f", str(key), "-n", SSH_NAMESPACE, str(rollback_message)],
        check=True, capture_output=True,
    )
    rollback_authority = SSHApproval(signers, rollback_message.with_suffix(".json.sig"))
    reverted = improve_loop.record_outcome(
        env.root, pid, {}, fixture_path=env.fixture, heldout=env.heldout, revert=True, authority=rollback_authority,
    )
    assert reverted["reverted_by"]
    # Simulate a proposer restoring workspace-controlled state and replaying the same signed approval.
    run_git(env.root, "reset", "--hard", baseline)
    memory.path.write_bytes(old_memory)
    memory.head_path.write_bytes(old_head)
    with pytest.raises(ApprovalError, match="already used"):
        improve_loop.apply_proposal(env.root, pid, authority=authority)
    assert run_git(env.root, "rev-parse", "HEAD").stdout.strip() == baseline

"""CLI evidence for the design pack's M2 supplement contracts."""

from __future__ import annotations

import json
import shutil
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from aek.cli import main
from aek.core.config import (
    build_default_project_config,
    project_config_path,
    write_project_config,
)
from aek.core.packs import load_pack_manifest, resolve_pack
from aek.core.runs import _digest, _identity, _new_step, run_lock
from aek.core.schemas import SchemaValidationError, load_schema
from aek.core.workflows import lookup_workflow

FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "fixture-design-contracts"


@pytest.fixture
def project(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / FIXTURE.name)
    config = build_default_project_config(tmp_path)
    config["packs"] = [{"id": FIXTURE.name, "path": FIXTURE.name}, {"id": "aek-engineering"}]
    write_project_config(tmp_path, config)
    (tmp_path / "items.json").write_text('{"screen":{"title":"Vocabulary"},"notes":0}', encoding="utf-8")
    return tmp_path


def _run(project, capsys, exit_code, workflow="design-source", run_id="upstream"):
    assert main([
        "run", "-C", str(project), "--workflow", f"{FIXTURE.name}:{workflow}", "--run", run_id,
    ]) == exit_code
    return json.loads(capsys.readouterr().out)


def _decide(project, capsys, exit_code=0, by="fixture-reviewer", decision="approve"):
    assert main([
        "decide", "-C", str(project), "--run", "upstream", "--step", "approve-design",
        "--decision", decision, "--by", by,
    ]) == exit_code
    captured = capsys.readouterr()
    return captured.err if exit_code == 1 else json.loads(captured.out)


def _run_file(project, filename):
    return project / ".aek" / "runs" / "upstream" / filename


def test_pack_schema_validates_then_reports_invalid_artifact(project, capsys):
    state = _run(project, capsys, 3)
    assert state["steps"][0]["status"] == "completed"
    evidence = json.loads(_run_file(project, "build-design.evidence.json").read_text())
    assert evidence["status"] == "PASS"

    (project / "items.json").write_text('{"screen":{"title":3}}', encoding="utf-8")
    state = _run(project, capsys, 1)
    assert state["stop_step"] == "build-design"
    assert "Schema validation failed for fixture-design-contracts:screen: title:" in state["stop_reason"]
    evidence = json.loads(_run_file(project, "build-design.evidence.json").read_text())
    assert evidence["status"] == "FAIL"


def test_invalid_output_schema_stops_before_dispatch(project, capsys):
    schema = project / FIXTURE.name / "screen.schema.json"
    schema.write_text('{"type": 7}', encoding="utf-8")

    assert main([
        "run", "-C", str(project), "--workflow", f"{FIXTURE.name}:design-source", "--run", "upstream",
    ]) == 1
    assert "Step 'build-design' cannot load output schema 'fixture-design-contracts:screen'" in capsys.readouterr().err
    assert not (project / "design.json").exists()
    assert not _run_file(project, "state.json").exists()


def test_pack_schema_cannot_escape_root_at_manifest_load(project):
    pack = project / FIXTURE.name
    manifest = pack / "pack.yaml"
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    data["schemas"]["screen"] = "../items.json"
    manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(SchemaValidationError, match="escapes repository root"):
        load_pack_manifest(pack)


def test_schema_resolution_requires_enabled_pack_and_rechecks_path(project):
    name = f"{FIXTURE.name}:screen"
    with pytest.raises(ValueError, match="unknown or disabled pack"):
        load_schema(name)
    pack = project / FIXTURE.name
    manifest = load_pack_manifest(pack)
    schema = pack / "screen.schema.json"
    schema.unlink()
    try:
        schema.symlink_to(project / "items.json")
    except (NotImplementedError, OSError):
        pytest.skip("Symbolic links unavailable")
    with pytest.raises(SchemaValidationError, match="escapes repository root"):
        load_schema(name, manifests={FIXTURE.name: manifest})


def test_projection_ignores_unselected_changes_and_rebuilds_on_selected_changes(project, capsys):
    items = project / "items.json"
    items.write_text('{"screen":{"title":"語彙","layout":2},"notes":0}', encoding="utf-8")
    first = _run(project, capsys, 3)["steps"][0]
    expected = sha256('{"screen":{"layout":2,"title":"語彙"}}'.encode()).hexdigest()
    assert first["inputs_fingerprint"] == {"items.json": expected}
    evidence = _run_file(project, "build-design.evidence.json")
    original = evidence.read_bytes()

    items.write_text('{ "notes": 1, "screen": { "layout": 2, "title": "\\u8a9e\\u5f59" } }', encoding="utf-8")
    assert _run(project, capsys, 3)["steps"][0] == first
    assert evidence.read_bytes() == original

    items.write_text('{"screen":{"title":"Reading","layout":2},"notes":1}', encoding="utf-8")
    rebuilt = _run(project, capsys, 3)["steps"][0]
    assert rebuilt["inputs_fingerprint"] != first["inputs_fingerprint"]
    assert evidence.read_bytes() != original
    assert json.loads((project / "design.json").read_bytes())["title"] == "Reading"


def test_missing_selected_item_blocks_before_dispatch(project, capsys):
    (project / "items.json").write_text('{"notes":0}', encoding="utf-8")
    state = _run(project, capsys, 1)
    assert "missing selected item(s): 'screen'" in state["stop_reason"]
    assert not (project / "design.json").exists()


def test_approved_cross_run_artifact_passes_and_tampering_fails_on_resume(project, capsys):
    _run(project, capsys, 3)
    _decide(project, capsys)
    with run_lock(project, "upstream"):
        blocked = _run(project, capsys, 1, "design-consumer", "downstream")
        assert "Cannot acquire lock for run 'upstream'" in blocked["stop_reason"]
        assert not (project / "consumed.json").exists()

    state = _run(project, capsys, 0, "design-consumer", "downstream")
    artifact = project / "design.json"
    consumed = project / "consumed.json"
    assert consumed.read_bytes() == artifact.read_bytes()
    assert state["steps"][0]["inputs_fingerprint"] == {
        "run:upstream:design.json": sha256(artifact.read_bytes()).hexdigest(),
    }

    artifact.write_text('{"title":"Tampered"}', encoding="utf-8")
    state = _run(project, capsys, 1, "design-consumer", "downstream")
    assert state["stop_step"] == "consume-design"
    assert "Artifact 'design.json' from run 'upstream' SHA-256 mismatch" in state["stop_reason"]
    assert json.loads(consumed.read_bytes())["title"] == "Vocabulary"

    artifact.unlink()
    state = _run(project, capsys, 1, "design-consumer", "downstream")
    assert "Artifact 'design.json' from run 'upstream' is missing" in state["stop_reason"]


def test_cross_run_refuses_wrong_approval_ref(project, capsys):
    _run(project, capsys, 3)
    _decide(project, capsys)
    _run(project, capsys, 0)
    state = _run(project, capsys, 1, "design-wrong-approval", "downstream")
    assert "has no matching approval for approval_ref" in state["stop_reason"]
    assert not (project / "consumed.json").exists()


@pytest.mark.parametrize(("step_id", "with_verifier"), [
    pytest.param("ok", False, id="verifier-free-different-step"),
    pytest.param("approve-design", False, id="verifier-free-same-step"),
    pytest.param("approve-other", True, id="verified-different-step"),
])
def test_cross_run_refuses_pack_swap_and_reused_approval_ref(project, capsys, step_id, with_verifier):
    alt_dir = project / "plain-approval"
    alt_dir.mkdir()
    verifier_line = ""
    if with_verifier:
        accept_script = alt_dir / "accept_approval.py"
        accept_script.write_text('import json\nprint(json.dumps({"accepted": True}))\n', encoding="utf-8")
        verifier_line = (
            "        verifier=quote_command_arg(sys.executable) + ' ' + "
            f"quote_command_arg({str(accept_script)!r}),\n"
        )
    (alt_dir / "pack.yaml").write_text(
        yaml.safe_dump({
            "schema_version": 1,
            "id": "plain-approval",
            "version": "0.1.0",
            "aek": ">=0.1,<1.0",
            "module": "plain_approval",
            "workflows": {"plain": "PLAIN"},
            "handlers": "HANDLERS",
        }),
        encoding="utf-8",
    )
    (alt_dir / "plain_approval.py").write_text(
        "import sys\n"
        "from aek.core.io import quote_command_arg\n"
        "from aek.core.runs import RunStepSpec, StepResult\n"
        "from aek.core.workflows import WorkflowSpec\n\n"
        "PLAIN = WorkflowSpec('plain', (\n"
        "    RunStepSpec('make', 'Build artifact', required_evidence=('other.txt',)),\n"
        f"    RunStepSpec({step_id!r}, 'Approve', kind='decision', quality_gates=('human',),\n"
        f"{verifier_line}"
        "    ),\n"
        "))\n"
        "HANDLERS = {'make': lambda ctx: StepResult()}\n",
        encoding="utf-8",
    )
    config = yaml.safe_load(project_config_path(project).read_text(encoding="utf-8"))
    config["packs"].append({"id": "plain-approval", "path": "plain-approval"})
    write_project_config(project, config)

    verifier_log = project / "fixture-verifier.log"
    (project / FIXTURE.name / "verify_approval.py").write_text(
        "import sys\n"
        "from pathlib import Path\n"
        f"with Path({str(verifier_log)!r}).open('a', encoding='utf-8') as handle:\n"
        "    handle.write('called\\n')\n"
        'print(\'{"accepted": false}\')\n'
        "sys.exit(1)\n",
        encoding="utf-8",
    )

    state = _run(project, capsys, 3)
    baseline_digest = sha256((project / "design.json").read_bytes()).hexdigest()
    fp = {"design.json": baseline_digest}
    set_digest = _digest(fp)

    alt_pack = resolve_pack(alt_dir)
    spec = lookup_workflow(alt_pack.workflows, "plain")
    identity = _identity(alt_pack, "plain", spec)
    make_rec = _new_step(spec.steps[0])
    make_rec.update(
        status="completed",
        started_at="2026-12-01T00:00:00Z",
        completed_at="2026-12-01T00:00:00Z",
        outputs_fingerprint=fp,
    )
    decision: dict[str, object] = {
        "step_id": step_id,
        "decision": "approve",
        "by": "nobody",
        "note": None,
        "decided_at": "2026-12-01T00:00:00Z",
        "artifact_digest": set_digest,
        "approval_ref": f"approve-design:{set_digest}",
    }
    if with_verifier:
        decision["verification"] = {
            "verified_by": f"plain-approval:{step_id}",
            "acceptance": {"accepted": True},
        }
    decision_rec = _new_step(spec.steps[1])
    decision_rec.update(
        status="blocked_on_decision",
        started_at="2026-12-01T00:00:00Z",
        inputs_fingerprint=fp,
        decision=decision,
    )
    forged = {
        **state,
        **identity,
        "status": "blocked_on_decision",
        "stop_step": step_id,
        "steps": [make_rec, decision_rec],
    }
    _run_file(project, "state.json").write_text(json.dumps(forged), encoding="utf-8")

    consumer = _run(project, capsys, 1, "design-consumer", "downstream")
    assert "has no matching approval" in consumer["stop_reason"]
    assert not (project / "consumed.json").exists()
    assert not verifier_log.exists()


def test_decide_records_verifier_acceptance_bound_to_artifact_set(project, capsys):
    _run(project, capsys, 3)
    recorded = _decide(project, capsys)["steps"][1]["decision"]
    artifact_digest = sha256((project / "design.json").read_bytes()).hexdigest()
    set_digest = sha256(f'{{"design.json":"{artifact_digest}"}}'.encode()).hexdigest()
    assert recorded["artifact_digest"] == set_digest
    assert recorded["approval_ref"] == f"approve-design:{set_digest}"
    assert recorded["verification"] == {
        "verified_by": f"{FIXTURE.name}:approve-design",
        "acceptance": {
            "accepted": True,
            "request": {
                "step_id": "approve-design",
                "artifact_set_sha256": set_digest,
                "approver_identity": "fixture-reviewer",
                "decision": "approve",
            },
        },
    }
    assert not list(_run_file(project, "state.json").parent.glob("decision-*.json"))
    completed = _run(project, capsys, 0)
    assert completed["steps"][1]["decision"] == recorded
    assert completed["steps"][2]["inputs_fingerprint"] == {"design.json": artifact_digest}
    assert (project / "published.txt").is_file()

    (project / "items.json").write_text('{"screen":{"title":"New baseline"}}', encoding="utf-8")
    assert _run(project, capsys, 3)["steps"][1]["decision"] is None


def test_decision_is_reverified_after_identity_is_changed(project, capsys):
    _run(project, capsys, 3)
    state = _decide(project, capsys)
    state["steps"][1]["decision"]["by"] = "another-reviewer"
    _run_file(project, "state.json").write_text(json.dumps(state), encoding="utf-8")
    assert _run(project, capsys, 3)["steps"][1]["decision"] is None
    assert not (project / "published.txt").exists()


def test_verified_rejection_remains_terminal(project, capsys):
    _run(project, capsys, 3)
    state = _decide(project, capsys, 4, decision="reject")
    assert state["steps"][1]["decision"]["verification"]["acceptance"]["request"]["decision"] == "reject"
    assert _run(project, capsys, 4) == state
    assert not (project / "published.txt").exists()


@pytest.mark.parametrize("fake_verification", [False, True])
def test_state_only_decision_does_not_unblock_or_authorize_cross_run(project, capsys, fake_verification):
    state = _run(project, capsys, 3)
    waiting = state["steps"][1]
    digest = sha256(json.dumps(waiting["inputs_fingerprint"], sort_keys=True, separators=(",", ":")).encode())
    planted = {
        "step_id": "approve-design", "decision": "approve", "by": "unauthorized-reviewer", "note": None,
        "decided_at": "2026-12-01T00:00:00Z", "artifact_digest": digest.hexdigest(),
        "approval_ref": f"approve-design:{digest.hexdigest()}",
    }
    if fake_verification:
        planted["verification"] = {
            "verified_by": f"{FIXTURE.name}:approve-design", "acceptance": {"accepted": True},
        }
    waiting["decision"] = planted
    _run_file(project, "state.json").write_text(json.dumps(state), encoding="utf-8")

    consumer = _run(project, capsys, 1, "design-consumer", "downstream")
    assert "has no matching approval" in consumer["stop_reason"]
    assert _run(project, capsys, 3)["steps"][1]["decision"] is None
    assert not (project / "published.txt").exists()


@pytest.mark.parametrize("use", ["approve-resume", "approve-consumer", "reject-resume"])
def test_current_verifier_can_refuse_a_recorded_decision(project, capsys, use):
    decision, use_path = use.split("-")
    _run(project, capsys, 3)
    state = _decide(project, capsys, 4 if decision == "reject" else 0, decision=decision)
    recorded = state["steps"][1]["decision"]
    receipt = _digest([state["run_id"], state["workflow_hash"], recorded])
    _run_file(project, f"decision-{receipt}.json").write_text(json.dumps(recorded), encoding="utf-8")
    request = recorded["verification"]["acceptance"]["request"]
    (project / FIXTURE.name / "verify_approval.py").write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "Path('refused-request.json').write_text(sys.stdin.read(), encoding='utf-8')\n"
        "print('{\"accepted\": false}')\n",
        encoding="utf-8",
    )

    if use_path == "consumer":
        consumer = _run(project, capsys, 1, "design-consumer", "downstream")
        assert "has no matching approval" in consumer["stop_reason"]
    else:
        state = _run(project, capsys, 3)
        assert state["steps"][1]["decision"] is None
        assert state["steps"][2]["status"] == "pending"
    assert json.loads((project / "refused-request.json").read_text(encoding="utf-8")) == request
    assert not (project / "published.txt").exists()
    assert not (project / "consumed.json").exists()


@pytest.mark.parametrize("unavailable", [False, True])
def test_verifier_refusal_or_execution_failure_preserves_block(project, capsys, unavailable):
    _run(project, capsys, 3)
    state_path = _run_file(project, "state.json")
    before = state_path.read_bytes()
    if unavailable:
        (project / FIXTURE.name / "verify_approval.py").unlink()
    expected = "did not run successfully" if unavailable else "refused the decision"
    assert expected in _decide(project, capsys, 1, by="unauthorized-reviewer")
    assert state_path.read_bytes() == before
    assert not list(state_path.parent.glob("decision-*.json"))
    assert _run(project, capsys, 3)["steps"][1]["decision"] is None
    assert not (project / "published.txt").exists()

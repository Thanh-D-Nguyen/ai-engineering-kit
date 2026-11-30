"""Run with PYTHONPATH=src python3 spike/run_demo.py; parent launches isolation child.

This is explicit fixture orchestration, not an external pack loader or Base run
engine. All project writes live in TemporaryDirectory and are removed on exit.
"""

from __future__ import annotations

import importlib
import importlib.abc
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def isolated_demo():
    # Install before importing *any* AEK or fixture module. Block the entire
    # packs namespace, which is stricter than blocking engineering alone.
    class BlockPacks(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == "aek.packs" or fullname.startswith("aek.packs."):
                raise ModuleNotFoundError(f"spike import guard blocked {fullname}")

    sys.meta_path.insert(0, BlockPacks())
    from fixture_pack import (
        RULES_LINES,
        WORKFLOW,
        WORKFLOWS,
        validate_evidence,
        validate_state,
    )

    from aek.adapters.base import BEGIN_MARKER, END_MARKER, render_agents_block
    from aek.adapters.generic import GenericAdapter
    from aek.core.config import (
        build_default_project_config,
        load_project_config,
        write_project_config,
    )
    from aek.core.schemas import SchemaValidationError
    from aek.core.state import (
        json_record_path,
        load_json_state,
        mark_phase_completed,
        save_json_state,
        sha256_file,
    )
    from aek.core.workflows import (
        build_phase_record,
        lookup_workflow_steps,
        summarize_workflow_progress,
    )
    from aek.quality.gates import (
        aggregate_overall_status,
        execute_deterministic_check_entry,
        load_evidence_file,
        save_evidence_file,
    )

    failed = []

    def capability(name, action):
        try:
            detail = action()
        except Exception as exc:  # noqa: BLE001 -- report each failed capability and exit nonzero
            failed.append(name)
            print(f"FAIL {name}: {type(exc).__name__}: {exc}", flush=True)
        else:
            print(f"PASS {name}: {detail}", flush=True)

    with tempfile.TemporaryDirectory(prefix="aek-m2-consumer-") as directory:
        root = Path(directory)
        run_id = "design-001"

        def config_roundtrip():
            raw = build_default_project_config(
                root,
                name="Design consumer",
                profile="studio",
                workflows=[WORKFLOW.name],
                adapters=["generic"],
            )
            write_project_config(root, raw)
            cfg = load_project_config(root, rules_lines=RULES_LINES)
            require(cfg.workflows == ["basic-design"], cfg.workflows)
            require(cfg.skills == [] and cfg.profile == "studio", "defaults leaked")
            require(
                cfg.effective_policy == {} and cfg.checks == [],
                "policy/check defaults leaked",
            )
            empty = build_default_project_config(root)
            require(
                empty["workflows"] == [] and empty["skills"] == [],
                "empty defaults leaked",
            )
            require(empty["profile"] == "default", "profile default leaked")
            return "workflows=[basic-design], profile=studio, skills=[], no engineering defaults"

        capability("config_roundtrip", config_roundtrip)

        def workflow_contract():
            steps = lookup_workflow_steps(WORKFLOWS, "basic-design")
            require(
                [s.id for s in steps]
                == [
                    "survey_inputs",
                    "draft_design",
                    "review_gate",
                    "render_deliverable",
                ],
                "step order changed",
            )
            require(not hasattr(WORKFLOW, "paths"), "route tiers required")
            return "survey_inputs -> draft_design -> review_gate -> render_deliverable; no tiers/intents"

        capability("ordered_workflow", workflow_contract)

        def execute_and_persist():
            require(not (root / ".git").exists(), "fixture unexpectedly uses Git")
            state_path = json_record_path(
                root,
                run_id,
                base_dir=".aek/runs",
                filename="state.json",
            )
            evidence_path = json_record_path(
                root,
                run_id,
                base_dir=".aek/runs",
                filename="evidence.json",
            )
            brief = root / "brief.txt"
            brief.write_text(
                "Design a calm vocabulary review screen.\n", encoding="utf-8"
            )
            state = {
                "run_id": run_id,
                "workflow": WORKFLOW.name,
                "phases": [build_phase_record(step) for step in WORKFLOW.steps],
            }
            save_json_state(root, state_path, state, validator=validate_state)
            check = None
            # Deliberately small manual dispatcher: Base supplies records and
            # progress, but does not invoke pack step implementations for us.
            for step in WORKFLOW.steps:
                state = load_json_state(root, state_path, validator=validate_state)
                require(
                    summarize_workflow_progress(state)["next_step"] == step.id,
                    "order violation",
                )
                if step.id == "survey_inputs":
                    require(
                        "vocabulary" in brief.read_text(encoding="utf-8"),
                        "brief missing intent",
                    )
                    refs, inputs = ["brief.txt"], {"brief.txt": sha256_file(brief)}
                elif step.id == "draft_design":
                    draft = root / "draft.txt"
                    draft.write_text(
                        "Intent: "
                        + brief.read_text(encoding="utf-8")
                        + "Layout: one word, reading hint, then reveal action.\n",
                        encoding="utf-8",
                    )
                    refs, inputs = ["draft.txt"], {"brief.txt": sha256_file(brief)}
                elif step.id == "review_gate":
                    # A real deterministic check, not an invented semantic approval.
                    import shlex

                    code = (
                        "from pathlib import Path; "
                        "s=Path('draft.txt').read_text(encoding='utf-8'); "
                        "raise SystemExit(0 if 'Intent:' in s and 'Layout:' in s else 1)"
                    )
                    check = execute_deterministic_check_entry(
                        root,
                        {
                            "id": "draft-structure",
                            "kind": "document-structure",
                            "command": f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}",
                        },
                        required=True,
                        inputs_fingerprint={"draft.txt": sha256_file(draft)},
                    )
                    require(
                        check["status"] == "PASS" and check["exit_code"] == 0, check
                    )
                    refs, inputs = (
                        ["evidence.json#draft-structure"],
                        {"draft.txt": sha256_file(draft)},
                    )
                else:
                    require(
                        check is not None and check["status"] == "PASS",
                        "review required",
                    )
                    artifact = root / "deliverables" / "design.txt"
                    artifact.parent.mkdir()
                    artifact.write_text(
                        draft.read_text(encoding="utf-8"), encoding="utf-8"
                    )
                    refs, inputs = (
                        ["deliverables/design.txt"],
                        {"draft.txt": sha256_file(draft)},
                    )
                mark_phase_completed(
                    state, step.id, inputs_fingerprint=inputs, evidence=refs
                )
                save_json_state(root, state_path, state, validator=validate_state)

            semantic = [
                {"id": "aesthetic-review", "required": False, "status": "NOT_RUN"}
            ]
            evidence = {
                "run_id": run_id,
                "workflow": WORKFLOW.name,
                "artifacts": [
                    {"path": "deliverables/design.txt", "sha256": sha256_file(artifact)}
                ],
                "deterministic": [check],
                "semantic": semantic,
                "overall_status": aggregate_overall_status(
                    [check], semantic, [], stale=False
                ),
            }
            save_evidence_file(
                root, evidence_path, evidence, validator=validate_evidence
            )
            require(
                load_evidence_file(root, evidence_path, validator=validate_evidence)
                == evidence,
                "evidence roundtrip differs",
            )
            progress = summarize_workflow_progress(
                load_json_state(root, state_path, validator=validate_state)
            )
            require(
                progress["all_steps_completed"] and progress["completed_steps"] == 4,
                progress,
            )
            require(evidence["overall_status"] == "PASS", evidence)
            require(not (root / ".aek/tasks").exists(), "task path leaked")
            return ".aek/runs/design-001/{state,evidence}.json; 4 completed; file+SHA256; structure=PASS; aesthetics=NOT_RUN"

        capability("state_evidence_non_git", execute_and_persist)

        def validation_and_containment():
            state_path = json_record_path(
                root, run_id, base_dir=".aek/runs", filename="state.json"
            )
            invalid = load_json_state(root, state_path, validator=validate_state)
            invalid["phases"][0]["id"] = "unknown-step"
            try:
                save_json_state(root, state_path, invalid, validator=validate_state)
            except SchemaValidationError:
                pass
            else:
                raise AssertionError("pack state validator was ignored")
            with tempfile.TemporaryDirectory() as outside:
                (root / ".aek/runs/escape").symlink_to(
                    outside, target_is_directory=True
                )
                try:
                    json_record_path(
                        root, "escape", base_dir=".aek/runs", filename="state.json"
                    )
                except ValueError:
                    pass
                else:
                    raise AssertionError("symlink escape accepted")
            return "invalid custom step rejected; run-directory symlink escape rejected"

        capability("validation_containment", validation_and_containment)

        def adapter_rules():
            cfg = load_project_config(root, rules_lines=RULES_LINES)
            expected = "\n".join((BEGIN_MARKER, *RULES_LINES, END_MARKER))
            require(render_agents_block(cfg) == expected, "fixture rules differ")
            agents = root / "AGENTS.md"
            agents.write_text("User-owned instructions.\n", encoding="utf-8")
            adapter = GenericAdapter()
            adapter.apply_sync(cfg, root)
            require(expected in agents.read_text(encoding="utf-8"), "block missing")
            require(
                agents.read_text(encoding="utf-8").startswith(
                    "User-owned instructions.\n"
                ),
                "user content lost",
            )
            require(
                adapter.apply_sync(cfg, root).unchanged == ["AGENTS.md"],
                "sync not idempotent",
            )
            require(
                any(d.level == "ok" for d in adapter.doctor_check(cfg, root)),
                "doctor failed",
            )
            return "exact fixture block; user text preserved; sync idempotent; live agent UNVERIFIED"

        capability("adapter_pack_rules", adapter_rules)

        def import_guard():
            for name in ("aek.packs", "aek.packs.engineering"):
                try:
                    importlib.import_module(name)
                except ModuleNotFoundError as exc:
                    require(
                        "spike import guard" in str(exc),
                        "guard did not cause rejection",
                    )
                else:
                    raise AssertionError(f"{name} was importable")
            require(
                not any(
                    n == "aek.packs" or n.startswith("aek.packs.") for n in sys.modules
                ),
                "pack module was loaded",
            )
            return "all aek.packs imports blocked before Base/fixture imports; guard self-check passed"

        capability("engineering_import_blocked", import_guard)

    return int(bool(failed))


if __name__ == "__main__":
    if sys.argv[1:] == ["--isolated-child"]:
        raise SystemExit(isolated_demo())
    if sys.argv[1:]:
        raise SystemExit("usage: run_demo.py [--isolated-child]")
    print(
        f"ENV {json.dumps({'python': sys.version.split()[0], 'executable': sys.executable, 'PYTHONPATH': os.environ.get('PYTHONPATH')}, sort_keys=True)}",
        flush=True,
    )
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--isolated-child"], check=False
    )
    raise SystemExit(result.returncode)

# Evaluation pilot protocol

Use a dedicated fixture repository or pinned revision. Store its prompt, expected
change scope, grader command and hidden inputs under operator control. Use an
external grader for each security-sensitive or adversarial task. Treat an in-process
test runner that imports candidate code as a correctness check under cooperative
conditions. A candidate loaded into the grader's process shares that process's authority.

| Task type | Fixture or starting point | Independent acceptance |
| --- | --- | --- |
| Greenfield | A starter repository with an interface specification and no solution | Hidden interface and edge-case checks against the resulting executable |
| Brownfield | `brownfield-billing` | Existing smoke tests plus hidden compatibility and behavior checks |
| Defect fixing | `py-textstats` | Pinned public regression tests and private normalization cases |
| Refactoring | Pinned small service or library with a brownfield implementation | Differential behavior and API compatibility checks against a clean baseline |
| Security-sensitive | Synthetic path or policy validation fixture | Black-box negative and positive behavior from an operator-controlled process |

Pin the agent, model, fixture revision, run image ID, permission mode, task prompt,
time limit and turn limit where supported. Pin the grader dependency versions. Set
`grader_guard_paths` for any additional repository grader inputs. The harness protects
common test runner configuration, hidden destinations, and existing test paths outside
the task's explicitly expected paths. When the task asks for tests to be edited,
keep its acceptance oracle in a separate operator-controlled file. The native agent
and AEK agent receive the same prompt and limits. The AEK arm receives the documented
AEK projections. The harness rotates the starting arm across repeated trials.

**Blocker (MAJ-1):** the current grader checks the acceptance command's exit code
only; an agent can forge a hidden-acceptance PASS by shadowing the test runner or
exiting at import time, with no protected input changed. Do not run a live paired
pilot until the grader requires positive confirmation from the hidden oracle and
runner shadowing is prevented. See `HARDENING-REPORT.md` (W05).

Verify each grader on a reference solution and an intentionally incorrect solution
before the pilot. Use at least three trials per arm per task and archive all outcomes.
Publish the counts of infrastructure failures, incomplete evidence, hidden acceptance
failures, rework required and gate disagreements with their denominators. Classify gate
PASS and FAIL as reported by the arm. Judge acceptance and regression independently.
Missing telemetry stays unknown. Compare cost and tokens on matched pairs with observed
telemetry. Treat rework required as a failed graded task requiring another attempt.
Actual edits across multiple attempts are a separate measure.

Start with five tasks, one per row, and three trials per arm for 30 total trials. Use a
120-second cap per trial and obtain a model spend limit before scheduling a live pilot.
Use fresh output directories and retain `eval-run.json`, the summary and the Markdown
report. Review paired outcomes by task and record intervals and missing observations
before drawing a productivity conclusion.

The current Docker evaluation boundary is offline. An API-backed pilot requires a
separately provisioned isolated execution environment with operator-scoped model access
and an explicit credential boundary. Host runs are for operator-trusted fixtures.

The ten-trial plumbing smoke is reproducible with
`AEK_TEST_DOCKER_PILOT_IMAGE=sha256:<local-image-id> PYTHONPATH=src python -m pytest -q tests/test_eval_smoke_pilot.py`.
Build the local Linux image from `tests/fixtures/eval-sandbox.Dockerfile` and use
`docker image inspect --format '{{.Id}}' <tag>` to obtain its ID. The smoke uses a deterministic actor and a 15-second agent and
grader limit. It exercises no model API and draws no effectiveness conclusions.

A gate disagreement compares a reported gate verdict to the fixture's independent
acceptance outcome. A gate can also enforce workflow or governance criteria that the
fixture does not measure. Inspect disagreement cases before labeling a gate defect.

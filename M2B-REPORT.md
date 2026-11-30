# M2 Lane B run engine

`aek run` executes an ordered workflow from a resolved pack. The engine
uses Base's deterministic runner, SHA-256 helpers, and atomic JSON state
and evidence writes. Each run keeps its state, step evidence, and writer
lock under `.aek/runs/<run-id>/`. `aek run-status` reads the last persisted
snapshot. The pack state validator runs on writer reads and writes, and the
pack evidence validator runs before a step's evidence is committed.

## Pack author contract

- IDs beginning with `agent-` and `decision-` use the corresponding
  built-in handlers. `tool-` and unprefixed IDs dispatch as tools.
- `RunStepSpec` extends Base's `StepSpec` with project-relative input files
  and an optional shell command. `required_evidence` declares output file
  paths. For a decision it adds existing artifacts to the review set.
- Tools require either a command or a handler keyed by step ID.
  Agent steps wait for declared output files. Decision steps wait for an
  explicit decision. Pack callbacks may perform additional checks on either
  kind after its prerequisite is satisfied. They receive `StepContext` and
  return `StepResult` with file fingerprints, evidence refs, gate statuses,
  and an exit code. The engine checks the claimed fingerprints, hashes
  declared artifacts itself, and requires PASS for every declared gate.
  Gates supplied by the built-ins are `deterministic` for commands and
  `human` for approval. Pack authors should declare known inputs so the
  engine can detect changes during execution.
- Preflight resolves primary and per-step skills by looking for
  `skills/<id>/SKILL.md` in the pack, the project's `.aek/skills/` staging
  directory, or AEK's bundled skills.
- Resume reuses a completed step when its inputs, outputs, and saved evidence
  match. The first mismatch invalidates that step and the suffix. The
  invalidation reason persists after a successful rebuild. On a stale agent
  handoff, each affected output must have fresh content before resuming.
- Decisions bind the step's declared review files and the preceding steps'
  output files to the recorded identity, timestamp, and SHA-256 digest.
  Approval allows a subsequent invocation to continue. Rejection is terminal.
  A pack version, workflow specification, or AEK version change requires a
  new run ID. Pack authors should bump their pack version when handler
  behavior changes.

## CLI

Successful command processing prints a JSON run snapshot with `run_id`,
`status`, `steps`, `stop_step`, and `stop_reason`. Preflight and lock
errors go to stderr with code 1.

| `aek run` result | Exit code |
| --- | ---: |
| `completed` | 0 |
| `failed` | 1 |
| `awaiting_agent` | 2 |
| `blocked_on_decision` | 3 |
| `rejected` | 4 |

`run-status` and `decide` exit 0 when they successfully read state or record
a decision, including a rejection. A subsequent `run` reports rejection
with code 4.

## Verification

- **PASS** targeted run and CLI tests, `21 passed, 1 warning in 0.69s`.
- **PASS** Ruff on the four Python files changed here, `All checks passed!`.
- **PASS** `mypy src/aek --ignore-missing-imports`, `Success: no issues found in 41 source files`.
- **PASS** full repository suite on Python 3.14, `116 passed, 1 warning in 81.83s (0:01:21)`.
  The total includes the 95 existing tests and 21 Lane B tests.

Both pytest runs reported the installed `pytest_asyncio` plugin's
`asyncio.get_event_loop_policy` deprecation warning.

Commands are run from the worktree root using the requested framework Python.

```sh
zsh -l -c 'eval "$(fnm env)" && export PYTHONPATH=src && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest tests/test_runs_engine.py tests/test_cli_run.py -q'
zsh -l -c 'eval "$(fnm env)" && export PYTHONPATH=src && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -q'
```

The CLI tests supply an in-memory resolver using the shared interface.
Lane A loader integration, live agent execution, authenticated reviewer
identity, and the OS/Python CI matrix remain outside this lane's verification.
An interrupted command or handler may be retried and should tolerate partial
side effects. Base state primitives required no changes.

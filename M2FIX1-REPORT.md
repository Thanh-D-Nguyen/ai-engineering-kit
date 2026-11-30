# M2 Fix Lane 1 report

Working branch `codex/aek-m2-fix1`, based on `9f228fc`. Findings are from the review at `64afbba`.

## Findings

- **P1-1.** The engineering config validator checks `packs` against the Base selector schema and checks the remaining fields against the frozen v1 schema. `sync` and `doctor` use registry rules and skill names. For an external-only selection, these adapter commands accept a Base project config. `plan`, `verify`, and `status` check for an enabled engineering pack before resolving packs or reading task state.
- **P1-1 skill delivery.** `sync` stages manifest-declared skill files in the existing skill-capable adapter directories. It uses the managed-skill marker, preflights conflicts, and includes the skill projections in dry-run output. The CLI regression covers staging with Antigravity and Codex, idempotence, doctor diagnostics, and preservation of a user-owned skill.
- **P2-1.** A Base config without `packs` returns before registry resolution. The run commands still resolve the implicit bundled engineering pack through their existing registry call. The engineering manifest rules omit the hard-coded skill selection.
- **P3-3.** The registry rejects engine handler lookup for an engineering workflow and directs users to `aek plan` and `aek verify`. The run command and engine files were outside this lane's edit scope.

## Reviewer reproduction

On macOS with framework Python 3.14.7 and `PYTHONPATH` pointing to `src`, copied `examples/fixture-design` into a temporary project, ran `python3.14 -m aek init -C "$project" --adapter generic --no-sync`, and appended:

```yaml
packs: [{id: aek-engineering}, {id: fixture-design, path: fixture-design}]
```

| Command | Before at `9f228fc` | After |
| --- | --- | --- |
| `aek sync -C "$project"` | **FAIL**, rc 1. `Additional properties are not allowed ('packs' was unexpected)`. | **PASS**, rc 0. `changed=['AGENTS.md']`. The file contained `## Fixture design pack` on line 5. |
| `aek status -C "$project"` before planning | **FAIL**, rc 1. Same schema error. | **PASS** for the fresh-project case, rc 1. `No AEK tasks exist yet. Run 'aek plan' first.` |
| `aek doctor -C "$project"` | **FAIL**, rc 1. `[ERROR] config` with the same schema error. | **PASS**, rc 0. `[OK] config` and `[OK] generic:AGENTS.md`, with a valid 950-byte rules block. |
| `aek plan -C "$project" --task lane1` and `aek status -C "$project" --task lane1` | **NOT_RUN**. | **PASS**, rc 0 for each. Status reported task `lane1`, workflow `feature`, and evidence state `NOT_RUN`. |

For P2-1, ran both the archived `7cdc6bf` source and the working source with a meta-path finder blocking `aek.packs*`, using the same Base config with `profile: studio`, `workflows: [basic-design]`, `skills: [design-review]`, and no `packs` key. **PASS**. Both loaded and rendered, and `cmp` returned 0 for the 343-byte rules block.

For P3-3, `aek run --run lane1 --workflow aek-engineering:feature` returned rc 1 before the fix with `Step 'understand' has no handler or declared command.` After the fix it returned rc 1 with `aek-engineering workflows run via 'aek plan' and 'aek verify'.` The regression test covers implicit and explicit engineering selection and checks that no run directory is created.

## Verification

All local checks used a login shell, framework Python 3.14.7, and `PYTHONPATH=src`.

| Check | Result |
| --- | --- |
| `pytest -q` | **PASS**. 155 passed, 1 warning in 89.40s. |
| `pytest -q --tb=short tests/test_config_packs.py tests/test_packs_loader.py tests/test_cli_packs.py tests/test_v1_compat.py tests/test_cli_run.py` | **PASS**. 51 passed, 1 warning. |
| `ruff check src` | **PASS**. `All checks passed!` |
| `mypy src` | **FAIL**. One `arg-type` error in 43 source files. The engineering wrapper callback signature differed from `PolicyResolver`. |
| `mypy src/aek/packs/engineering/config.py` and `ruff check src/aek/packs/engineering/config.py` after aligning the callback signature | **PASS**. `Success: no issues found in 1 source file` and `All checks passed!` |
| `pytest -q tests/test_config_packs.py tests/test_cli_packs.py tests/test_v1_compat.py` after aligning the callback signature | **PASS**. 16 passed, 1 warning. |
| `git diff --check` | **PASS**. Exit 0 with no output. |
| CI and live agent sessions | **NOT_RUN**. |

The full checks were each invoked once per lane instructions. The full pytest and Ruff runs started before the callback signature correction. The corrected file and affected tests passed the targeted checks above. The pytest warning was a `pytest_asyncio` dependency deprecation on Python 3.14.

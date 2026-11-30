# M2 Lane A — pack registry and project config

Implemented G1 and G2 on `codex/aek-m2-packs` from `7cdc6bf`. Base can
load a trusted local pack selected in `.aek/project.yaml`, validate its
manifest and exports, and rehydrate adapter rules on config reload.

## Interface

- `aek.core.packs` exposes `PackManifest`, `ResolvedPack`,
  `load_pack_manifest(pack_dir)`, `resolve_pack(pack_dir)`,
  `resolve_enabled_packs(root, config)`, and `ENGINEERING_PACK_DIR`.
  Parsed references use `module:ATTR` and skill paths resolve to absolute
  `SKILL.md` paths. The loader validates file containment, compatibility,
  export types, and duplicate IDs. The registry checks the configured
  workflow names before importing pack code. Validation errors use
  `SchemaValidationError`.
- `packs: [{id: fixture-design, path: fixture-design}]` selects an external
  pack directory within the project. An entry with `id: aek-engineering`
  selects the bundled pack and takes no path. Plain Base loads default to
  the bundled pack when `packs` is omitted. An explicit empty list selects
  zero packs. Rules concatenate in selection order. `resolve_packs=False`
  provides a validated raw load without importing selected packs.
- For pre-registry callers supplying validation, policy resolution, or
  rules, an omitted `packs` field preserves their existing load behavior.
  This includes the legacy engineering wrapper and the standalone Base
  consumer with engineering imports blocked. An explicit selection takes
  precedence over injected rules in the Base loader.
- Module names resolve relative to the pack directory and use directory-scoped
  cache keys. The loader adds the directory to `sys.path` during import.
  Manifest fields and references are checked on each resolution, with normal
  Python module caching within a process. Compatibility ranges support comma-
  separated numeric comparisons (`>=`, `<=`, `>`, `<`, `==`, `!=`)
  using two- or three-component versions.
- The engineering manifest exports the existing STANDARD route as a
  `WorkflowSpec` for each of feature, bugfix, and reverse-engineering.
  Legacy engineering commands continue using their existing routing and
  project-specific rules renderer.
- The synthetic `examples/fixture-design` pack exports `basic-design`,
  rules, a review skill, state and evidence validators, and four handlers.
  With Lane B's engine, a project containing `brief.txt` can run
  `aek run --workflow fixture-design:basic-design --run demo`. The pack
  writes `draft.txt`, `draft-review.json`, and `deliverables/design.txt`.
  The structural review executes through Base's deterministic runner.
  Aesthetic review is recorded as NOT_RUN.

## Verification

Commands ran from the worktree root using the requested login shell and
Python 3.14 environment.

```sh
zsh -l -c 'eval "$(fnm env)" && export PYTHONPATH=src && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest tests/test_v1_compat.py -q'
zsh -l -c 'eval "$(fnm env)" && export PYTHONPATH=src && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest tests/test_packs_loader.py tests/test_config_packs.py -q'
zsh -l -c 'eval "$(fnm env)" && export PYTHONPATH=src && /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pytest -q'
```

- **PASS** v1 compatibility target, `6 passed, 1 warning in 14.08s`.
- **PASS** Lane A acceptance targets, `33 passed, 1 warning in 0.35s`.
- **PASS** full suite, `128 passed, 1 warning in 82.20s (0:01:22)`
  (95 existing tests and 33 new tests). The warning was the
  `pytest_asyncio` deprecation of `asyncio.get_event_loop_policy`.
- **PASS** Ruff on Lane A Python files, `All checks passed!`.
- **PASS** `mypy src/aek --ignore-missing-imports`,
  `Success: no issues found in 42 source files`.
- **PASS** temporary source overlay of Lane B's CLI and engine from
  `03c0752344fcd4acca3e2c77520f6267c4576127`. The probe printed the following.

  ```text
  PASS four steps, resume reuse, brief-change rerender, engineering import blocked
  PASS malformed draft emits FAIL and a nonzero exit
  PASS persisted review gate; aesthetic review NOT_RUN
  PASS combined CLI returned completed
  ```

- **FAIL** bundled manifest in built wheel. `pip wheel --no-deps
  --no-build-isolation` built `aek-0.1.0-py3-none-any.whl` from a Git archive.
  ZIP inspection and direct resolution from the unpacked wheel confirmed the failure.

  ```text
  FAIL wheel manifest included: False
  FAIL wheel engineering registry exit 1
  SchemaValidationError: Cannot read pack.yaml: [Errno 2] No such file or directory
  ```

## Scope boundary

Wheel support requires an out-of-lane `pyproject.toml` edit to include
`pack.yaml` as package data for `aek.packs.engineering`. The registry works
from the checkout. The wheel failure applies to the bundled registry and to
plain Base config loads that use its implicit selection.

External rules were verified through Base config and the Generic adapter's
sync and doctor APIs. The legacy engineering CLI config wrapper still uses
its frozen project schema, so this lane does not enable external pack
selection through legacy CLI sync or doctor commands. Pack skill projection,
run-engine code, CI, and live adapter use were outside Lane A. CI and live
adapter verification are **NOT_RUN**.

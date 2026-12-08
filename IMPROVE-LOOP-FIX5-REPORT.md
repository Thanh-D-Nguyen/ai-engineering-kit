# Improve-loop Fix 5

The fix for Claude's round-four verdict is on `claude/improve-loop`, based on `9a9300b`.
Containment is implemented in `7be8420`. Isolated Python dependency handling and the runbook
clarification are in `13c434f` and `4c8efb9`. The independent Claude verdict, merge, and CI are pending.

## R4-M1 · Held-out containment

The shared held-out path check compared lexical prefixes after `Path.resolve()`. APFS could
preserve a firmlink or Unicode-normalization alias in that result. An absent output directory
could therefore look external even when its existing ancestor was the checkout itself.

The check now strictly resolves worktree roots and the existing portion of each held-out path.
It compares NFC-normalized, case-folded components and checks the existing ancestor chain
against each Git worktree's device and inode. A prospective output retains its missing suffix
only after its existing prefix is verified. Inspection of the original components also rejects
a symlink that disappears when `..` is resolved. Lookup errors produce the generic held-out
refusal. Store reads, run files and sidecars, fixture inputs, eval outputs, and quarantine use
the shared worktree boundary check.

## R4-m1 and R4-n1 · Isolated Python and version matching

Python `-I` suppressed dependencies supplied through `PYTHONPATH` or user site-packages.
Setup and the CLI shim now use the same isolated entry script. It imports AEK from the package
snapshot before restoring the evaluator's dependency paths. This preserves dependencies that
share an install directory with the evaluator's AEK package.
The subprocess ignores the fixture working directory and runner-supplied `PYTHONPATH`.
The evidence comment and runbook now state that compared runs and noise provenance require
the same `aek_version`.

## Verification

All local macOS commands used a login shell with `PYTHONPATH=src`. Git was `2.54.0`.

| Check | State | Output |
| --- | --- | --- |
| `PYTHONPATH=src python3 -m pytest -q --tb=short`, Python 3.14.7 | PASS | `360 passed, 1 warning in 274.67s (0:04:34)` |
| Eight new tests in a clean `9a9300b` export, Python 3.14.7 | FAIL (expected) | `8 failed, 25 deselected, 1 warning in 3.72s` |
| Same eight tests on the fix, Python 3.14.7 | PASS | `8 passed, 25 deselected, 1 warning in 4.24s` |
| Shared dependency test on the intermediate `13c434f`, Python 3.14.7 | FAIL (expected) | `1 failed, 1 warning in 2.63s` |
| Focused tests plus the existing CLI destination control, Python 3.11.15 | PASS | `9 passed, 24 deselected in 4.84s` |
| Same focused selection in a Linux Python 3.12 container | PASS | `6 passed, 3 skipped, 24 deselected in 1.49s` |
| `ruff check src tests` | PASS | `All checks passed!` |
| `mypy src/aek` | PASS | `Success: no issues found in 60 source files` |
| `git diff --check 9a9300b..4c8efb9` | PASS | Exit 0, empty output |

The baseline firmlink store, NFD output, symlink cancellation, case and Unicode, directory
identity, and lookup-error tests all failed because the check accepted the path. The baseline
end-to-end CLI test created the synthetic output directory in the checkout. The fixed CLI
returned the generic refusal and left the directory absent. The virtual-environment test failed
on the baseline at `ModuleNotFoundError: No module named 'yaml'` during setup. On the fix it
completed setup and captured `aek --version` from the shim. The shim imported PyYAML from the
directory it shared with AEK, even with a fixture module on the runner's `PYTHONPATH`. The
intermediate commit filtered out that shared directory and failed the import location check.
The two APFS firmlink cases and the native APFS NFD case skipped on Linux.
The Python 3.14 warning was the pytest-asyncio event loop policy deprecation.

## NOT_VERIFIED

- Independent Claude verdict and exact-commit GitHub Actions OS and Python matrix are NOT_RUN.
- Native Windows shim invocation, junctions, `subst`, and short names, Linux bind mounts, and
  HFS+ aliases were not exercised. Name comparison is deliberately case-insensitive across
  filesystems. The tests cover a static layout under the existing trusted-operator model.
- Live proposer and paired model runs, real held-out curation, a model-backed critic, and the
  design pack's SSH-tag verifier are outside this round's verification.

AEK-IMPROVE-FIX5-DONE 4c8efb9

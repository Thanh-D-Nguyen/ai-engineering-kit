# Improve-loop Windows CI fix

Branch `fix/improve-loop-windows` starts at `47d8e21`. The regression first
appeared in [CI run 47973506533](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47973506533)
on `aee417d`. Both Windows pytest jobs failed and the four Ubuntu and macOS
jobs succeeded. The GitHub API returned HTTP 403 for historical job logs.

## Failure clusters

| Cluster | Root cause | Fix and files |
| --- | --- | --- |
| Dirty paths at apply | The fixture committed platform-native CRLF, then `Env.diff` restored the working file through universal-newline read and LF write. Git correctly detected different bytes. | Initialize fixture text with LF and restore the original bytes after generating a diff. The dirty-path refusal still runs. `tests/conftest.py`, `tests/test_improve_loop.py` |
| File modes | The fixture's dirty LF rewrite was staged by `git update-index --chmod=+x` along with the mode. The Windows text pipe rewrote the patch hunks to CRLF and Git failed to construct a candidate before the production mode check ran. | Preserve patch bytes through Git's pipes. Run the mode regression with `core.filemode=false` and stage the executable mode explicitly. The gate still verifies Git's old and new tree modes. `src/aek/improve/gitops.py`, `tests/test_improve_loop.py` |
| Tree digest | The LF restoration changed the bytes compared with HEAD. A checkout with Git's CRLF conversion can cause the same mismatch between the running package and its committed blobs. | Preserve the fixture bytes and request LF for checked-out AEK package text. The digest continues to hash the actual bytes and repo-relative POSIX names. `.gitattributes`, `tests/test_improve_loop.py` |
| Removal proposals | A CRLF preimage and LF rewrite made Git report additions for retained lines. Text-mode stdout then discarded literal carriage returns from the hunk. | Build functional fixtures with consistent LF, send and receive explicit UTF-8 bytes, and test literal CRLF pruning and reversal against real Git trees. `tests/conftest.py`, `tests/test_improve_loop.py`, `src/aek/improve/gitops.py` |

Git for Windows can run the shell hooks with an LF shebang. Hook fixtures
now write LF, supply POSIX-style hook paths, and run the commit-message
rollback check on Windows. The
directory redirect check uses a Windows junction on NTFS and a symlink
on POSIX, and the production boundary rejects either. No new skips or
expected failures were added.

Git's tree paths already use POSIX separators, and the filesystem digest
uses `Path.as_posix()` for the same keys. The proposal path parser requires
POSIX separators and the protected-path lookup already ignores case. The
baseline simulations reproduced the failures without modifying those
comparisons.

## Verification

- **FAIL on baseline under simulated Windows newline behavior.** With only
  CRLF fixture writes and CRLF stdin translation injected into `47d8e21`,
  the post-apply rollback, Git mode, package digest, and pruning tests
  reproduced the four failure clusters. The new literal-CRLF regression
  also failed against the baseline Git helper because it discarded the CR
  bytes in Git's diff output.
- **PASS on macOS.** Eight focused cases passed on Python 3.11.15 and
  3.14.7. A fresh checkout with `core.autocrlf=true` retained LF in package
  text and produced an on-disk package digest equal to the Git-tree digest.
  A separate whole-file removal and rollback restored the original CRLF
  worktree bytes and clean status with `core.autocrlf=true` and
  `core.filemode=false`.
- **PASS on macOS Python 3.14.7.** From a login shell,
  `PYTHONPATH=src python3 -m pytest -q` reported
  `361 passed, 1 warning in 244.06s` after the final fixture edits.
  The warning was from pytest-asyncio.
- **PASS on macOS.** `PYTHONPATH=src python3 -m ruff check src tests/conftest.py tests/test_improve_loop.py`
  reported `All checks passed!`. `PYTHONPATH=src python3 -m mypy src/aek --ignore-missing-imports`
  reported `Success: no issues found in 60 source files`.

The host's global pre-push hook first failed collection without
`PYTHONPATH`. On retry its fixture Git commands inherited the linked
worktree's Git environment and wrote into the fix branch and shared Git
configuration. The push was stopped, the verified fix commit and shared
configuration were restored, and `main` retained its original commit
and untracked files. The branch push used the hook's per-command
`ECC_SKIP_PREPUSH=1` override after the full local verification.

## Branch CI

[CI run 47976984547](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47976984547)
on code commit `0971ee0` passed Ubuntu and macOS on Python 3.11 and 3.13.
Both Windows jobs passed Ruff and mypy and failed the pytest step. GitHub
also returned HTTP 403 for this run's detailed logs. Temporary pytest
annotations were added for
[diagnostic run 47978437282](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47978437282).

Both Windows jobs annotated the same two remaining CRLF writes in
`tests/test_improve_loop.py`. The retry test wrote CRLF while restoring a
tracked LF file, so the dirty-path check correctly refused the retry. The
outcome test wrote CRLF while restoring an LF evaluation, changing its
approved SHA-256 and preventing the test from reaching the signed noise
floor check. The retry and outcome tests now restore the worktree file,
evaluation, and noise snapshot byte-for-byte. Both failures reproduced
locally by injecting Windows newline behavior into the first fix and
both updated tests passed locally on Python 3.11.15. The diagnostic
workflow edits were removed for the final CI run.

[Final code run 47979865346](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47979865346)
tested `2a27e98` with the original workflow. All six jobs completed
successfully.

| Runner | Python 3.11 | Python 3.13 |
| --- | --- | --- |
| Ubuntu | [PASS](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47979865346/job/147186267835) | [PASS](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47979865346/job/147186267501) |
| macOS | [PASS](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47979865346/job/147186267905) | [PASS](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47979865346/job/147186267809) |
| Windows | [PASS](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47979865346/job/147186267927) | [PASS](https://github.com/Thanh-D-Nguyen/ai-engineering-kit/actions/runs/47979865346/job/147186267801) |

## NOT_VERIFIED

- Independent Claude review and coordinator verification on a future
  merge commit.
- Read-only or exclusively opened NTFS files during apply or rollback.
  The failure clusters reproduced without either condition.
- Live proposer, long-horizon drift, real held-out curation, and the
  design-pack approval verifier were outside this Windows repair.

AEK-IMPROVE-WINDOWS-DONE 2a27e98 47979865346

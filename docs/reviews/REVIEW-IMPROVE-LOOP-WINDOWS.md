# Review: improve-loop Windows CI fix (`47d8e21..bca4006`)

**Verdict: PASS-WITH-NOTES**

Reviewer: Claude Opus 5.5 (independent). Implementer: Codex. Reviewed at detached `bca4006`
(code commit `2a27e98`). No production code or tests were edited.

The fix is correct and narrowly scoped. No assertions were weakened. No skips, xfails, or gate
bypasses were added. One Windows skip was removed. The production gates are unchanged except
for the new junction rejection: dirty-path refusal, Git-reported mode gate, tree digest, and
removal pruning/rollback. Windows CI ran the key new and changed tests and they passed. None
were skipped. The notes below are hardening and documentation items. None blocks the merge.

## Findings

### minor

**m1: the reparse-point check rejects only junctions (`IO_REPARSE_TAG_MOUNT_POINT`).**
`src/aek/improve/gitops.py:23` and `src/aek/improve/gitops.py:127`.
Symlinks are covered separately by `S_ISLNK`, which is true on Windows only for
`IO_REPARSE_TAG_SYMLINK`. Other *name-surrogate* reparse tags pass the check and are then
treated as directories. One example is the WSL symlink tag `IO_REPARSE_TAG_LX_SYMLINK`
(`0xA000001D`). Win32 usually cannot traverse an LX symlink, so a write through one is more
likely to fail than to redirect. Exploitability is therefore low.
Suggested hardening: reject when `st_reparse_tag & 0x20000000` is set
(`IsReparseTagNameSurrogate`). Do not reject every `FILE_ATTRIBUTE_REPARSE_POINT`, because
cloud-sync placeholders such as OneDrive use non-surrogate tags and would be refused wrongly.
POSIX safety is confirmed. On macOS Python 3.14.7, `stat.IO_REPARSE_TAG_MOUNT_POINT` does not
exist, so `_MOUNT_POINT_TAG` is `None`. POSIX `stat_result` also has no `st_reparse_tag`, so the
comparison is `0 == None`, which is always False. A missing attribute can never compare equal.
Windows Python 3.8+ `lstat` opens junctions without following them and reports
`st_reparse_tag`, so the new branch is the one that fires there.

**m2: `.gitattributes` protects only new checkouts.** `.gitattributes:3`.
`src/aek/** text=auto eol=lf` is the right scope. It covers 78 files: 60 `.py`, 8 `.json`,
6 `.md`, and 4 `.yaml`. All are `i/lf w/lf` and there are no binaries. `text=auto` would leave a
binary file alone anyway. I confirmed it fixes the digest invariant (see Verified). Two limits:
- An existing Windows clone checked out before this commit keeps its stale CRLF files under
  `src/aek` until those files are re-checked out. Its on-disk `package_digest` will not match
  `package_digest_at(HEAD)`.
- A new CRLF file added under `src/aek` is normalized to an LF blob while the disk copy stays
  CRLF. The digest mismatches until the file is re-checked out. This fails closed, but it
  will confuse operators.

Suggest one line in the operator docs or report: after pulling this change on Windows, run
`git rm -r --cached -q src/aek && git reset -q --hard` or re-clone. The report claims the
attribute "guarantees" the invariant. That is true for fresh checkouts only.

**m3: on POSIX the new literal-CRLF test catches the stdout half, not the stdin half.**
`tests/test_improve_loop.py:995`.
The production Windows bug was text-mode stdin translating `\n` to `\r\n` in the patch sent to
`git apply`. On POSIX, old text-mode stdin does no translation. I ran a probe that sends a
CR-preserving patch through base `candidate_tree`/`commit_patch`, and it applied correctly
(`b'keep\r\nkeep too\r\n'`). On base, the test fails on POSIX only at the fixture assertion
`"-delete\r\n" in patch`, because `Env.diff` now uses the production `git_ok` and base
text-mode stdout removed the CR. So the stdin regression is guarded only by the Windows CI
jobs. That is acceptable because Windows is in the matrix, but it should be stated.
Also, the test repo has no `.gitattributes`, so the combination of the `eol=lf` attribute and a
CRLF blob is never exercised.

### nit

**n1: decoding is no stricter than before (Q1).**
`src/aek/improve/gitops.py:31-37`.
The old call used `text=True, encoding="utf-8"` with the default `errors="strict"`, so
non-UTF-8 stdout already raised `UnicodeDecodeError`. Non-encodable input (a lone surrogate
from JSON) already raised `UnicodeEncodeError`. Both are pre-existing and both subclass
`ValueError`, not `LoopError`. The parser also encodes each line, so surrogates fail earlier as
`ValueError`.
The one behavioral change on POSIX is that old text-mode stdout translated `\r\n` and lone
`\r` to `\n` on *all* platforms. I checked every production consumer of stdout:
- `rev-parse` and `head` use `.strip()`.
- `diff-tree -z`, `ls-tree -z`, and `status -z` split on NUL. Paths containing CR are now exact
  where they were previously corrupted.
- `hash-object` uses `.split()`.
- `landed_commits` uses `splitlines()`, which treats `\r\n` and `\r` the same way.

None of them relied on the translation. Git for Windows emits LF, so there is no new
`\r` in Windows output either.

**n2: pre-existing parser difference, not introduced here.** `src/aek/improve/proposal.py:81`.
`parse_unified_diff` uses `str.splitlines()`, which splits on `\r`, `\x0b`, `\x0c`, `\x1c`
through `\x1e`, `\x85`, ` `, and ` `. Git splits on `\n` only. Now that CR bytes reach
Git intact, a hunk line containing a lone `\r` or one of those separators is parsed differently
by AEK and by Git. This fails closed:
- The hunk-count and malformed-line checks reject the proposal, and so does the
  `content_boundary_reasons` path-set equality check against Git's `diff-tree`.
- The parser splits on a superset of Git's separators, so Git can never see a header that the
  parser misses.

Possible follow-up: split on `"\n"` only, to match Git exactly.

**n3: `core.filemode=false` in the mode test is justified, not a weakening.**
`tests/test_improve_loop.py:658`.
Git on Windows already defaults to `false`. Setting it explicitly means the fixture diff has no
worktree mode lines on POSIX either. The production gate still reads Git's
`diff-tree --raw` modes, and the assertion (`"regular non-executable"`) is unchanged.

**n4: report and history accuracy.**
- The report says job logs returned HTTP 403. The logs for run 47979865346 are readable now,
  and I used them below. This does not contradict the report's claim about earlier runs.
- Branch history contains the diagnostic CI commit `9d86b1c` and its revert, folded into
  `2a27e98`. The net diff `47d8e21..bca4006` has no `.github` changes (verified). Consider
  squashing on merge.
- Windows CI on 3.13 reported `357 passed, 4 skipped`. All four skips exist at base
  `47d8e21`: the APFS firmlink/NFD tests, a symlink-capability skip, and the POSIX-modes test.
  None of them is in this diff.

## Answers to the review questions

1. **UTF-8 transport:** no regression. See n1. Strictness is unchanged and no caller depended
   on newline translation.
2. **Junction check:** correct for junctions on Windows and inert on POSIX (verified). Windows
   symlinks are still caught by `S_ISLNK`. Other name-surrogate tags are not covered (m1).
   The check also runs again at apply time (`loop.py:687` calls `_change_set`, which calls
   `content_boundary_reasons`).
3. **`.gitattributes`:** the scope is correct, nothing binary is affected, and the digest
   invariant holds on a fresh `core.autocrlf=true` checkout (reproduced). Existing clones
   are the caveat (m2).
4. **Tests:** across `47d8e21..bca4006` no assertion was removed or loosened, and no
   skip or xfail was added. One `pytest.skip` was removed (`test_r3_m4_...`). The
   literal-CRLF test fails on base (reproduced; see m3 for which half). The junction test
   fails on base by code reading: on base, a junction has `S_ISDIR` true and no
   `S_ISLNK`, so it adds no boundary reason and the proposal would pass. On Windows the
   `"symbolic link"` substring can only come from the new branch, because the mode reason
   says "symlink", not "symbolic link".
5. **Fixture byte restoration:** it is exact (`read_bytes` / `write_bytes` of the
   pre-mutation snapshot). It cannot mask a dirty-path bug: the dirty refusal
   (`match="uncommitted"`) and the `apply_refused` record are still asserted *before* the
   restore. The old `read_text`/`write_text` round trip wrote CRLF on Windows, which really
   was a different file, so the old test was wrong to expect a clean retry. The same applies
   to `evaluation.json` and the noise snapshot.
6. **Report/STATE:** accurate against the diff, the CI runs, and the refs. `main` and
   `origin/main` are at `47d8e21`. `fix/improve-loop-windows` and its origin branch are at
   `bca4006`. The shared repo's local config has no leftover `core.hooksPath`,
   `core.autocrlf`, or `core.filemode` override after the pre-push incident the report
   describes. STATE correctly marks the independent review as NOT_RUN at the time it was
   written.

## Verified myself

- `git diff 47d8e21..bca4006` was read in full. The changes are `.gitattributes`, `gitops.py`,
  `conftest.py`, `test_improve_loop.py`, the report, and STATE. There is no `.github` change.
- `python3 -c "import stat; stat.IO_REPARSE_TAG_MOUNT_POINT"` on macOS Python 3.14.7 raised
  `AttributeError`, so `_MOUNT_POINT_TAG` is `None` on POSIX.
- `git ls-files --eol src/aek` returned 78 entries, all `i/lf w/lf`. `git check-attr -a`
  reports `text: auto` and `eol: lf`.
- Fresh `git clone -c core.autocrlf=true`, checked out at `bca4006`: on-disk
  `package_digest` = `package_digest_at(HEAD)` = `9fab365b…`. The same clone at `47d8e21`
  checked out CRLF files, with disk digest `380c02a7…` ≠ tree digest `e513591c…`. This
  confirms the attribute is necessary and sufficient for fresh checkouts.
- The new `test_git_patch_round_trips_literal_crlf_blob`, run against base `gitops.py` in a
  temp copy, **FAILED** at `assert "-delete\r\n" in patch` (CR removed from stdout).
- A probe sending a CR-preserving patch through base `candidate_tree` and `commit_patch` on
  POSIX applied correctly (the basis for m3).
- Targeted tests at HEAD:
  `PYTHONPATH=src python3 -m pytest -q tests/test_improve_loop.py -k "crlf or linked_parent or git_reported_mode or retryable or fresh_runs or recovery_trailers or hook or removal or digest"`
  gave **14 passed**.
- `gh run view 47979865346`: success, headSha `2a27e98`, all 6 jobs success.
  `gh run view 47981240592`: success, headSha `bca4006`.
- Windows 3.13 job log (147186267801): `test_linked_parent_is_refused_by_the_git_change_set_check`,
  `test_git_reported_mode_is_checked_even_without_mode_headers`,
  `test_git_patch_round_trips_literal_crlf_blob`, and
  `test_r3_m4_apply_undoes_commit_when_recovery_trailers_are_removed` were all **PASSED**,
  not skipped. The summary was `357 passed, 4 skipped`, and all 4 skips are pre-existing.
- Refs and the shared local git config were inspected (see answer 6).

## NOT_VERIFIED

- I did not run the junction, CRLF, or hook tests on a Windows host myself. I relied on the CI
  logs and on code reading for base-failure behavior on Windows.
- Base-commit Windows CI logs (run 47973506533) were not re-read. The 19-failure attribution to
  the four clusters is taken from the report.
- Behavior with non-surrogate or WSL reparse tags (m1) was reasoned, not reproduced.
- Full suite, ruff, and mypy were not rerun. I relied on the coordinator's 361 passed and clean
  lint/type results, plus CI.
- The behavior of an existing, pre-attribute Windows clone (m2) was reasoned, not reproduced on
  Windows.
- Read-only or exclusively locked NTFS files during apply or rollback (also NOT_VERIFIED in the
  report).

AEK-IMPROVE-WINDOWS-REVIEW-DONE PASS-WITH-NOTES

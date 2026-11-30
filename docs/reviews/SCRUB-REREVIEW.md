Verdict: PASS

# Scrub Re-review: verify the F1 fix

- **Reviewer:** Claude Opus (independent, adversarial)
- **Reviewed:** `728eda8` (fix commit), compared against `d05ee4d` (the tip reviewed in `docs/reviews/SCRUB-REVIEW.md` on `main` @ `004b14f`)
- **Convention:** the client name and the harness release codename are never written here. They are called "client name" and "codename", as in the first review.

## Summary

| Check | Result |
| --- | --- |
| 1. F1 resolved (M4d row matches refactor-plan §4 M4) | **PASS** |
| 2. `SCRUB-REPORT.md` §2.2 item 6 records the line-458 change | **PASS** (one cosmetic nit, R1) |
| 3. No regressions (diff scope and residue greps) | **PASS** |

## Check 1: F1 resolved

The new row, `docs/AEK-DESIGN-PACK-PLAN.md` line 458:

> `| M4d | Báo cáo đối chiếu chất lượng theo loại hồ sơ, sai khác được chủ dự án chấp nhận, diễn tập rollback phiên bản gói, như §4 của kế hoạch refactor |`

The cited evidence, refactor-plan §4 M4 (`docs/AEK-BASE-REFACTOR-PLAN.md` line 66):

> `Có báo cáo đối chiếu chất lượng theo từng loại hồ sơ, danh sách sai khác được chủ dự án chấp nhận, bằng chứng diễn tập rollback phiên bản gói và xác nhận nghiệm thu.`

How the row now lines up with M4:

| Element | M4d (line 458) | Refactor M4 (line 66) | Match |
| --- | --- | --- | --- |
| Report | `Báo cáo đối chiếu chất lượng theo loại hồ sơ` | `báo cáo đối chiếu chất lượng theo từng loại hồ sơ` | yes |
| Acceptor | `chủ dự án` | `chủ dự án` | yes |
| Rollback | `diễn tập rollback phiên bản gói` | `bằng chứng diễn tập rollback phiên bản gói` | yes |

- The row is word-for-word the wording the first review suggested.
- The row is a short form of M4: it leaves out `danh sách` and `xác nhận nghiệm thu`. It still points to §4 for the full evidence, the same way it did before, so nothing contradicts M4.
- No legacy-cutover framing is left:
  - `grep -n -E 'người nghiệp vụ|Báo cáo tương đương|Basic Design cũ|Toolkit cũ|entry point mới'` over both plan docs: no output, exit 1.
  - The only `tương đương` left in the design plan is line 277, `G2 Phân lớp tương đương`. That is the equivalence-partitioning test technique, not cutover framing.

## Check 2: `SCRUB-REPORT.md` updated

`SCRUB-REPORT.md` §2.2 item 6 has a new bullet at line 59:

> `- **M4d evidence (line 458):** Reworded to match refactor-plan §4 M4 (quality cross-check report per document type, differences accepted by the project owner, pack-version rollback rehearsal). Fix for finding F1 of the scrub review, applied by the coordinator after that review.`

- The line number, the description and the attribution are accurate.

## Check 3: No regressions

- **Diff scope.** `git diff --stat d05ee4d..728eda8`:
  - 2 files changed, 2 insertions(+), 1 deletion(-).
  - In `docs/AEK-DESIGN-PACK-PLAN.md`, only line 458 (row M4d) changed: 1 line removed, 1 added.
  - In `SCRUB-REPORT.md`, 1 line was added (the §2.2 item 6 bullet above).
  - No other file or line is touched.
- **Residue greps.** All run over `git ls-files` at `728eda8` (174 tracked files):

| Pattern | Result |
| --- | --- |
| client name, case-insensitive | no output, exit 1 |
| codename, case-insensitive, with optional ` `/`_`/`-` separator | no output, exit 1 |
| harness/tech-talk naming and native-script forms of the client name | no output, exit 1 |
| `git status --ignored --porcelain` | empty |

## Residual findings (non-blocking)

- **R1 (nit):** the heading of `SCRUB-REPORT.md` §2.2 item 6 (line 56) still lists `(lines 440, 442–444, 454, 495)`. It does not include `458`, even though the new bullet under it does. This is cosmetic only.
- The first-review nits (e.g. `READY_FOR_TEAM_REVIEW`) are out of scope. The fix commit does not touch them or make them worse.
- The residual history/branch exposure listed in the first review is unchanged. It still needs an owner decision.

Verdict: FAIL

# Scrub Review — client-reference scrub + Kiokoto pilot reframe

- **Reviewer:** Claude Opus (independent, adversarial; did not implement the scrub)
- **Reviewed branch:** `antigravity/aek-scrub-pilot-kiokoto` @ `d05ee4d` (identical to review branch `claude/aek-scrub-review` before this file)
- **Base:** `main` @ `75c51e1`
- **Commits reviewed:** `3b4f27e` (refactor plan), `1620e19` (design-pack plan), `3f84b0a` (records + `STATE.md`), `d05ee4d` (`SCRUB-REPORT.md`)
- **Convention:** the client name and the harness release codename are never written here. They are called "client name" and "codename". Findings give the file, line and pattern instead.

## Summary

| Check | Result |
| --- | --- |
| 1. Direct residue (tracked + untracked) | **PASS**: 0 hits for either term or any variant |
| 2. Indirect identification | **PASS (with nits)**: nothing identifies the client. One leftover legacy-cutover phrase is counted under check 3 (F1) |
| 3. Kiokoto reframe coherence | **FAIL**: one acceptance row still contradicts the reframed section it cites (F1) |
| 4. No substance lost vs `main` | **PASS**: D1–D11 present, and only D1/D2/D7/D10/D11 changed. Every Windows/Excel-desktop/Print QA item is kept and marked deferred. Records are intact. Docs-only scope |
| 5. Report accuracy | **PASS (with nits)**: counts and line numbers are exact. Two framing/omission nits |

The scrub itself is clean. The FAIL comes from one missed reframe spot (F1). It is a one-line fix.

## Blocking findings

### F1: Design-plan M4d acceptance keeps the legacy-cutover framing and contradicts refactor-plan §4

- **Where:** `docs/AEK-DESIGN-PACK-PLAN.md` line 458 (§7.2, row `M4d`). This line was not touched by the scrub diff.
- **Exact text:** `Báo cáo tương đương theo loại hồ sơ, sai khác được người nghiệp vụ chấp nhận, diễn tập rollback, như §4 của kế hoạch refactor`
- **Problem:**
  - "Báo cáo tương đương" (functional-equivalence report) and "người nghiệp vụ" (client-side business acceptor) come from the old plan to migrate the client's existing toolkit to the new pack. Kiokoto has no legacy system to be "equivalent" to.
  - The row says "như §4 của kế hoạch refactor", but the scrub rewrote refactor-plan §4 M4 (`docs/AEK-BASE-REFACTOR-PLAN.md` line 66). That row now says `báo cáo đối chiếu chất lượng theo từng loại hồ sơ, danh sách sai khác được chủ dự án chấp nhận, bằng chứng diễn tập rollback phiên bản gói`. So the row now contradicts the section it cites.
  - Every other acceptor mention in the design plan was moved from "người nghiệp vụ" to "chủ dự án" (e.g. line 454). Line 458 is the only one left.
  - `SCRUB-REPORT.md` §2.2 does not list this line.
- **Required change:** reword the M4d evidence to match refactor-plan M4. For example: `Báo cáo đối chiếu chất lượng theo loại hồ sơ, sai khác được chủ dự án chấp nhận, diễn tập rollback phiên bản gói, như §4 của kế hoạch refactor`. Then add the line to `SCRUB-REPORT.md` §2.2 item 6.

## Non-blocking nits

1. **`READY_FOR_TEAM_REVIEW` kept verbatim.** `docs/AEK-BASE-REFACTOR-PLAN.md` line 53. On `main` this status was defined as the handover point "per [client name] process", so it is probably a status token copied from the reference harness. On its own it is a generic English constant and does not identify anyone. "Team review" is odd for the owner's own product, though. Consider a pack-neutral name, or say that the status set is defined by the pack.
2. **Undefined comparison baseline.** `docs/AEK-BASE-REFACTOR-PLAN.md` line 74: `giữa kết quả chuẩn hóa của pilot và output từ gói thiết kế`. "Kết quả chuẩn hóa của pilot" is not defined anywhere. The closest match is M0's `bộ đầu vào và đầu ra mẫu cho màn hình pilot Kiokoto` (line 62). Point to it explicitly.
3. **Old-vs-new wording.** `docs/AEK-BASE-REFACTOR-PLAN.md` line 77 (`Gói mới báo lỗi checksum…`) and line 81 (`trong thời gian đối chiếu`) still use the parallel-run old/new wording. They read acceptably under the pack-version-upgrade framing. Tidy them if you are editing anyway.
4. **Ordering-party approver roles.** `docs/AEK-DESIGN-PACK-PLAN.md` lines 40–51 and 100 (`bên đặt hàng` / `phía đặt hàng`, `bd_fd_approver`). These come from the cited Japanese-SI V-model research, not from the client, and the pack is meant to be project-agnostic, so they are acceptable. D7's trade-off column dropped `phía đặt hàng`, but §2.4 kept it. One sentence saying who fills `bd_fd_approver` for Kiokoto (e.g. the owner) would close the gap.
5. **Screen vs. feature ambiguity.** Refactor-plan M3 (line 65) and design-plan decision 5 (line 13) allow "màn hình/chức năng" (screen or feature). D10 (line 525) and design-plan M0 (line 440) require a feature **on the M3 pilot screen**. This is consistent as long as M3 picks a screen. State that M3's pilot is a screen that contains the D10 feature.
6. **Example data is generic, not Kiokoto-themed.** Design-plan §4/§5 JSON examples (lines 193–345) are unchanged from `main`. They use textbook-style examples (age/membership pricing tiers, a counter-staff inquiry screen, a member table). I judged them **not** client-identifying. Re-theming them to Kiokoto is optional.
7. **`SCRUB-REPORT.md` framing/omissions.**
   - §2.2 item 7 says D1–D11 are "substantively unchanged". D2's substance did change: it moved from reusing the client's existing templates to pack-owned templates. The owner directive required this, and the report's own D2 bullet describes it correctly, so it is overstated framing rather than a material error.
   - The report does not mention the D7 trade-off column edit (dropping the ordering-party qualifier).
   - §3 says the greps "are re-executed" after committing the report, but records no output for that run. This review re-ran them (below): clean.
8. **`STATE.md` Current phase** (line 7). The old text, "pending merge + full OS × Python matrix CI gate", was correctly replaced: M1 is merged @ `28ca24b`, and `docs/reviews/M1-REVIEW.md` line 4 records CI run `46277717925` with 6/6 jobs green. The new line does not cite that CI run. Optional: add it.

## Residual exposure outside this branch (not a defect of this branch; needs an owner decision)

- **Git history.** 2 commit messages still contain the client name. One is `ed96de1`, which the lightweight tag `aek-v0.1-baseline` points to. The codename appears in 0 commit messages. Old blobs in history also contain both terms.
- **Other branches.** Tracked files on `main`, `origin/main`, `antigravity/aek-m1-core-extract`, `carbon/aek-m1-review` and `claude/aek-design-pack-plan` still contain the client name until this branch is merged. They are left as they are.
- **Visibility.** The `origin` repository is **PRIVATE** (`gh repo view --json visibility`).
- **Action.** The task forbids history edits. Removing the terms from history would need an explicit owner-authorized rewrite (e.g. `git filter-repo` plus a force-push and re-creating the tag). Leaving history as it is, is also a valid owner choice.

## Evidence

### 1. Direct residue

All greps were run over `git ls-files` at `d05ee4d` (174 tracked files):

| Command / pattern | Result |
| --- | --- |
| `git ls-files -z \| xargs -0 grep -i -n <client-name>` | no output, exit 1 |
| `git ls-files -z \| xargs -0 grep -i -n -E '<codename>\|<codename with "-", " ", "_" separators>'` | no output, exit 1 |
| Client-name variants: separator-split, alternate romanizations, native-script (kanji/kana) forms, translated forms, and the name inside identifiers/slugs/pack IDs (`<name>:…`, `<name>-…`) | no output, exit 1 |
| Broad numeric-tag pattern (`\brc[ _-]?[0-9]+`, `release candidate`, `\b24\b`) | 30+ hits, all reviewed: dates (`2026-11-24`), byte/size limits (`24 KB`), metrics (`18.24`), `Node 24`, test variable `rc2`. **All unrelated** |
| `git status --ignored --porcelain` (review worktree) | empty |
| Implementer worktree `aek-scrub` @ `d05ee4d`: `git status --ignored --porcelain` and a recursive grep (including untracked files) for both terms | empty / no hits |
| `SCRUB-REPORT.md` itself | 0 hits (covered by the tracked-file greps) |

Pre-scrub counts recomputed on `75c51e1` with `grep -o -i | wc -l`, per file. They match `SCRUB-REPORT.md` §1 exactly:

| File | Client name | Codename |
| --- | ---: | ---: |
| `docs/AEK-BASE-REFACTOR-PLAN.md` | 32 | 2 |
| `docs/AEK-DESIGN-PACK-PLAN.md` | 43 | 1 |
| `M1-REPORT.md` | 2 | 0 |
| `docs/BASELINE-V01.md` | 1 | 0 |
| `docs/reviews/M1-REVIEW.md` | 1 | 0 |
| **Total** | **79** | **3** |

All 3 codename occurrences on `main` used it in the harness sense: refactor M0 evidence, the refactor closing attribution, and the design-plan closing note. All 3 were removed. There was no unrelated use to preserve.

### 2. Indirect identification

Searched the full scrubbed plan docs for:
- the tech-talk title and harness naming (`Tech Talk`, `BD Harness`): 0 hits;
- legacy-system framing (`Basic Design cũ`, `Toolkit cũ`, `mẫu cũ`, `hồ sơ cũ`, `entry point mới`): 0 hits in the plans, except the F1 equivalent at design-plan line 458;
- client-side roles (`người nghiệp vụ`, `member`, `phía/bên đặt hàng`), status tokens (`READY_FOR_*`, `NOT_READY`), and sample IDs (`SCR010`, `F012`, `MSG-E-0031`, `TBL_MEMBER`, `ROLE02`).

Each hit was judged in context. The judgements are under F1 and nits 1, 4 and 6. The new attribution sentences only say the harness is "of a confidential client project" and give no further detail about its origin: refactor-plan lines 5 and 85, design-plan line 528, and the `STATE.md` Direction line.

### 3. Kiokoto reframe coherence

Kiokoto is named as the pilot in all of these places:
- refactor-plan title, intro, §2 diagram, §3 heading/body, M0, M3, M4, §5 cases, and the M0 decisions;
- design-plan header, decision 5, §1.1, §2.1 layout, §6.2, §7 M0/M3/M4a, §8 banner, D1/D2/D10/D11, and the closing note.

Consistency of the pilot scope:
- M3 (refactor line 65): one Kiokoto screen/feature end-to-end.
- D10 (design line 525): one Kiokoto feature on the M3 pilot screen, with ≥1 branch and ≥1 alternate flow.
- Design §7 M0 (line 440): a pilot feature on the M3 pilot screen with ≥1 branch.
- §7.2 M3 evidence (line 454): the Kiokoto pilot screen, confirmed by the owner.

These are consistent, apart from nit 5. The only contradiction found is F1.

### 4. Substance vs `main`

- Commands run:
  - `git diff --stat 75c51e1...HEAD` shows 7 files: `M1-REPORT.md`, `SCRUB-REPORT.md` (added), `STATE.md`, both plan docs, `docs/BASELINE-V01.md`, `docs/reviews/M1-REVIEW.md`.
  - `git diff --stat 75c51e1...HEAD -- src tests contracts` is empty, so the scope is **docs only**.
  - `git diff 75c51e1...HEAD -- docs/AEK-BASE-REFACTOR-PLAN.md docs/AEK-DESIGN-PACK-PLAN.md` was read in full.
- `docs/AEK-DESIGN-PACK-PLAN.md` has 528 lines both before and after, so no lines were deleted.
- **D1–D11:** all 11 rows are present (lines 516–526). The diff touches only D1, D2, D7, D10 and D11. D3, D4, D5, D6, D8 and D9 are byte-identical. The D2 and D7 substance changes are the ones the owner directive mandated.
- **Windows / Excel-desktop / Print QA.** Every such item on `main` was grepped (`windows|print|excel desktop|COM|bản in|thiết lập in|môi trường chuẩn`) and mapped to its scrubbed counterpart. Each one is still visible and marked `tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot`:
  - Refactor-plan lines 52, 53, 56, 65, 74, 77, 83: each mapped to an explicitly deferred counterpart at the same line number. Line 78 (missing-Excel case) is also deferred. M0 (line 62) adds a new deferral.
  - Design-plan F10 (line 149), D2 (line 517) and the §8 banner (line 512): deferred. New deferrals were added at lines 266, 440, 454 and 495.
  - Excel is kept only as a file-generation target with "no COM/Excel desktop" wherever it is a render target.
- **Historical records.** Only the client-name wording changed. Metrics, hashes, CI run IDs, test counts, findings and verdicts are unchanged:
  - `M1-REPORT.md` lines 45 and 106: the quoted commit subject was paraphrased; the M2 deferral is now generic.
  - `docs/BASELINE-V01.md` line 7: same paraphrase.
  - `docs/reviews/M1-REVIEW.md` line 14: the repro skill name changed. The repro's failure is unaffected, because it fails on the workflows enum.
- **`STATE.md`.** Direction, Current phase and Last updated were updated. The updated facts are accurate: `28ca24b` is the M1 merge, `75c51e1` is the M1 review FAIL (`0 P0 / 4 P1 / 1 P2 / 2 P3`, matching `M1-REVIEW.md`), and `da4de52` is the D1–D11 decision. The completion history (Prior v0.1 status, deliverables checklist, adapter status, open questions) is unchanged.

### 5. Report accuracy spot-checks (`SCRUB-REPORT.md`)

- §1 counts (79 / 3, 5 files / 2 files): **exact**.
- Per-file commit attribution: matches `git log`.
- §2.1 and §2.2 line references (refactor lines 62, 65, 66, 74, 77–79, 81, 83, 85; design lines 266, 440, 454, 495, 512, 516–517, 522, 525–526, 528): all point to the described rows.
- §2 reframe descriptions match the diff, except the omissions and framing in nit 7 and the missed line from F1.
- §3 grep claims: reproduced clean.

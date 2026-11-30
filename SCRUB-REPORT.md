# Scrub & Pilot Reframe Report (`antigravity/aek-scrub-pilot-kiokoto`)

**Base commit:** `75c51e1` (`main`)
**Branch:** `antigravity/aek-scrub-pilot-kiokoto`
**Scope:** Documentation only — zero changes to `src/`, `tests/`, or `contracts/`, zero file renames, zero git history edits, no push.

---

## 1. Files Changed & Removal Counts

Pre-scrub scans across all tracked files (`git ls-files`) found **79** case-insensitive occurrences of the client name across 5 files and **3** occurrences of the harness release codename across 2 files (`0` unrelated technical hits; `0` hits in `src/`, `tests/`, `contracts/`, or other docs).

| File | Client Name Removed | Release Codename Removed | Other Changes | Commit |
| --- | ---: | ---: | --- | --- |
| [`docs/AEK-BASE-REFACTOR-PLAN.md`](docs/AEK-BASE-REFACTOR-PLAN.md) | 32 | 2 | Reframed pilot to Kiokoto; removed legacy-client migration framing; marked Windows/Excel desktop & Print QA deferred | `3b4f27e` |
| [`docs/AEK-DESIGN-PACK-PLAN.md`](docs/AEK-DESIGN-PACK-PLAN.md) | 43 | 1 | Reframed pack ID/workflows (`design:*`) & pilot to Kiokoto; reworded D1/D2/D7/D10/D11; marked Windows/Excel desktop & Print QA deferred | `1620e19` |
| [`M1-REPORT.md`](M1-REPORT.md) | 2 | 0 | Replaced client name in baseline tag summary & M2 deferral note with generic design-pack wording | `3f84b0a` |
| [`docs/BASELINE-V01.md`](docs/BASELINE-V01.md) | 1 | 0 | Replaced client name in baseline tag commit description with generic design-pack wording | `3f84b0a` |
| [`docs/reviews/M1-REVIEW.md`](docs/reviews/M1-REVIEW.md) | 1 | 0 | Replaced `skills=["<client-name>-design"]` repro example with `skills=["design-pack"]` | `3f84b0a` |
| [`STATE.md`](STATE.md) | 0 | 0 | Updated `Direction`, `Current phase`, and `Last updated` to reflect Kiokoto pilot, confidential unnamed client context, unavailable Windows env, and post-M1 review/D1–D11 status | `3f84b0a` |
| **Total** | **79** | **3** | | |

---

## 2. Non-Mechanical Reframe Decisions (Paragraph by Paragraph)

### 2.1 [`docs/AEK-BASE-REFACTOR-PLAN.md`](docs/AEK-BASE-REFACTOR-PLAN.md)

1. **Title & Metadata (lines 1–3):** Renamed from a client transition plan to `# Kế hoạch refactor AEK Base và gói thiết kế (pilot Kiokoto)` and noted the 30/11/2026 Kiokoto pilot reframe while keeping the `0a53802` AEK reference intact.
2. **Introductory paragraph (line 5):** Reframed from taking over a client's Basic Design workflow to building a reusable design pack piloted on **Kiokoto** (owner's Japanese-learning product), explicitly stating that concepts were drawn from excerpts of a reference design harness in a confidential client project that cannot be used or named.
3. **§1 Refactor Table (lines 15, 16, 18):** Replaced client ownership wording with generic "gói thiết kế" ownership (state/invalidation tracking, readiness determination, and domain acceptance suite).
4. **§2 Contract & Mermaid Diagram (lines 22–33, 37, 40, 42):** Renamed Mermaid node `DesignPack` ("Gói thiết kế trong repo dự án pilot (Kiokoto)") and deliverable node ("Model, hồ sơ và bằng chứng thiết kế"); replaced client approval/workflow references with generic project-verified approval and sequential pilot design flow for Kiokoto.
5. **§3 Standalone Execution (lines 44–56):**
   - Replaced "repo/workspace được cấp quyền" of the client with placing pack code and assets alongside Kiokoto pilot materials while preserving a project-agnostic contract on AEK Base.
   - Removed legacy-client migration framing ("Basic Design cũ", "Toolkit cũ", COM tooling reuse) and replaced it with pack-built renderers and templates.
   - Retained Excel as a **file-generation render target only** (explicitly no Excel desktop, no COM) and marked **Print QA and Excel desktop checks on Windows** as **tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot** across `Validate và render`, `Review và kiểm tra bàn giao`, and `Định nghĩa chạy độc lập`.
6. **§4 Milestones M0, M3, M4 (lines 62, 65, 66):**
   - **M0:** Replaced client inventory and release-codename verification checklist with scoping a Kiokoto pilot screen/feature, designing pack schemas/templates/renderers, distinguishing reference harness excerpts (confidential, no code/data used) from pack-built assets, and marking Windows/Excel desktop/printer setup as deferred out of pilot scope.
   - **M3:** Reframed to running one Kiokoto screen/feature end-to-end with the design pack (HTML/Markdown + direct Excel file generation; Print QA on Windows/Excel desktop marked deferred).
   - **M4:** Reframed from legacy-to-new client cutover to expanding across Kiokoto document types/screens with isolated output verification and pack-version rollback drills.
7. **§5 Acceptance Cases, Rollback, M0 Decisions & Attribution (lines 74, 77–79, 81, 83, 85):**
   - **Case 1 (line 74):** Replaced comparison against legacy client samples with comparison against standardized Kiokoto pilot expectations and direct Excel file structure/values/formulas; marked Windows/Excel display & print comparison deferred.
   - **Case 4 (line 77):** Reframed primary check around completed quality checks + post-manifest tampering (`NOT_READY`), marking the Print QA on Windows/Excel desktop variant deferred.
   - **Case 5 (line 78):** Reframed around render failure / missing render dependency / interrupted run, marking the missing Excel desktop on Windows scenario deferred.
   - **Case 6 (line 79):** Reframed two-pack coexistence check to the design pack (Kiokoto pilot) + a small independent pack.
   - **Rollback (line 81):** Reframed from rolling back to a legacy client entrypoint to rolling back to the prior accepted design-pack version on isolated output directories.
   - **M0 decisions & closing attribution (lines 83, 85):** Removed the client tech-talk title and release codename; stated clearly that model/render/readiness concepts were inspired by excerpts of a confidential unnamed client reference harness (with no code, data, or environment used), while all pack code, templates, sample data, and acceptance are built independently for Kiokoto; marked Windows/Excel/Print QA items deferred.

### 2.2 [`docs/AEK-DESIGN-PACK-PLAN.md`](docs/AEK-DESIGN-PACK-PLAN.md)

1. **Header, Intro & §1 (lines 3, 5, 9, 13, 19, 32, 41–44):** Added `Dự án pilot: Kiokoto`, replaced the client pack prefix in `basic-design`, `function-design`, and `detail-design` with `design:*`, scoped M3 to one BD screen/feature of Kiokoto, and changed §1.1 assumptions from client workflow verification to pilot project needs at M0/M3.
2. **§2 Scope, Layout & Approval (lines 59–63, 66–78, 84, 100):** Renamed `design-pack/` (`id: design`), schema namespace `design:decision-table`, and pack ownership to "Gói thiết kế"; noted `dt_*`, `rb_*`, and `trace_check` remain independent of Kiokoto; changed §2.4 approval source wording to signed commit/tag or an existing approval system of the pilot project if one exists.
3. **§3 Workflows & F10 Render (lines 109–114, 136, 149, 154):** Updated Mermaid node workflow IDs and section headings to `design:*`; updated F10 Render to generate HTML/MD and Excel files directly without COM/Excel desktop, marking Print QA on Windows/Excel desktop deferred out of pilot scope.
4. **§4.3 Decision Table Render (line 266):** Specified direct Excel file generation (no Excel desktop/COM) using the design pack's templates, with Print QA on Windows/Excel desktop marked deferred.
5. **§6 Test Design & Handoff (lines 387, 400, 412):** Updated owner label to `gói thiết kế`, `"pack": "design"`, and test stack assumption to the Kiokoto pilot application.
6. **§7 Milestones & Acceptance (lines 440, 442–444, 454, 495):**
   - **M0 (line 440):** Reframed around inventorying/creating Kiokoto pilot specs, direct-generation Excel/HTML/MD templates, stage naming, approvers, and Kiokoto's test stack; marked Windows/Excel desktop & Print QA deferred.
   - **M3 / M4a / M4b & M3 evidence (lines 442–444, 454):** Scoped to Kiokoto's pilot screen/feature with `design:*` workflow IDs; marked Windows/Excel desktop Print QA deferred.
   - **M4d evidence (line 458):** Reworded to match refactor-plan §4 M4 (quality cross-check report per document type, differences accepted by the project owner, pack-version rollback rehearsal). Fix for finding F1 of the scrub review, applied by the coordinator after that review.
   - **C3 (line 495):** Marked Print QA re-check on Windows/Excel desktop deferred when changing templates.
7. **§8 Adopted Decisions D1–D11 & Closing Note (lines 512, 516–517, 522, 525–526, 528):**
   - Preserved all 11 adopted decisions (`D1–D11`) substantively unchanged while removing client names:
     - **D1:** Kept in the design pack until a second pack needs them, written independent of Kiokoto.
     - **D2:** Templates belong to the design pack (created/inventoried at M0 for Kiokoto) with direct Excel file generation (no Excel desktop/COM); Print QA via Excel desktop on Windows marked deferred out of pilot scope.
     - **D7:** Signed commit/tag bound to `artifact_set_sha256`, or an existing approval system of the pilot project if found at M0.
     - **D10:** One Kiokoto feature on the M3 pilot screen with ≥1 branch and ≥1 alternate flow.
     - **D11:** Separate workflow with `bd_fd_approver` role, configurable to merge deliverables if the pilot project combines FD into BD.
   - **Closing note (line 528):** Removed the release codename; stated the plan does not rely on or extrapolate details from the confidential reference design harness beyond the general concepts noted in the refactor plan, and all Kiokoto specifics are confirmed at M0 before M3.

### 2.3 Historical Records & [`STATE.md`](STATE.md)

- [`docs/BASELINE-V01.md`](docs/BASELINE-V01.md) (line 7) and [`M1-REPORT.md`](M1-REPORT.md) (lines 45, 106): Replaced only the client name in the `ed96de1` commit description quote and the M2 deferred item with generic "design pack" wording; all recorded metrics, hashes, test counts, and discrepancies remain untouched.
- [`docs/reviews/M1-REVIEW.md`](docs/reviews/M1-REVIEW.md) (line 14): Replaced `skills=["<client-name>-design"]` in the P1 repro snippet with `skills=["design-pack"]`; all findings (`0 P0`, `4 P1`, `1 P2`, `2 P3`) and verdicts remain untouched.
- [`STATE.md`](STATE.md): Updated `Direction` to state the Kiokoto pilot, the confidential unnamed reference context (not available or used), and unavailable Windows/Excel desktop (Excel file-generation target only; COM and Print QA deferred). Updated `Current phase` and `Last updated` to preserve all M0/M1 completion facts while recording the current `main` state (`M1` merged @ `28ca24b`, `M1` review FAIL @ `75c51e1`, D1–D11 decided @ `da4de52`, docs reframed to Kiokoto). Left `Prior v0.1 status`, `Branch model`, `Roles`, `Deliverables checklist`, `Adapter verification status`, and `Open questions` untouched.

---

## 3. Verification

Pre-report checks run across all tracked files (`git ls-files`) after commits `3b4f27e`, `1620e19`, and `3f84b0a`:

```text
$ git ls-files | xargs grep -i <client-name>
(no output; exit code 1 — 0 matches)

$ git ls-files | xargs grep -i <release-codename>
(no output; exit code 1 — 0 matches)

$ git diff 75c51e1 -- src/ tests/ contracts/ | wc -l
0
```

Changed files vs `75c51e1` before adding this report:
- `M  M1-REPORT.md`
- `M  STATE.md`
- `M  docs/AEK-BASE-REFACTOR-PLAN.md`
- `M  docs/AEK-DESIGN-PACK-PLAN.md`
- `M  docs/BASELINE-V01.md`
- `M  docs/reviews/M1-REVIEW.md`

*(Both `git ls-files | xargs grep -i` checks are re-executed after committing `SCRUB-REPORT.md` to confirm the committed report itself introduces zero occurrences.)*

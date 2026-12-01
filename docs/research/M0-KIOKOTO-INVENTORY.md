# AEK M0 — Kiokoto Pilot Inventory & Design-Pack Preparation

- **Milestone:** M0 (`docs/AEK-DESIGN-PACK-PLAN.md` §7.1 row M0, §8; `docs/AEK-BASE-REFACTOR-PLAN.md` §4 row M0)
- **AEK baseline:** `research/aek-m0-kiokoto` branched from `main` @ `7feb533` (`7feb533dd7c444a8624603fb83a43be13feec059`, M2 merged & CI 6/6 green on `d6b2b00`)
- **Date:** 2026-12-01 JST
- **Scope & constraints:** Read-only inventory of Kiokoto repositories on macOS; no Windows or Excel desktop environment exists (Excel deliverables are generated directly as `.xlsx` files; Windows/Excel desktop COM rendering and Print QA remain deferred out of pilot scope). All design-pack schemas, templates, and sample data are authored independently for **Kiokoto**.

---

## 1. Repository Inventory

### 1.1 Disambiguation: `kiokoto.com` Product Monorepo vs `ai.kiokoto.com` Studio Site

Searching `~/Documents`, `~/orca/workspaces`, and home-level project directories surfaced **three** repositories tied to the `kiokoto` domain family. Distinguishing the two web repositories is essential before M3:

1. **Kiokoto Japanese-Learning Platform (`nihongo-bjt`, `package.json` `"name": "kiokoto"`)** — `/Users/thanhnguyen/Documents/Projects/nihongo-bjt`
   - **Role:** Production learner web app (`https://kiokoto.com`, `https://staging.kiokoto.com`), admin app, Go HTTP API (`https://kiokoto.com/api`), Prisma/PostgreSQL schema, and older Flutter client. **Contains the kanji-card illustration feature (`GET /api/content/kanji/groups` and `/[locale]/kanji`).**
   - **Stack:** pnpm `12.15.0` + Turborepo monorepo (`apps/web` Next.js `16.4.3` / React `19.2.5`, `apps/admin` Next.js `16.4.3`, `apps/api-go` Go `1.23.0` + Chi + `pgx/v5`, `apps/mobile` Flutter, `packages/database` Prisma `7.8.0` + PostgreSQL `17`).
2. **KioWorks AI Studio Site (`kioworks-ai`, `astro.config.mjs` `site: 'https://ai.kiokoto.com'`)** — `/Users/thanhnguyen/Documents/AI/kioworks-ai`
   - **Role:** Marketing and engineering case-study site for KioWorks AI Studio (`site/` in Astro `^7.4.13` + `backend/` Go SQLite inquiry handler). **Contains no Japanese-learning features, dictionary/kanji routes, or card grid.**
3. **Kiokoto iOS App (`FlashcardApp`)** — `/Users/thanhnguyen/Documents/Develop/FlashcardApp`
   - **Role:** Native iOS 26+ learner client (Swift 5, UIKit VIPER, RxSwift, Alamofire, Realm, Kingfisher) consuming `https://kiokoto.com/api` (`ReleaseConfig.xcconfig`) and `http://localhost:18081/api` (`FlashcardApp-Local`).

### 1.2 Exact Paths, Branches, Remotes, and HEAD State

| Surface | Path | Remote | Current Branch | HEAD SHA & Commit Summary | Working Tree / Notes |
| --- | --- | --- | --- | --- | --- |
| **Kiokoto Web + Go API + DB** (primary web/API repo) | `/Users/thanhnguyen/Documents/Projects/nihongo-bjt` | `git@github.com:Thanh-D-Nguyen/nihongo-bjt.git` | `feat/kanji-card-grid` *(default branch `main` @ `66be7982`)* | `385f9202` (`385f92027cc853687917f4305a95bf6d7a412d4a`, 2026-11-29 21:12:40 +0900) — `feat(kanji): illustrated thematic card grid — Phase 1 (web)` | Tracked tree clean (`?? .build/`). `main` is at `66be7982` (2026-11-25, PR #20 `fix/web-451-polish-leftovers`). Also has 15 detached replay/audit worktrees under `/Users/thanhnguyen/.codex/worktrees/*/nihongo-bjt`. |
| **Kiokoto iOS (main worktree)** | `/Users/thanhnguyen/Documents/Develop/FlashcardApp` | `git@github.com:Thanh-D-Nguyen/FlashcardApp.git` | `main` | `70abf5e` (`70abf5e24f6197c79099d42addae13342e730c52`, 2026-11-27 01:09:31 +0900) — `Merge branch 'today-engagement-2026-11-26'` | Has uncommitted Phase 2 kanji-card-grid WIP on top of `70abf5e` (`BJTDictionaryAPI.swift`, `BJTDictionaryDTO.swift`, `Dictionary*` bar button + untracked `Entities/KanjiCardItem.swift`, `Modules/KanjiBrowse/`, `FlashcardAppTests/KanjiBrowseTests.swift`). |
| **`ai.kiokoto.com` Studio Site (Astro)** | `/Users/thanhnguyen/Documents/AI/kioworks-ai` | *(none)* | `main` | `01fff17` (`01fff17b2a7c6a3d5ac10e4ad9b0ee6dc15f8a0d`, 2026-11-29 14:23:38 +0000) — `feat: AI Content Production secondary solution + real pipeline case study` | Clean working tree. Astro `^7.4.13` in `site/` (`site: 'https://ai.kiokoto.com'`) + Go SQLite inquiry service in `backend/`. |

**`FlashcardApp` sibling worktrees observed on disk (not inventoried in depth per task instructions):**

- `/Users/thanhnguyen/Documents/Develop/FlashcardApp-fix-completion` — `fix-completion-2026-11-26` @ `aaaa1da`
- `/Users/thanhnguyen/Documents/Develop/FlashcardApp-today-engagement` — `today-engagement-2026-11-26` @ `6834b10`
- `/Users/thanhnguyen/Documents/Develop/FlashcardApp-uiux-overhaul` — `uiux-overhaul-2026-11-25` @ `2c1b2b0`
- `/Users/thanhnguyen/orca/workspaces/FlashcardApp/burbot` — `Thanh-D-Nguyen/add-google-ads-admob` @ `10b762b`
- `/Users/thanhnguyen/orca/workspaces/FlashcardApp/kiokoto-ios-codex-review` — detached `HEAD` @ `7cf2e3f`
- `/Users/thanhnguyen/orca/workspaces/FlashcardApp/kiokoto-ios-integration` — `Thanh-D-Nguyen/kiokoto-ios-integration` @ `bc73b0a` (fully merged into `main` @ `70abf5e`)

---

## 2. Existing Specification & Design Documentation

**Plain assessment:** **None of the Kiokoto repositories (`nihongo-bjt`, `FlashcardApp`, or `kioworks-ai`) contain Japanese SI-style Basic Design (`基本設計書` / `画面設計書` / BD), Function Design (`機能設計書` / `機能仕様書` / FD), Detail Design (`詳細設計書` / DD), JIS Decision Tables (`決定表` / `デシジョンテーブル`), ICONIX Robustness Diagrams (`ロバストネス図`), or `テスト仕様書` / `成績書` spreadsheets or structured design models today.** Furthermore, while code comments in `nihongo-bjt` (`385f9202`) and `FlashcardApp` reference `kanji-card-style` (`SPEC 2.1`, `2.2`, `2.3`, `2.4`, `3.2`, `3.3`, `4.2`, `4.4`, `6.1`), that prose brief is not committed in either repository.

### 2.1 `nihongo-bjt` (`/Users/thanhnguyen/Documents/Projects/nihongo-bjt`)

- `README.md` — High-level overview of the monorepo apps (`web`, `admin`, `api-go`), local startup, and seed workflow.
- `AI_CONTEXT.md` — Compact architectural and product map for coding agents entering the repository.
- `AGENTS.md` / `CLAUDE.md` — Agent operating guides pointing to `docs/engineering/ENGINEERING_POLICY.md` as single workflow authority.
- `DESIGN.md` — Visual design tokens, typography, color palette, and anti-slop UI guidance (`awesome-design-md-jp` style).
- `RUN_ALL_ONE_CLICK.md` — Canonical `package.json` quality-gate and local run commands.
- `docs/openapi.json` & `docs/api-route-inventory.json` — Router-derived OpenAPI specification and route inventory for `apps/api-go` (note: `/api/content/kanji/groups` is registered as route-only with `"status": "unverified"` response schema).
- `docs/API_REGISTRY.md`, `docs/BACKEND_API_REGISTRY.md`, `docs/BACKEND_API_PRODUCTION_AUDIT.md`, `docs/BACKEND_API_PRODUCTION_CHECKLIST.md` — Historical Phase/BJT-101 backend endpoint inventories and production checklists superseded by `openapi.json`.
- `docs/engineering/ENGINEERING_POLICY.md` (& `engineering-policy.json`) — Active evidence-driven TDD policy (`SPEC → EVIDENCE → VALID RED → GREEN → REFACTOR → VERIFY → REVIEW`), change classifications, and CI lifecycle enforcement rules.
- `docs/spec/index.md` & `docs/spec/nihongo_bjt_cursor_master_spec_final_completed_v2.md` — Monolithic v15 product/system master specification from the initial platform build.
- `docs/spec/compact/00_product_mvp_cutline.md` … `12_life_in_japan_contexts.md` (13 files) — Sectioned topic slices of the v15 master spec covering MVP cutline, stack, Prisma DB, API registry, admin RBAC/UI, learner UI, security, monetization, ops/CI, testing, learning science, and Life-in-Japan contexts.
- `docs/spec/digests/*_digest.md` (17 files) — Role-specific digests of the v15 master spec for specialist Cursor agents.
- `docs/design/bjt-ui-ux-production-standard.md` — Product-wide UI/UX quality standard for learner and admin screens.
- `docs/design/claude-design-learner-brief.md` & `docs/design/claude-design-v2/` — Design briefs and handoff notes for the learner UI refresh.
- `docs/design/homepage-glassmorphism-redesign-brief.md` — Visual redesign brief ("Frosted Focus") for the learner homepage.
- `docs/design/learner-ui-contract.md` — Screen-level UX contract for `apps/web` learner routes.
- `.ai-design/00-style-overview.md` + `01-foundations/` … `05-quality/` (35 files) — Component, token, pattern, screen, and visual-QA style guidelines for web UI generation.
- `docs/superpowers/specs/` (3 files: `2026-05-25-daily-magazine-design.md`, `2026-05-27-loto-prediction-hub-design.md`, `2026-11-12-kiokoto-overhaul-design.md`) & `docs/superpowers/plans/` (6 files) — Prose feature design briefs and task-by-task implementation plans (most notably the 2026-11-12 exam-first Kiokoto overhaul).
- `docs/mobile/` (87 files) — Architecture notes, API contracts (`DECK_FLASHCARD_API_CONTRACT.md`, `EXAM_PRACTICE_API_CONTRACT.md`, `SEARCH_API_CONTRACT.md`, `IOS_API_CONTRACT_GUIDE.md`), parity audits, and retest checklists primarily targeting the Flutter mobile client (`apps/mobile`).
- `docs/migrations/go-backend-v2/` (`docs/01_repo_audit.md` … `19_m1_deployment_strategy.md` + `reports/M0`…`M13`) — Architecture specs and validation reports from migrating the legacy NestJS/Keycloak backend to `apps/api-go`.
- `docs/CONTENT_INIT_AND_SEED_FLOW.md`, `docs/CONTENT_QUALITY_RUBRIC.md`, `docs/content/BJT_LESSON_DATA_GUIDE.md`, `docs/content/BJT_LESSON_IMPLEMENTATION_NOTE.md` — Content seeding pipelines and BJT question/lesson authoring rubrics.
- `docs/MONETIZATION_ENFORCEMENT_MATRIX.md`, `docs/MONETIZATION_QUOTA_ENFORCEMENT_MATRIX.md`, `docs/RETENTION_ENGAGEMENT_FEATURES.md`, `docs/AI_INTEGRATION_AUDIT.md`, `docs/OMNIVOICE_TTS_GUIDE.md` — Feature registries, quota matrices, and TTS/AI integration guides.
- `docs/deployment/*` & `docs/ops/*` (19 files) — GCP/OCI deployment runbooks, CI/CD guides, backup/restore, and Keycloak/proxy operational docs.
- `company/` (16 top/gate docs + `skills/`) — Internal sprint board, decision log, route priority list, and UI production gate checklists.

### 2.2 `FlashcardApp` (`/Users/thanhnguyen/Documents/Develop/FlashcardApp`)

- `README.md` — Quick-start instructions for building and running `FlashcardApp-Local` in Xcode against the local API.
- `AGENTS.md` & `CLAUDE.md` — Canonical iOS architecture map (UIKit VIPER, RxSwift, Alamofire, Realm schema 7, Keychain auth, no bundled dictionary DB) and strict engineering rules.
- `docs/DEVELOPMENT.md` — Detailed developer guide covering the 5 app tabs, Go session + Google OAuth flow, SPM dependencies, `.xcconfig` environments, Simulator verification commands, and on-device KanjiVG handwriting recognition.
- `docs/AI_WORKFLOW.md` — Adaptation of lightweight story planning + XCTest RED/GREEN/refactor via `.claude/skills/flashcard-delivery/SKILL.md`.
- `docs/ENGINEERING_GUARDRAILS.md` — Architecture, thread-safety, Realm migration, and UI verification guardrails for all changes.
- `docs/UI_FOUNDATION.md` & `docs/UI_REDESIGN_BLUEPRINT.md` — iOS 26 design tokens, typography/color system, and Level/Home redesign blueprint.
- `docs/ui-redesign/{cards,card-study,deck-creator,dictionary,learn,magazine,splash}/README.md` (7 module docs) — Reverse-engineered/verified API-to-UI notes, scope boundaries, and Simulator verification evidence per module.
- `docs/ui-redesign/overhaul-2026-11-25/{AUDIT,DESIGN_SYSTEM,OVERHAUL_REPORT,REVIEW}.md` — Whole-app UIKit design system specification, audit, implementation report, and independent review verdict.
- `docs/plans/kiokoto-ios-product-roadmap-2026-11-11.md`, `kiokoto-ios-orca-execution.md`, `kiokoto-ios-orca-status.md` — Story roadmap (`K-01`…`K-18`) and multi-agent execution status for Kiokoto iOS parity.
- `docs/plans/personalized-learning*.md` (3 files) & `docs/plans/today-life-*.md` (4 files) — Feature/UX proposals and server-contract notes for personalized SRS, Today hub, and daily life lessons.
- `docs/plans/{flashcard-overhaul-2026-11-25,today-engagement-2026-11-26,completion-2026-11-26}/*` (5 files) — Milestone audit reports and independent adversarial review verdicts.
- `docs/content/lesson-content-gate-2026-11-11.md` & `docs/privacy/{admob-release-draft,usage-analytics}.md` — Production lesson content audit and privacy/analytics approval notes.

### 2.3 `kioworks-ai` (`/Users/thanhnguyen/Documents/AI/kioworks-ai` — `ai.kiokoto.com`)

- `BRIEF-UI.md`, `BRIEF-LOGO.md`, `backend/README.md`, `docs/product/{BRIEF,MARKET-RESEARCH,REQUIREMENTS}.md`, `docs/design/{DESIGN-SYSTEM,DESIGN-SYSTEM-V2,UI-LANE-NOTES}.md`, `docs/launch/*`, `docs/mission/STATE.md` — Studio positioning, editorial design system, outreach drafts, and inquiry backend README for KioWorks AI (`ai.kiokoto.com`). Unrelated to Kiokoto learner features.

---

## 3. Test Stacks & Execution Commands

### 3.1 Kiokoto Web & Backend (`nihongo-bjt`)

| Layer | Framework & Config | Existing Test Inventory | Exact Execution Commands |
| --- | --- | --- | --- |
| **Web & TS Unit / Contract** | **Vitest `^4.1.5`** + **`jsdom` `^29.1.0`** (`vitest.config.ts`; excludes `scripts/quality/harness/**`) | **210** `*.test.{ts,tsx}` files across `apps/`, `packages/`, `scripts/`, `database/` (`824` passing tests on `feat/kanji-card-grid` @ `385f9202`, including `kanji-groups-client.contract.test.tsx` and `kana-romaji.test.ts`) | All unit/contract tests:<br>`pnpm test` (`vitest run`)<br>Targeted kanji suite:<br>`pnpm exec vitest run apps/web/app/[locale]/kanji`<br>CI frontend gate (typecheck + lint/test debt ratchet + Next build):<br>`bash scripts/quality/verify-frontend.sh` |
| **Web Browser E2E & A11y** | **Playwright `^1.59.1`** + **`@axe-core/playwright` `^4.11.3`** (`playwright.config.ts`, `playwright.staging.config.ts`, Chromium) | **15** `e2e/**/*.spec.ts` files (auto-starts `@nihongo-bjt/web` on `:3000` and `@nihongo-bjt/admin` on `:3001` unless `PLAYWRIGHT_SKIP_SERVER=1`) | Full E2E:<br>`pnpm test:e2e` (`playwright test`)<br>Against running dev server:<br>`pnpm test:e2e:local` (`PLAYWRIGHT_SKIP_SERVER=1 playwright test`) |
| **Backend Go API (`apps/api-go`)** | **Go `1.23` `testing` + `net/http/httptest`** (`apps/api-go/go.mod`) + PostgreSQL 17 (`TEST_DATABASE_URL`) + Redis 8 (`TEST_REDIS_URL`) + skip auditor (`scripts/quality/check-go-test-report.mjs`) | **247** `apps/api-go/**/*_test.go` files (including `apps/api-go/internal/httpserver/handler_kanji_groups_test.go`) | Targeted kanji endpoint test:<br>`cd apps/api-go && TEST_DATABASE_URL="postgresql://postgres:postgres@127.0.0.1:15432/nihongo_bjt" go test ./internal/httpserver -run TestKanjiGroupsReturnsSeededCards -v`<br>Full Go CI gate (migrations + `gofmt` + `go vet` + DB/Redis tests + skip check + `-race` + ARM64 build):<br>`bash scripts/quality/provision-test-schema.sh "$TEST_DATABASE_URL" && bash scripts/quality/verify-go.sh` |
| **Repo Lifecycle Harness** | Custom Node CLI + Vitest (`scripts/quality/harness/cli.mjs`, `scripts/quality/harness/vitest.config.mjs`) | Enforces `docs/engineering/ENGINEERING_POLICY.md` task ownership and RED/GREEN/sensitivity evidence in CI job `lifecycle` (`.github/workflows/ci.yml:106-150`) | `pnpm quality` (`node scripts/quality/harness/cli.mjs`)<br>`bash scripts/quality/verify-harness.sh` |

*(Note: `kioworks-ai/site` has only static `npm run check` → `astro check` and `npm run build` → `astro build`, with no unit/E2E runner; `kioworks-ai/backend` has 3 Go `*_test.go` files run via `cd backend && go test ./...`.)*

### 3.2 Kiokoto iOS (`FlashcardApp`)

- **Targets & schemes (`FlashcardApp.xcodeproj`):**
  - Schemes: `FlashcardApp-Local`, `FlashcardApp`, `FlashcardApp-Production` (`FlashcardApp.xcodeproj/xcshareddata/xcschemes/*.xcscheme`).
  - Unit/contract target **`FlashcardAppTests`**: **105** tracked `.swift` files on `main` @ `70abf5e` (+ **1** untracked `FlashcardAppTests/KanjiBrowseTests.swift` in working tree = 106 files), using `XCTest`, `URLProtocol` stubs (`DictionaryURLProtocol`), VIPER test doubles, and in-memory Realm.
  - UI test target **`FlashcardAppUITests`**: **5** `.swift` files (`DictionaryUITests.swift`, `DiscoverUITests.swift`, `FlashcardAppUITests.swift`, `GoogleLoginUITests.swift`, `ScenarioUITests.swift`); requires local backend running on `http://localhost:18081/api` and pins `-AppleLanguages (vi)`.
  - Shell environment guard: `scripts/tests/environment-validation.sh` (18 assertions over `scripts/validate-environment.sh`). No `.github/workflows/` CI exists in `FlashcardApp`.
- **Exact commands (`docs/DEVELOPMENT.md:166-172`):**
  ```sh
  # 1. Environment validation script
  sh scripts/tests/environment-validation.sh

  # 2. Full unit test suite via xcodebuild (unsigned Simulator build)
  xcodebuild test \
    -project FlashcardApp.xcodeproj \
    -scheme FlashcardApp-Local \
    -destination 'platform=iOS Simulator,id=<SIMULATOR_ID>' \
    CODE_SIGNING_ALLOWED=NO \
    -enableCodeCoverage YES \
    -only-testing:FlashcardAppTests \
    -parallel-testing-enabled NO

  # 3. Single XCTest class (e.g., KanjiBrowseTests)
  xcodebuild test \
    -project FlashcardApp.xcodeproj \
    -scheme FlashcardApp-Local \
    -destination 'platform=iOS Simulator,id=<SIMULATOR_ID>' \
    CODE_SIGNING_ALLOWED=NO \
    -only-testing:FlashcardAppTests/KanjiBrowseTests \
    -parallel-testing-enabled NO
  ```
  *(Or via the repo's documented XcodeBuildMCP wrapper: `rtk proxy xcodebuildmcp simulator test --project-path "$PWD/FlashcardApp.xcodeproj" --scheme FlashcardApp-Local --simulator-id <SIMULATOR_ID> --extra-args CODE_SIGNING_ALLOWED=NO -enableCodeCoverage YES -only-testing:FlashcardAppTests -parallel-testing-enabled NO`.)*

---

## 4. Kanji-Card Illustration Feature: Contract & Code Branch Map

### 4.1 Database, Seed & API Contract (`nihongo-bjt` @ `385f9202`)

1. **Database schema (`packages/database/prisma/schema.prisma:3815-3850`, `packages/database/prisma/migrations/20261129120000_kanji_theme_groups/migration.sql:6-36`):**
   - `content.kanji_theme_group`: `id` (UUID PK), `slug` (`VARCHAR(64)` unique), `title_vi` (`TEXT NOT NULL`), `title_ja` (`TEXT`), `day_index` (`INT NOT NULL`), `sort_order` (`INT NOT NULL`), `status` (`VARCHAR(32) DEFAULT 'active'`).
   - `content.kanji_group_member`: `id` (UUID PK), `group_id` (FK), `kanji_id` (FK, unique across groups via `uq_kanji_group_member_kanji`), `position` (`INT NOT NULL`), `card_reading` (`TEXT`), `gloss_vi` (`TEXT`), `illustration_asset_id` (`TEXT`, nullable).
   - Seed (`database/scripts/seeds/content/seed-kanji-theme-groups.ts:15-104`): seeds 2 active groups × 10 kanji (`an-uong` Day 1, `dong-vat` Day 2) with `illustrationAssetId: null` (`:92`).
2. **Backend HTTP endpoint (`apps/api-go/internal/httpserver/handler_kanji_groups.go:22-120`, wired at `server.go:1771` as public `GET /api/content/kanji/groups`):**
   - Filters `WHERE status = 'active'` on `content.kanji_theme_group` (`ORDER BY sort_order ASC, day_index ASC`, `:46-49`) and joins active `content.kanji` (`AND k.status = 'active' ORDER BY m.position ASC`, `:85-87`).
   - Computes `radical` as `(SELECT c.character FROM content.kanji_component c WHERE c.kanji_id = k.id ORDER BY c.position ASC LIMIT 1)` (`:82-83`, nullable when a kanji has no component rows).
   - **Cross-layer contract gap discovered at `385f9202`:** The Go `Card` struct (`handler_kanji_groups.go:24-36`) emits `illustrationAssetId` (`*string`, `json:"illustrationAssetId,omitempty"`), **not `illustrationUrl`**. Server-side resolution of `illustrationAssetId` → `illustrationUrl` has not yet been implemented in `apps/api-go`, and `docs/openapi.json:17164-17188` records `/api/content/kanji/groups` with `"status": "unverified"` response schema. Meanwhile, both clients (`kanji-illustrated-card.tsx:16` and `BJTDictionaryDTO.swift:243-255`) already declare optional `illustrationUrl` expecting server-side URL resolution in Phase 2.

### 4.2 Client DTOs (`nihongo-bjt` Web vs `FlashcardApp` iOS)

- **Web (`apps/web/app/[locale]/kanji/_components/kanji-illustrated-card.tsx:6-19`):**
  `KanjiCardItem` declares `illustrationAssetId: string | null` and `illustrationUrl?: string | null` alongside `id`, `character`, `position`, `cardReading`, `glossVi`, `meaningVi`, `onyomi`, `kunyomi`, `level`, `radical`.
- **iOS (`FlashcardApp/Networks/BJTClient/Models/BJTDictionaryDTO.swift:245-258`, uncommitted WIP on `main` @ `70abf5e`):**
  `BJTKanjiCardDTO` declares `let illustrationAssetId: String?` and `let illustrationUrl: String?` (called via `BJTDictionaryAPI.kanjiGroups()` → `GET /api/content/kanji/groups` at `BJTDictionaryAPI.swift:52`).

### 4.3 Exact Branch Logic Mapped from Source Code

#### A. Illustration Rendering & Placeholder Fallback Branches

| Concern | Web (`apps/web/app/[locale]/kanji/_components/kanji-illustrated-card.tsx`) | iOS (`FlashcardApp/Entities/KanjiCardItem.swift` + `Modules/KanjiBrowse/Views/KanjiCardCell.swift`) |
| --- | --- | --- |
| **URL pre-validation** | **None.** Tests raw JavaScript truthiness only (`item.illustrationUrl ? ... : ...`, `:100`). Relative or non-HTTP(S) strings pass into `<img src=...>`. | **Strict HTTP(S) + host validation** (`KanjiCardItem.swift:56, 79-84`):<br>`guard let raw, !raw.isEmpty, let url = URL(string: raw), let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme), url.host != nil else { return nil }`<br>Invalid strings become `illustrationURL = nil`. |
| **Illustration present** | `item.illustrationUrl ? (<img alt="" className="h-full w-full rounded-xl object-cover" src={item.illustrationUrl} />) : (...)` (`:100-103`). | Calls `showPlaceholder()` first (`KanjiCardCell.swift:135`), then `guard let url = card.illustrationURL else { return }` (`:136`), then `imageView.kf.setImage(with: url, options: [.cacheOriginalImage])` (`:137`); on `if case .success = result` sets `imageView.isHidden = false` and `placeholderStack.isHidden = true` (`:139-142`). |
| **Illustration missing / null** | Falsiness of `item.illustrationUrl` (`undefined`, `null`, `""`) renders the placeholder fragment (`:103-112`). | `guard let url = card.illustrationURL else { return }` (`:136`) returns after `showPlaceholder()`, keeping `imageView.isHidden = true` and `placeholderStack.isHidden = false` (`:148-153`). |
| **Illustration load failure (404 / network / decode error)** | **Unhandled at `385f9202` (gap):** `<img>` at `:102` has **no `onError` handler or failed-load state**, so a broken URL leaves a broken/blank `<img>` box instead of falling back to the radical placeholder. | **Handled (`KanjiCardCell.swift:142-144`):** Kingfisher completion `else { self.showPlaceholder() }` cancels/clears `imageView`, hides it, and reveals `placeholderStack` so a broken image is never shown. Also resets on cell reuse in `prepareForReuse()` (`:155-163`). |
| **Placeholder glyph & caption** | Glyph: `{item.radical ?? item.character}` (`:106`) — falls back to the kanji character itself when `radical` is `null`. Caption: `{labels.illustrationPending}` (`:109`, `"Minh hoạ đang cập nhật"` in `vi.json`). | Glyph: `radicalLabel.text = card.radical ?? card.character` (`:131`). Caption: `NSLocalizedString("Illustration coming soon", comment: "")` (`:70`). |

#### B. Other Card-Level & Screen-Level Branches

1. **Card-face reading fallback (`SPEC 3.2`):**
   - **Web (`kanji-illustrated-card.tsx:29-36`):** `const kana = item.cardReading ?? firstToken(item.kunyomi) ?? firstToken(item.onyomi) ?? "";` where `const token = value?.trim().split(/\s+/)[0]; return token ? token : null;`. Note: if `item.cardReading` is whitespace-only `"  "`, `??` does **not** fall through on Web (`kana` becomes `"  "` → `""` in romaji), whereas `null` falls through.
   - **iOS (`KanjiCardItem.swift:70-76`):** `firstToken(cardReading) ?? firstToken(kunyomi) ?? firstToken(onyomi) ?? ""` where `firstToken` splits on `isWhitespace` for all three arguments (so `"  "` falls through to `kunyomi`, verified in `KanjiBrowseTests.swift:93`).
2. **Kana / Hepburn Romaji script mode (Web only):**
   - `kanji-groups-client.tsx:54, 59-64, 86-93, 146-160`: `savedMode === "romaji" || savedMode === "kana"` restores from `localStorage["kanji-card-grid:reading-mode"]` (catching storage errors); `cardFaceReading` runs `mode === "romaji" ? kanaToRomaji(kana) : kana` (`kanji-illustrated-card.tsx:35`, pure converter in `_lib/kana-romaji.ts:55-117` handling katakana normalization, `ー`/`おう`/`うう` macrons, `っ` → `t` before `ch`, and `ん` → `m` before `b/p/m` or `n'` before vowels/`y`). iOS has no Kana/Romaji toggle.
3. **Primary gloss vs secondary Han-Viet line:**
   - **Web (`kanji-illustrated-card.tsx:60, 117-124`):** `const gloss = item.glossVi ?? item.meaningVi;` rendered if truthy (`gloss ? <p>...</p> : null`); secondary Han-Viet line rendered **only** when `{item.glossVi && item.meaningVi ? (<p ...>{item.meaningVi}</p>) : null}` so `meaningVi` is never duplicated when promoted to primary.
   - **iOS (`KanjiCardCell.swift:129-130`):** `glossLabel.text = card.glossVi ?? card.meaningVi` and `meaningLabel.text = card.glossVi != nil ? card.meaningVi : nil`.
4. **Card "Learned" state & group completion (Web only in Phase 1):**
   - `kanji-illustrated-card.tsx:73-85` & `kanji-groups-client.tsx:36-45, 95-112, 176-186, 228-236`: `learned.has(member.id)` (persisted as JSON string array in `localStorage["kanji-card-grid:learned"]`, gracefully falling back to `new Set()` on JSON/storage error) switches button `aria-pressed={learned}` styling, sets progress bar width `total > 0 ? \`${(done / total) * 100}%\` : "0%"`, and renders TOC checkmark `✓` when `done === group.members.length && group.members.length > 0`.
5. **Screen-level loading / error / empty / loaded & navigation branches:**
   - **Web (`kanji-groups-client.tsx:67-84, 162-255`):**
     - `loading` → 10-card `animate-pulse` skeleton grid (`:162-167`).
     - `!res.ok` or fetch/JSON exception → `error = true` → `<p ...>{labels.error}</p>` (`:72, 76, 168-169`, **no retry button**).
     - `groups.length === 0` (non-array JSON coerced to `[]` at `:74`) → `<p ...>{labels.empty}</p>` (`:170-171`).
     - Loaded group section: optional Japanese subtitle `{group.titleJa ? ... : null}` (`:211-215`); "Learn group" button guarded by `{total > 0 ? (<Link href={\`/${locale}/kanji/${group.members[0].id}\`}>...) : null}` (`:218-225`); card overlay `<Link href={\`/${locale}/kanji/${item.id}\`}>` (`:65-71`).
   - **iOS (`KanjiBrowsePresenter.swift:32-56`, `KanjiBrowseViewController.swift:56-105`):**
     - `viewDidLoad()` runs `guard !hasLoaded else { return }` (`:33`).
     - `KanjiBrowseState`: `.loading` → `StateView(.loading("Loading"))`; `.empty` (`groups.isEmpty`, `:51`) → `StateView(.empty(title: "No kanji groups yet"))`; `.error(DictionaryPresenter.message(for: error))` → `StateView` with `"Try again"` button calling `presenter.retry()` (`:76-78`); `.loaded(groups)` → 2-column 4:5 `UICollectionView` (`KanjiThemeGroup.init` sorts `dto.members.sorted { $0.position < $1.position }`, `KanjiCardItem.swift:28`), tapping a cell pushes `DictionaryEntryWireframe(item: card.dictionaryItem, lookUp: lookUp)` (`KanjiBrowseWireframe.swift:20-22`).

---

## 5. Evidence-Based M0 Proposals

### 5.1 Pilot Function & Screen

**Proposal:** **Confirm the Kanji Illustrated Card Grid browsing & card-display feature (`F-KANJI-GRID-01` on screen `SCR-KANJI-GRID`: Web `/[locale]/kanji` + `GET /api/content/kanji/groups`, with iOS `KanjiBrowse` as secondary parity target) as the M3/M4 pilot.**

**Evidence & justification against plan D10 (`≥1 logic branch` and `≥1 alternative flow`):**

1. **Rich, non-trivial decision-table surface for M3 (`DT-*`) and `IT` case generation:**
   - **Decision Table 1 (`DT-SCR-KANJI-01` — Illustration Area Display Control):** Interacts `illustrationUrl` validity (`absent/null` vs `invalid scheme/host` vs `valid http(s)`), asynchronous image load outcome (`not_requested` / `loaded` / `load_failed`), and `radical` presence (`present` vs `null`) → exercises `DT-C1` completeness, `infeasible` declarations (e.g., `illustrationUrl = null` with `image_load = loaded`), and `G1–G6` test generation.
   - **Decision Table 2 (`DT-SCR-KANJI-02` — Card Reading & Meaning Resolution):** Interacts `cardReading` (`non-blank` vs `blank/null`), `kunyomi` (`present` vs `null`), `onyomi` (`present` vs `null`), `readingMode` (`kana` vs `romaji`), `glossVi` (`present` vs `null`), and `meaningVi` (`present` vs `null`).
2. **Multiple concrete alternate flows for M4a FD & Robustness (`RB-*`):**
   - Basic course (`B`): Fetch active theme groups → sort groups/cards → resolve card face + illustration → toggle script/learned state → open Kanji detail.
   - Alternate courses already grounded in code: (`A1`) empty group list `[]`, (`A2`) API HTTP/network failure + retry, (`A3`) missing/invalid/broken `illustrationUrl` falling back to `radical ?? character` placeholder, and (`A4`) `localStorage` unavailability/corruption fallback.
3. **Real defect & contract-drift value (not synthetic paperwork):** Our M0 code trace exposed three live inconsistencies across the stack right now: (a) `handler_kanji_groups.go` at `385f9202` omits `illustrationUrl` resolution and leaves OpenAPI `unverified`, (b) Web `kanji-illustrated-card.tsx:100-103` lacks URL validation and `onError` broken-image fallback that iOS `KanjiCardCell.swift:136-145` enforces, and (c) whitespace-only `cardReading: "  "` falls through to `kunyomi` on iOS (`KanjiCardItem.swift:74`) but not on Web (`kanji-illustrated-card.tsx:34`).
4. **Low blast radius & ready test harnesses:** Anonymous read-only endpoint (`GET /api/content/kanji/groups`), small isolated files, and working Vitest (`jsdom`), Go `httptest`, and `XCTest` suites for M4c `engineering:test-from-design`.

### 5.2 Phase Naming for the Pilot

**Evidence from Kiokoto repos:**
- `nihongo-bjt` (`docs/engineering/ENGINEERING_POLICY.md:14-29`) uses `SPEC → EVIDENCE → VALID RED → GREEN → REFACTOR → VERIFY → REVIEW`.
- `FlashcardApp` (`docs/AI_WORKFLOW.md:1-68`) uses story plans (`docs/plans/*.md`) + module UX contracts (`docs/ui-redesign/*/README.md`) + `RED → GREEN → refactor → REVIEW`.
- Crucially, in **both** Kiokoto repos (and in AEK's own review gates), **`P0 / P1 / P2 / P3` already denote defect/review severity or priority waves** (`FlashcardApp/docs/UI_FOUNDATION.md`, `REVIEW.md`), and neither repo uses Japanese SI phase names today.

**Proposal:**
- **Confirm the plan's workflow split (D11) and V-model semantics (`AEK-DESIGN-PACK-PLAN.md` §1.2), using explicit stage acronyms (`BD`, `FD`, `RB`, `DD`, `IT`, `UT`) in workflow/artifact names instead of bare `P2/P3/P3′/P4` labels:**

| Plan Ref (§1.2) | Pilot Stage Name (EN / VI / JP) | AEK Pack Workflow / Step | Kiokoto Mapping |
| --- | --- | --- | --- |
| `P2` | **BD — Basic Design** (`基本設計` / Thiết kế cơ bản màn hình & hợp đồng ngoài) | `design:basic-design` (M3) | Screen anatomy, item catalog, `DT-*` display/input rules, public API payload contract (`GET /api/content/kanji/groups`), screen `IT` test spec |
| `P3` | **FD — Function Design** (`機能設計` / Thiết kế chức năng & luồng xử lý) | `design:function-design` steps `F1–F5, F8–F13` (M4a) | End-to-end behavior, basic + alternate use-case courses, cross-client fallback `DT-*`, functional `IT` test spec |
| `P3′` | **RB — Robustness Analysis** (`ロバストネス分析` — optional step inside FD per D4) | `design:function-design` steps `F6–F7` (M4a) | Actor / Boundary / Control / Entity bridge between use-case text and Go/Next.js/UIKit modules |
| `P4` | **DD — Detail Design** (`詳細設計` / Thiết kế chi tiết module) | `design:detail-design` (M4b) | Concrete Go handler/SQL (`handler_kanji_groups.go`), Web TSX (`kanji-*`), iOS VIPER (`KanjiBrowse*`) methods, sequence skeleton, `UT` test spec + `test-handoff.json` |
| `P5–P6` | **Impl & Test Execution** (`製造・単体/結合テスト`) | `aek-engineering` + `engineering:test-from-design` (M4c) | Plugs directly into Kiokoto's existing `VALID RED → GREEN → VERIFY` Vitest / Go `testing` / `XCTest` gates |

### 5.3 Approver & Authenticated Source (Plan D7)

**Evidence of what exists on this Mac today (no assumptions):**
- **Git signing configured today:** **NO.**
  - Global Git config (`~/.gitconfig`) sets only `user.name = thanhnv` and `user.email = thanhnv.ip@gmail.com`; **no** `gpg.format`, `user.signingkey`, `commit.gpgsign`, or `tag.gpgSign` exists globally or in local `.git/config` of `nihongo-bjt`, `FlashcardApp`, `kioworks-ai`, or `ai-engineering-kit`.
  - GnuPG (`gpg`) is **not installed** (`FileNotFoundError: 'gpg'`).
  - Every recent commit inspected across all four repositories has Git signature status **`N` (unsigned)**.
- **Git tags in use today:**
  - `FlashcardApp`, `kioworks-ai`, `ai-engineering-kit`: **0 tags**.
  - `nihongo-bjt`: **3 annotated tags** (`baseline-ux-overhaul-166c46f1`, `pre-legacy-backend-removal`, `prod-candidate-408812d1`), **all unsigned** (`git tag -v` exits `1`: `error: no signature found`).
- **Signing-capable tooling & keys already present on disk:**
  - macOS OpenSSH `/usr/bin/ssh-keygen` is installed (supports Git `gpg.format = ssh` signing and `ssh-keygen -Y verify` out of the box), and the owner's SSH keypair `~/.ssh/id_ed25519.pub` (`256 SHA256:0zJ6hjoLRBpIFymTZVo9hvfgbMAZBP7VTji5WkvNhYc thanhnv.ip@gmail.com (ED25519)`) already exists.

**Proposal:**
1. **Approver identity & role separation (`§2.4`, `D11`):** Declare both roles (`bd_fd_approver` for BD/FD external behavior and `dd_approver` for RB/DD internal design) in `design-pack/config/approvers.yaml`. For the single-owner Kiokoto pilot, both roles map to `thanhnv.ip@gmail.com` (`SHA256:0zJ6hjoLRBpIFymTZVo9hvfgbMAZBP7VTji5WkvNhYc`), while keeping separate role keys in schema/verifier logic so multi-member projects bind distinct signers without code changes.
2. **Authenticated source (`git-ssh-tag` verifier, zero GnuPG dependency):**
   - Enable Git SSH signing locally in the design repository (`git config gpg.format ssh`, `git config user.signingkey ~/.ssh/id_ed25519.pub`, `git config gpg.ssh.allowedSignersFile design-pack/config/allowed_signers`).
   - Owner approval creates an **SSH-signed annotated Git tag** `aek-approval/<run-id>/<step-id>` (`git tag -s ...`) whose message contains canonical JSON `{run_id, workflow, step_id, role, artifact_set_sha256, decided_at, decision}`.
   - The pack's M2 approval verifier verifies the SSH cryptographic signature against `design-pack/config/allowed_signers` via `git verify-tag --raw` / `ssh-keygen -Y verify`, checks role authorization in `approvers.yaml`, and asserts exact equality between the signed `artifact_set_sha256` and the run's computed `artifact_set_sha256`. Agent-written files, `--non-interactive`, and unsigned TTY `aek approve` inputs evaluate to `NOT_RUN` (fail-closed).

### 5.4 Template Set to Create in M3 / M4

All templates live inside `<design-pack-home>/templates/` (pack-owned, Kiokoto-agnostic layout per D1 & D2). `.xlsx` deliverables are generated directly in Python (`openpyxl`) from validated JSON models without Excel desktop or COM; Windows Excel Print QA is deferred out of pilot scope.

| Milestone | Deliverable (JP / EN) | Source Model(s) | Template Files (relative to `design-pack/`) | Structure & Key Regions |
| --- | --- | --- | --- | --- |
| **M3** | **基本設計書 / 画面設計書** (Basic / Screen Design Spec) | `design.json`, `decision-table/DT-*.json` (`level: BD`), `review-record.json` | `templates/html/basic-design.html.j2`<br>`templates/md/basic-design.md.j2`<br>`templates/xlsx/basic-design-template.xlsx` | Cover (`作成/確認/承認`), `改訂履歴`, screen layout zones, `画面項目一覧`, display/event rules, JIS 4-quadrant `決定表` (`条件記述部 / 条件指定部 / 動作記述部 / 動作指定部`, `Y/N/-`, `X`), API/entity projection, `メッセージ一覧`, `指摘管理表`, `FACT/INFERENCE/UNKNOWN` badges, draft watermark when unapproved. |
| **M3** *(IT)* & **M4a/M4b** *(IT/UT)* | **テスト仕様書** (`結合テスト仕様書` IT & `単体テスト仕様書` UT) | `test-design/TD-<id>-IT.json` (M3, M4a), `test-design/TD-<id>-UT.json` (M4b) | `templates/html/test-spec.html.j2`<br>`templates/md/test-spec.md.j2`<br>`templates/xlsx/test-spec-template.xlsx` | Summary sheet + `テストケース一覧` (`No/seq`, `ケースID`, `レベル`, `技法・観点`, `前提条件` with `origin` tag, `入力・操作手順`, `期待結果`, `設計根拠 derived_from`, `ステータス`, `自動化対象`, blank `実施日/実施者/結果/不具合No` for P6) + `除外組み合わせ一覧 (excluded[])`. |
| **M4a** | **機能仕様書** + **ロバストネス図** (Function Design Spec & Robustness Diagram) | `function-design.json`, `DT-*.json` (`level: FD`), `robustness/RB-*.json`, `review-record.json` | `templates/html/function-design.html.j2`<br>`templates/md/function-design.md.j2`<br>`templates/xlsx/function-design-template.xlsx`<br>`templates/puml/robustness.puml.j2` | Processing overview (`処理概要`), I/O mapping to BD `select:` items, business/validation rules, basic & alternate use-case courses, `決定表` sheet, ICONIX `ロバストネス図` (pinned PlantUML `.puml` → SVG in HTML / PNG in `.xlsx` when Java is available; Mermaid flowchart fallback in HTML/MD per D3), `指摘管理表`. |
| **M4b** | **詳細設計書** (Detail Design Spec) | `detail-design.json`, `DT-*.json` (`level: DD`), `review-record.json` | `templates/html/detail-design.html.j2`<br>`templates/md/detail-design.md.j2`<br>`templates/xlsx/detail-design-template.xlsx` | Module/file inventory, class/function signatures & step logic, `realizes` (`RB` control → method) & `accesses` (`RB` entity → table/SQL) tables, exception/message mapping, module `決定表`, `シーケンス図` skeleton, `指摘管理表`. |
| **M4c** | **トレーサビリティマトリクス** (Bidirectional Traceability Matrix) | `test-handoff.json` + baseline hashes + `trace-check` output | `templates/html/traceability-matrix.html.j2`<br>`templates/md/traceability-matrix.md.j2`<br>`templates/xlsx/traceability-matrix-template.xlsx` | Maps `機能ID → BD/FD/DD item → DT rule / RB course → TC ID → repo test file & aek-case:<id> tag → latest verification gate result / staleness`. |

### 5.5 Design-Pack Home Path

**Technical constraint from AEK M2 source code (`7feb533`):**
In `src/aek/core/packs.py:78-84, 296` and `src/aek/core/runs.py:176-182`, `ensure_repo_contained_path(root, ...)` enforces that **both** `packs[].path` (e.g. `design-pack`) and **every** run input/output artifact reside inside the same AEK project root `root` (rejecting `../` traversal and external symlinks).

**Proposed exact path:** **`/Users/thanhnguyen/Documents/Projects/kiokoto-design/design-pack/`** inside a dedicated pilot design repository **`/Users/thanhnguyen/Documents/Projects/kiokoto-design`** (with `.aek/project.yaml` at `/Users/thanhnguyen/Documents/Projects/kiokoto-design/.aek/project.yaml`, and pilot dossiers/models/deliverables/baselines in sibling directories `dossiers/`, `specs/`, `baselines/` inside that same repo).

**Reasoning over placing `design-pack/` inside `nihongo-bjt` or `FlashcardApp`:**

1. **Kiokoto spans two separate application repositories:** `SCR-KANJI-GRID` and `GET /api/content/kanji/groups` govern both `/Users/thanhnguyen/Documents/Projects/nihongo-bjt` (Go API + Next.js Web) and `/Users/thanhnguyen/Documents/Develop/FlashcardApp` (iOS UIKit). Nesting `design-pack/` inside one app repo makes the other app repo a second-class external consumer anyway, whereas `AEK-DESIGN-PACK-PLAN.md` §6.2 already designs `test-handoff.json` specifically to cross repository boundaries by file path + `sha256`.
2. **Avoids breaking `nihongo-bjt` CI lifecycle & production auto-deploy pipelines:**
   - `nihongo-bjt/.github/workflows/ci.yml:106-150` runs a mandatory `lifecycle` gate (`docs/engineering/ENGINEERING_POLICY.md` §16) requiring *every changed file* on a PR/push to be owned by a closed `tasks/*.json` record in `nihongo-bjt`'s custom harness.
   - `nihongo-bjt/.github/workflows/deploy-gcp.yml` and `deploy-oci.yml` trigger production deployments on pushes to `main`. Keeping design iterations, `.xlsx` renders, and `aek-approval/*` tags in `kiokoto-design` avoids tripping `nihongo-bjt` CI or triggering unnecessary production deploys.
3. **Satisfies AEK M2 path containment (`ensure_repo_contained_path`) and D1 portability cleanly:** `kiokoto-design/.aek/project.yaml` declares `packs: [{id: design, path: design-pack}]`; `design-pack/` stays 100% Kiokoto-agnostic (`dt_*`, `rb_*`, `trace_check`, `templates/`), while Kiokoto-specific intake dossiers (`dossiers/SCR-KANJI-GRID/`), run outputs (`specs/SCR-KANJI-GRID/`), and approved baselines (`baselines/`) live cleanly alongside `design-pack/` in the same Git root.

*(Fallback alternative if the owner prefers zero new repositories: `/Users/thanhnguyen/Documents/Projects/nihongo-bjt/design-pack/`, which would require adding path exemptions for `design-pack/**`, `docs/design-specs/**`, and `.aek/**` in `nihongo-bjt`'s `engineering-policy.json` and `deploy-*.yml` workflows prior to M3.)*

### 5.6 Open Questions for the Owner

Decisions `D1–D11` in `docs/AEK-DESIGN-PACK-PLAN.md` §8 are already settled. Only **four** pilot-specific choices require the owner's word before M3 implementation starts:

1. **OQ-1 — Design repository home:** Confirm creating the standalone `/Users/thanhnguyen/Documents/Projects/kiokoto-design` repository (containing `design-pack/`, Kiokoto dossiers/baselines, and signed approval tags, isolated from `nihongo-bjt` deploy/lifecycle CI), or place `design-pack/` inside `nihongo-bjt` with CI/deploy path exemptions?
2. **OQ-2 — SSH tag signing setup for D7 approvals:** Since neither GPG nor Git signing is configured today, confirm using the existing owner key `~/.ssh/id_ed25519.pub` (`thanhnv.ip@gmail.com`) via Git's native `gpg.format = ssh` + repo-tracked `design-pack/config/allowed_signers` for signed approval tags (`aek-approval/<run-id>/<step-id>`)?
3. **OQ-3 — M3 single-screen surface scope (Web+API first vs Web+iOS combined):** In M3 (`design:basic-design`), should `SCR-KANJI-GRID` model **Web `/[locale]/kanji` + the Phase 2 `GET /api/content/kanji/groups` `illustrationUrl` contract** first (recommended to keep M3 tightly scoped to one UI surface and add `FlashcardApp` `KanjiBrowse` in M4d), or model both Web and iOS surfaces inside the same M3 BD run?
4. **OQ-4 — Deliverable prose language convention:** Confirm using **standard Japanese SI section/sheet/column headers** (`画面設計書`, `決定表`, `テスト仕様書`, `期待結果`) with **Vietnamese domain descriptions/glosses** (matching `AEK-DESIGN-PACK-PLAN.md` and `FlashcardApp/docs/`), or require pure Japanese / pure English prose inside rendered deliverables?

## Quyết định của chủ dự án — CHỐT 2026-12-01

Bốn câu hỏi mở ở trên đã được chủ dự án chốt toàn bộ theo mặc định đề xuất:

- **OQ-1:** Repo độc lập `/Users/thanhnguyen/Documents/Projects/kiokoto-design` chứa `design-pack/`, hồ sơ/baseline của Kiokoto và các tag phê duyệt đã ký; tách khỏi vòng đời CI/deploy của `nihongo-bjt`.
- **OQ-2:** Ký tag phê duyệt bằng key SSH sẵn có của chủ dự án (`~/.ssh/id_ed25519.pub`, `thanhnv.ip@gmail.com`) qua `gpg.format = ssh` và tệp `design-pack/config/allowed_signers` đi cùng repo; định dạng tag: `aek-approval/<run-id>/<step-id>`.
- **OQ-3:** M3 chỉ mô hình hóa **Web `/[locale]/kanji` + contract `GET /api/content/kanji/groups` (`illustrationUrl`)**; bề mặt iOS `FlashcardApp` `KanjiBrowse` vào M4d.
- **OQ-4:** Tài liệu bàn giao dùng tiêu đề chuẩn SI Nhật (画面設計書, 決定表, テスト仕様書, 期待結果) với mô tả/diễn giải nghiệp vụ bằng tiếng Việt.

# Independent competitive-analysis review

**Verdict: PASS WITH CORRECTIONS.** The source analysis is useful for M2/M3 planning after the corrections below. Its central observations about OpenSpec's small artifact graph, AEK's incomplete pack boundary, cache limitations, and observed evaluation overhead survive inspection. Its claims of authenticated approval, tamper prevention, complete empirical evidence, and a minimal implementation budget do not survive unchanged. Do not use the existing recommendation table as an implementation commitment.

Reviewed on 2026-11-30 by Codex, independently of the analysis author. Target: `COMPETITIVE-ANALYSIS.md` at `46f382fe34ece88bf0291942bc246da27d38a37a`. AEK source and evaluation subject: `31cbd25e8c7c561d8ac31a24ca193340e23574a0`, read using `git show`, without changing this worktree's checkout.

**Ledger: 37 checked claims: 23 PASS, 11 FAIL, 3 APPROXIMATE. Seven demanded classification changes**, all ADOPT → ADAPT: R02, R04, R05, R06, R07, R10, R17. Cost and priority corrections are additional, separately identified changes. A FAIL counts one numbered claim, regardless of how many times the report repeats it; it does not count a failed upstream test. APPROXIMATE includes an accurate number needing a denominator qualification.

## Scope, provenance, and verification states

All twelve retained clones existed, had clean tracked/untracked status at initial inspection, and matched the report's full SHA. No recloning was necessary. The following aliases expand to **clone path + exact SHA** for every citation below; `file:line` references are relative to that clone. `AEK` expands to this worktree's Git object at the subject SHA, not its current HEAD.

| Alias | Clone path | Verified SHA |
|---|---|---|
| SDLC | `/tmp/aek-competitors/sdlc-harness` | `e3ec6d40a5cee8432575345a4b92191c74f9f718` |
| Harbor | `/tmp/aek-competitors/harbor` | `cf4bd0043f4e3a91847edf1b799343caf74cf182` |
| HEval | `/tmp/aek-competitors/harness-eval` | `f409ea5cec1a54939ce8ee67adf8ece17f9b89b4` |
| Neo | `/tmp/aek-competitors/neogenuity-harness-kit` | `b325c3917b5c9a6f2d4699b63bf0638e4eeca997` |
| HEK | `/tmp/aek-competitors/harness-engineering-kit` | `4634abbe165a29fff50b7f55a57bb51f68c1440b` |
| Deep | `/tmp/aek-competitors/deepklarity-harness-kit` | `250114144b1e969d4e311aca14329ea3852f0963` |
| Agentic | `/tmp/aek-competitors/agentic-sdlc-harness` | `f285a39609e0e9c86abb049f626b0f20cfc17fad` |
| GSD | `/tmp/aek-competitors/get-shit-done` | `bdcaab2c752d9a33a1a1ca9acf3a3c81fb991815` |
| Spec | `/tmp/aek-competitors/spec-kit` | `f2010547121b3351e4923fe467205079e4593a32` |
| OpenSpec | `/tmp/aek-competitors/OpenSpec` | `bf31e0b5d18a225809daff8c65d2f081d5178c97` |
| BMAD | `/tmp/aek-competitors/BMAD-METHOD` | `2d4b685ca8aa79c9d660beddca9f018d74ebe9c7` |
| Kitty | `/tmp/aek-competitors/spec-kitty` | `9cc73b748f84ea8129e49b17eaab7a41c9dae8f2` |
| AEK | `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-competitive-review` (Git object) | `31cbd25e8c7c561d8ac31a24ca193340e23574a0` |

- **PASS:** clone/SHA checks; targeted source and license reads; deterministic inventories and evaluation recomputation; two small offline probes recorded below.
- **NOT_RUN:** upstream full suites, original author's claimed execution times, live agent evaluations, live approval APIs, new CI runs, and host-hook integration tests. Source inspection does not independently reproduce the author's six suite executions or their green CI assertions.
- **PARTIAL:** ecosystem coverage, because two material competitors were omitted. Only targeted official README checks were performed for omissions.
- **NOT_APPLICABLE:** application build/test gate for this documentation-only review. This is a research review, not an R1/R2 implementation-release approval under `docs/ORCHESTRATION.md`.

No nonexistent file or out-of-range line was found among the selected citations. Several existing citations fail to support the statement attributed to them, as recorded below. The eleven failures are falsified statements or materially overstated guarantees, not missing live-test results.

## Claim-verification ledger

Each covered repository has at least two load-bearing checks. Numerical inventories count tracked files at the pinned SHA; LOC means physical newline counts, including comments and blank lines, rather than executable statements.

| ID | Repository / checked claim | Verdict | Evidence and correction |
|---|---|---|---|
| C01 | SDLC: 26 source Python modules / 5,102 LOC | PASS | Enumerated `git ls-files src`, filtered `.py`: **26 / 5,102**. Source inventory, anchored by `src/sdlc_harness/__init__.py:1`. |
| C02 | SDLC: 11 unittest modules / 152 tests | PASS | AST inventory of `tests/test_*.py`: **11 / 152** `test_*` definitions. Inventory only; runtime success/time NOT_RUN. |
| C03 | SDLC: platform verification establishes cryptographic signer equals receipt approver and solves solo-owner authentication | FAIL | `src/sdlc_harness/platform.py:92-98` returns GitHub **author login**, not verified key-signer identity. GitLab at `134-142` also prefers author-email search. `_signed_receipt` at `178` tolerates empty signer. Preserve artifact binding at `181`; replace the identity assertion. See correction F1. |
| C04 | Harbor: 296 parity-summary rows, including 22.05 vs 0.94 | PASS | CSV parsed as **296 data rows**; `adapters/parity_summary.csv:57` contains those source/target values. They compare benchmark-adapter scores, not native-vs-harness task lift. |
| C05 | Harbor: parity validator has no numeric equivalence bound | PASS | `scripts/validate_adapter.py:339-354` checks keys and presence of one comparison field, not score closeness. Does not prove external experiments are invalid; Git summaries alone cannot verify parity. |
| C06 | HEval: 189 Python src files / 24,519 LOC | PASS | Tracked `.py` inventory under `src`: **189 / 24,519**. `src/harness_eval/analysis/budget.py:1` is part of the enumerated tree. |
| C07 | HEval: separately reports always-loaded and on-demand token budgets | PASS | `src/harness_eval/analysis/budget.py:27-34,37-74` classifies and sums these quantities. This is not evidence of a universal 1,500-token host ceiling. |
| C08 | Neo: mode/tool-aware cache, post-run key check, CI=true refusal | PASS | `scripts/harness/verify:117-120,355-369,425-431`; tool-version input handling in `198-431`. Refusal is specifically **`--changed` under literal `CI=true`, exit 64**; full verification remains available. |
| C09 | Neo: hooks have jq/unknown-payload and shell-write escape paths | PASS | `scripts/harness/hooks/lib.sh:6-12`; `guard-config.sh:12-26` explicitly excludes general shell commands and fails open. The report's detailed caveats are sound; its stronger executive language is not. |
| C10 | HEK: claimed cache benchmark is synthetic, not provider measurement | PASS | `scripts/context_cache.py:145-164`: one fingerprint call followed by arithmetic; offline probe produced **0.999, provider_verified=False, exit 0** at N=1000. Correct exact flag citation is **156**, not the report's repeated **161**. |
| C11 | HEK: context hashing uses length-prefixed path/content framing | PASS | `scripts/context_cache.py:22-39`, especially `34-35`: decimal path length, colon, path, newline; decimal content length, colon, content, newline. No LF normalization here. |
| C12 | Deep: before/after runs execute concurrently despite sequential documentation | PASS | `harness-kit/src/prove.ts:1212` uses `Promise.all`; `harness-kit/kit/docs/proof.md:98` describes sequential runs. Concurrency creates a potential confound; shared-resource collisions are not established by static inspection alone. |
| C13 | Deep: judge runs inside after worktree | PASS | `harness-kit/src/prove.ts:1226-1237` passes `after` to `runHeadless`. This risks asymmetric code/context exposure. The claim that every before edit will look fabricated is stronger than the evidence. |
| C14 | Agentic: results are StubAgent solution copies, not agent performance | PASS | `src/harness/agents/stub.py:93-123`, especially `121`, copies golden files. `results/metrics.json:1` is scripted-mechanism evidence, not measured LLM lift. |
| C15 | Agentic: serial gate pipeline rechecks digest before gates | PASS | `src/harness/gates/base.py:98-128` recomputes and stops on mismatch before each gate. The digest covers `changed_paths`, not an immutable snapshot of every possible dependency. |
| C16 | GSD: plan check trusts session success; advance callback errors/absence auto-approve | PASS | `sdk/src/phase-runner.ts:410-411,1055-1072`. These are concrete fail-open SDK paths. |
| C17 | GSD: cited skill-surface memo proves 76 commands/~3,600 tokens hid 46/76 | FAIL | `docs/research/2026-05-12-skill-surface-budget.md:12-26` instead records **66 skills, 4,787 description characters, ~1,196 estimated tokens**, and a mixed-plugin truncation report. The cited section does not establish the 76/46 figures or transfer the ceiling to Codex. |
| C18 | Spec: 86,232 Python src LOC | APPROXIMATE | Recount gives **308 files / 85,292 LOC** under tracked `src/**/*.py`, **940 fewer** (1.09%). The scale warning survives; exact count must change or the author must supply a different reproducible inclusion rule. |
| C19 | Spec: paused workflow maps to exit 0 | PASS | `src/specify_cli/workflows/_commands.py:1098-1105` explicitly does this. It is an intentional waiting-state convention upstream, unsuitable as AEK's CI-completion signal without interpreting status JSON. |
| C20 | OpenSpec: default schema 273 lines; graph engine 8 files / 1,895 LOC | PASS | `schemas/spec-driven/schema.yaml:1-273`; `src/core/artifact-graph/*.ts` inventory **8 / 1,895**; `graph.ts:95-138` implements declaration-ordered Kahn traversal. This is the graph subsystem's size, not a full AEK run-engine estimate. |
| C21 | OpenSpec: completion derives from filesystem output existence, not input hashes | PASS | `src/core/artifact-graph/state.ts:14-36` delegates to `artifactOutputExists`. No input-content invalidation in this completion detector. |
| C22 | BMAD: StrictUndefined rendering and omission of empty rendered sources | PASS | `skills/core-tools/bmad/scripts/render_skill.py:552-581`, particularly `559,575-581`. This has custom loader/context/link validation; `string.Template` alone is not equivalent. |
| C23 | BMAD: UUID canaries and stolen_by matrix; incomplete runs become unmeasured | PASS | `skills/toolsmith/bmad-eval/scripts/run_matrix.py:123-170`; `run_triggers.py:256-259`. Code mechanism verified; empirical model reliability NOT_RUN. |
| C24 | Kitty: 528,885 Python src LOC | APPROXIMATE | Tracked `src/**/*.py` gives **1,496 files / 528,376 LOC**, **509 fewer** (0.096%). Exact headline should change; order-of-magnitude concern remains. |
| C25 | Kitty: force cannot bypass review_ref requirement | FAIL | `src/specify_cli/status/wp_state.py:284-300` explicitly exempts **migration actors**. Normal actors are blocked; it is not an unconditional provenance/security invariant. |
| C26 | Kitty: NOTICE attributes Contextive glossary inspirations | FAIL | `NOTICE:9-27` attributes **GitHub Spec Kit and HumanLayer's show-me skill**. No Contextive attribution appears in the 27-line file. |
| C27 | Apache sources are categorically incompatible with MIT AEK / require clean-room only | FAIL | Harbor `LICENSE:89-125` permits redistribution under stated conditions; Agentic/HEval carry the same Apache-2.0 terms. AEK may choose **no Apache vendoring**, but this is a project policy, not a general impossibility of a mixed-license distribution. See F6. |
| C28 | R10: staleness recomputation detects forged evidence fingerprints | FAIL | AEK `src/aek/packs/engineering/gates.py:157-193` compares caller-writable fingerprints with publicly computable hashes. An agent can replace status and matching hashes. This detects drift, not authenticated execution. |
| C29 | R09 / §6: hooks ensure agents cannot mutate receipts or expected values | FAIL | Neo `scripts/harness/hooks/guard-config.sh:12-26` explicitly excludes shell mutation. A Python parser for a few command shapes cannot mediate arbitrary subprocess writes. Treat hooks as best-effort guardrails; actual isolation needs protected grading inputs outside the agent's writable boundary. |
| C30 | AEK: 39 Phase-5 trials | PASS | Five `docs/evals/phase05-*/eval-run.json` files contain **6 + 15 + 6 + 6 + 6 = 39** trials. Native profile fields are null; all **24 AEK/ablation** trial profiles are rapid. |
| C31 | AEK: 11/11 completed native vs 12/12 AEK acceptance | APPROXIMATE | Correct for the original four-fixture comparison **excluding post-opt FAST rerun**, per `README.md:64-68`. Across all 39: native **14/15**, AEK **15/15**, ablations **9/9**; excluding the one startup failure, native **14/14** completed. State the subset each time. |
| C32 | AEK: STANDARD +14.82%/+21.63% overhead | PASS | Recomputed from taskboard/billing JSON: **135.894667→156.028333s (+14.815642%)** and **100.076→121.722667s (+21.630228%)**. `PHASE-05-REPORT.md:79-89` agrees to reported precision. |
| C33 | AEK: no-skills 117.04s/616 B vs full 129.02s/2,971 B | PASS | Ledger JSON at `129,289,449` and `65,225,385` for times; context fields at `139,299,459` and `75,235,395`. Means **117.036333s vs 129.021333s**; both 3/3 acceptance. |
| C34 | AEK: those ablations prove skill prose adds ~12s with no accuracy benefit on strong frontier models | FAIL | Same ledger data support an **observed 11.985s difference on one fixture/model, n=3 per arm**, not a causal/general result. AEK `src/aek/eval/harness.py:315-348` removes skills and changes the selected-skills rules block, not just prose reading. Repeated randomized trials and broader tasks are needed for that conclusion. |
| C35 | AEK alone commits full reproducible raw real-agent A/B artifacts | FAIL | `git ls-tree` for AEK `docs/evals/phase05-py-ledger/` lists only `eval-run.json` and `eval-report.md`. JSON `45-48` references transcripts/diffs under **`/private/tmp/aek-phase05-runs/...`**, rather than storing them in Git. This is useful committed summary evidence, not complete raw-artifact preservation. The report applies an unfairly stronger raw-artifact standard to competitors. |
| C36 | BMAD: trademark notice strictly forbids any use of its names on packs/adapters | FAIL | `TRADEMARK.md:20-25,36-49` explicitly permits truthful compatibility/dependency references, while prohibiting confusing product identity or endorsement. Preserve branding separation and attribution; do not describe a blanket naming/reference prohibition. |
| C37 | AEK: rapid profile has empty semantic/human policy lists (§1.1.2) | FAIL | AEK `src/aek/assets/profiles/rapid.yaml:6-9` requires semantic review on **DEEP** and human decisions on **irreversible_change**. Rapid is lighter governance, not unconditional absence of these gates. |

## Factual corrections and implications

The ledger is the complete list of factual corrections found in this spot-check, not a claim to have validated every sentence of the 762-line analysis. Additional qualifications needed to use its recommendations safely follow. Source aliases above supply the full clone path and SHA for each item.

### F1 — Approval provenance is a design problem, not a safe direct port (C03)

SDLC `platform.py:92-98` maps a verified GitHub commit to its author login. A verified signature and an author association are different facts. GitLab `134-142` similarly searches by author email rather than requiring the actual signing key's authorized identity. `_signed_receipt:178` also accepts an empty identity without equality enforcement. The offline probe below demonstrates this mapping; it does not claim a successful live platform exploit.

AEK should bind a verifier result to a configured allowed signing key/principal, role, precise artifact-set digest, decision, and run/policy version. Authenticate policy and roster separately from agent-writable proposals. Use a single selected local verifier in the pilot. PR review, offline tags, commits, GitHub, and GitLab together are not a ~280-LOC low-risk increment. `reviewer != "agent"` is merely a string check; a different string/session is not proof of independence. SDLC's amend diff is reusable (`receipts.py:71-113`), but depends on the approved blob existing in history and is text-oriented, not an Excel diff.

### F2 — The digest recommendation changes the upstream contract (R02)

Kitty `pack_clean_digest.py:131-139` uses **8-byte big-endian path length + path bytes + 8-byte content length + content bytes**, with LF-normalized content. HEK `context_cache.py:34-35` uses **decimal lengths plus colon separators** for both path and content and does not normalize content. R02's `<path>\n<len>\n<content>\n` is neither algorithm and lacks path-length framing. It must be specified and tested as a new AEK contract.

Kitty `pack_manifest.py:59` excludes exactly **`manifest_hash`, `generated_at`, `generated_by`**, not `decided_at`. Approval time/identity and authorization-relevant fields must not be discarded as incidental metadata. The manifest semantic hash and the clean-tree hash are separate functions. LF normalization should apply only to declared text; `.xlsx` and other binary files need byte-preserving hashes. Kitty skips symlinked leaf/layout files (`pack_clean_digest.py:64-66,97-99`); that is not the same as R02's proposed explicit rejection of every symlinked path component. Define the stronger AEK containment policy instead of claiming it is a direct port.

### F3 — Locks and transition invariants need bounded claims (R03/R05)

Spec `shared_infra.py:279-293` uses a **blocking POSIX flock** and a Windows retry loop around `LK_NBLCK`. R03 proposes `LOCK_NB`: a reasonable change, but not upstream behavior. Lock scope, contention response, crash cleanup, and every writer must agree; a cooperative lock is not an authorization boundary.

Kitty's migration exemption is explicit (`wp_state.py:289-295`). Its review reference is provenance, not authenticated review. Its conflict-marker check is scoped to acceptance-matrix string fields (`acceptance/matrix.py:209-226`); copying it as a blanket Markdown substring ban would reject valid fenced examples and Setext `=======` headings. Keep contextual structured-artifact validation and AEK's existing nonzero incomplete-result exits. Do not invent a force override that then needs a large defense system.

### F4 — Cache consistency and hooks do not authenticate evidence (C28/C29, R06/R09/R10)

AEK's missing eval freshness check is real (`eval/grading.py:249-282`), as are semantic self-attestation (`packs/engineering/gates.py:476-519`, reviewer fallback at `512`), PTY-only human approval (`cli.py:374-433`, explicit warning at `413-414`), and the CLI's engineering imports (`cli.py:24-44`). The report should retain these criticisms. Correct its separate profile assertion: `src/aek/assets/profiles/rapid.yaml:6-9` retains DEEP semantic and irreversible-change human requirements (C37). All committed AEK trial profiles being rapid does not itself establish that those gates were absent or exercised; inspect each task's triggers before making either claim.

However, freshness recomputation does not prove a check ran. A trusted grader must execute protected acceptance checks; protected approval verification needs an authority boundary. Neo itself explains its post-check hash has an ABA window (`scripts/harness/verify:417-424`). A final SHA check narrows a TOCTOU window; it is not an atomic snapshot/publication guarantee.

SDLC's weakened-test scanner reads **committed** `base...HEAD` diffs (`tdd.py:120-143`). R10's `base_commit..HEAD` likewise misses unstaged/staged/untracked agent edits, precisely where AEK grades unfinished work. Compare final working-tree contents against a trusted base, including deleted/untracked files. Regexes for skip/xfail miss assertion deletion and many other weakenings; they can also flag intentional changes. Use the scanner as a signal with protected hidden tests, not a correctness certificate.

Neo's actual CI behavior is refusal of changed-only mode (C08), not disabled caching in every situation. For AEK, mandatory fresh CI execution is appropriate; blanket `git_head` hashing can unnecessarily invalidate a localized cache on unrelated commits. Include actual declared dependencies and policy/tool identity, and measure reuse. Positive-output regexes are optional runner-specific checks, not proof that tests are meaningful or that forged stdout is impossible.

### F5 — Context evidence needs host-specific measurements (C17/C34)

The cited GSD memo's concrete inventory is 66 skills / 4,787 description characters / ~1,196 estimated tokens. Its 1%/~2,000-token explanation is a repo-authored runtime observation, not a verified Codex limit. HEval's budget accounting (`analysis/budget.py:27-74`) also does not establish a common hard cap across hosts. AEK can add a diagnostic aggregate byte/token estimate, but **1,500 tokens or 6,000 bytes is a proposed policy**, not a proven guarantee against hiding skills. Bytes/4 is especially unreliable for Japanese descriptions.

BMAD's forbidden-name regex is a content-coupling check (`validate_manifests.py:46-52`), not Python dependency analysis. AEK's AST boundary checks and nested-file coverage should remain distinct. BMAD's renderer includes undefined-variable, source-loader, and omitted-link checks (`render_skill.py:552-581`); stdlib string substitution has no conditional semantics by itself. Prefer explicit selected sections before designing another template language.

### F6 — License findings are mostly correct; the compatibility framing is not (C26/C27/C36)

Actual root licenses read at the pinned SHAs: SDLC, Neo, HEK, Deep, GSD, Spec, OpenSpec, BMAD, Kitty are MIT; Harbor, HEval, Agentic are Apache-2.0. Deep's package also has its own MIT license. MIT copies require preservation of the applicable copyright/permission notices, not just a repository link. BMAD also reserves branding, with the express truthful-reference permissions cited in C36. Kitty NOTICE describes Spec Kit and HumanLayer, not Contextive.

The Apache-2.0 text permits copying and redistribution subject to its conditions, including license/notice retention and change notices; it does not compel all independently authored AEK code to change license. **An Apache-derived file cannot simply be relabeled MIT.** Retaining AEK-authored code as MIT alongside identified Apache components differs from promising an exclusively MIT-code distribution. If AEK's product policy is the latter, external execution or an independently authored implementation is a coherent choice. Reading upstream code and rewriting it is not automatically a documented clean-room process. This is a correction to what the actual license text says, not permission to vendor dependencies during this review. [Apache's official license text](https://www.apache.org/licenses/LICENSE-2.0), sections 3–4, agrees with Harbor `LICENSE:75-125`.

### F7 — LOC, test counts, and reproducibility need consistent units (C18/C24/C35)

Correct tracked Python source totals are Spec **85,292**, Kitty **528,376**. The report's much-larger/smaller comparisons remain broadly true, but raw LOC is not measured engineering burden. State inclusion rules before deriving ratios or a 12,000-LOC ceiling. Counts of `def test_*` or regex-counted Vitest call sites are inventories, not collected or passing test cases; parameterization and generated cases matter. This review independently confirmed SDLC's 152 definitions, not its original runtime pass assertion.

HEK's exact `provider_verified=False` line is **156**. Kitty's NOTICE correction and BMAD's trademark correction are in C26/C36. Existing source paths with a wrong interpretation are not rescued merely by having valid line numbers.

AEK commits machine-readable outcome/metric summaries and infrastructure for rerunning experiments. It does **not** commit the transcript/diff/evidence payloads at those temporary absolute references. Avoid claiming raw evidentiary superiority or complete reproducibility, and apply the same distinction between published summaries and raw trials to all repos. The presence of a well-specified JIS/V-model proposal is also not measured differentiation or user value; describe it as a product hypothesis. A twelve-repo sample cannot establish an uncontested market position.

## All R01–R20 classifications, licensing, costs, and priorities challenged

S/M/L below are review estimates of implementation **plus integration/validation**, not measured benchmarks. P0 denotes a prerequisite for the proposed pilot contract, not all generally desirable hardening. Every cited upstream license was read; source mechanisms are cited in the ledger/F1–F7 or in this table. The seven **change** rows form the full demanded class-change list. Retained ADAPT items still require independent specification where necessary.

| ID | Class verdict / license realism | Cost and priority judgement / demanded scope |
|---|---|---|
| R01 | **Keep ADAPT.** OpenSpec/BMAD MIT ideas fit Python Base; their engines are not AEK's execution contract. | **M→L for the entire bundle**, P0 only for explicit local pack loading, schema validation, minimal resumable DAG. Three-tier user resolution, overlays, selectors, cross-run approvals and delivery semantics are not a low-risk ~450-LOC seam extension. Stage advanced resolution after the first external pack. |
| R02 | **Change ADOPT→ADAPT.** MIT permits copying; proposed framing, schema and exclusions differ (F2). | S for a narrowly specified text/binary-safe digest; **M for full pack/handoff integration**. P0 for deterministic manifests; defer broad timestamp exclusions. |
| R03 | **Keep ADOPT**, MIT lock/snapshot mechanisms are portable; adapt contention behavior explicitly (F3). | **S→M** when applied to all writers and verified on Windows/POSIX. P0 for single-writer run consistency. Do not label nonblocking behavior a direct port. |
| R04 | **Change ADOPT→ADAPT.** MIT is fine; identity assurance is weaker than claimed and AEK's role/artifact-set contract is new (F1). | **M→L for the full multi-provider suite**. P0 for verifier interface + one authenticated pilot backend; P2/later for additional APIs, tags and amend convenience. No universal TTY requirement for noninteractive cryptographic verification. |
| R05 | **Change ADOPT→ADAPT.** MIT permits reuse; matrix-field validation and review_ref provenance are not generic artifact authentication (F3). | S for existing fail-closed exits/contextual checks; M for review-state policy. Keep core invariants P0. Demote standalone broad marker scanning to P1; avoid literal substring bans. |
| R06 | **Change ADOPT→ADAPT.** MIT shell ideas must fit AEK's Python check/evidence schema, dependency set and reuse semantics (F4). | **S→M**, since schema compatibility and post-run fingerprint handling must be validated. P0 for cache correctness/current-input checks; **P1 for blanket CI/env/tool/output extensions** unless an actual gate depends on them. |
| R07 | **Change ADOPT→ADAPT.** MIT content regex, transitive skill closure and host listing budget are three distinct mechanisms (F5). | S for nested AST boundary coverage and budget diagnostics, M for host-verified enforcement/closure. P1 boundary tests; **P2 hard global token ceiling**. No measured need for new dependency declarations yet. |
| R08 | **Keep ADAPT**, BMAD MIT inspiration. Conditional language equivalence is unproven. | S for trimming/selecting existing sections; M for a renderer. P1 for measured prose simplification; **defer custom conditional syntax**. Repeat comparisons before claiming savings. |
| R09 | **Keep ADAPT**, Neo/HEK MIT; advisory host protections are useful. | **M→L for two hosts plus arbitrary shell-write prevention as written**. P2 opt-in single-host experiment after actual host verification. A security guarantee against arbitrary agent writes is rejected; keep trusted grading separate. |
| R10 | **Change ADOPT→ADAPT.** SDLC MIT scanner is commit-oriented and waivable, while AEK needs final-workspace checks; freshness is AEK's own function (F4). | S for invoking AEK freshness correctly; **M for trusted-base test-integrity integration**. P0 freshness/protected grader inputs; P1 weakening heuristics. Do not call recomputed hashes forgery detection. |
| R11 | **Keep ADAPT**, Deep/GSD MIT. Deep's `check_surface.mjs:20-80` handles text heuristics, not Excel structure or citation truth. | **S→M overall** (Excel, links, IDs and escaping are separate work). P1 in Design Pack for schema/required references; **P2 for theme, uppercase, badge and freshness cosmetics** unless pilot acceptance requires them. |
| R12 | **Keep ADAPT**, OpenSpec/HEK MIT, translating Markdown deltas to typed design items is substantive. | M plausible after data contracts exist. P1 **at M4 change-request**, not M2/M3 prerequisite. Do not add a parallel delta protocol before there is a concrete edit loop. |
| R13 | **Keep ADAPT**, BMAD MIT review buckets, new deterministic AEK policy. | S for labels; M if replan/revert/authorization behavior included. P1 M4 only when review workflow needs it. Preserve severity and authority; bucket labels alone do not implement them. |
| R14 | **Keep ADOPT**, MIT reference/violation proof pattern and explicit missing-measurement state are directly useful. | S–M depending fixture count. **P1 now**, separate correctness and infrastructure counts, retain both attempted/completed denominators; do not silently delete failures or let exclusions improve headline success. Literal upstream exit 3 need not replace AEK's existing exit contract. |
| R15 | **Keep ADOPT**, BMAD MIT canary/stolen_by scoring is directly reusable with attribution. | M plausible for one supported host, plus live model costs. **P2 until real multi-pack routing collisions/ambiguous skills exist**. Canary selection does not verify successful real skill-body execution. |
| R16 | **Keep ADAPT**, Deep/BMAD MIT telemetry ideas. | **S→M across multiple transcript formats**; P2/later appropriate. Categories are heuristics, not ground truth that repeated reading/testing is waste. |
| R17 | **Change ADOPT→ADAPT.** MIT code is reusable, but AEK proposes a different ownership schema and host layout. Spec `integrations/manifest.py:22` actually uses **whole/partial/shared**, not managed-block/managed-file/symlink. OpenSpec `shared-skill-install.ts:69-194` delegates release installation; not a standalone ~130-line symlink recipe. | **S→M**, P2/later. Preserve edited skills, symlink containment and Windows behavior. Verify hosts before replacing their existing projections. |
| R18 | **Keep INTEGRATE**, external Apache-2.0 CLI boundary is sensible under the no-vendoring policy. | S for pinned opt-in invocation, **M for five generated host fixtures and actionable baselines**. P2/later. Do not infer no security risk from zero findings; rule scope/version and C07's limits matter. |
| R19 | **Keep INTEGRATE**, optional Apache tool/schema interop is reasonable; copied model code would retain its own terms. | M for a **single-host minimal exporter**, **L if bundled with Harbor task packs, sandbox orchestration and viewer validation**. P2/later only with an actual consumer. `models/trajectories/trajectory.py:15-26` confirms ATIF-v1.8, not automatic OTEL interoperability. |
| R20 | **Keep ADAPT**, independently specified event logging and digest checks; Apache upstream status does not prohibit the abstract concepts. | S for diagnostic rejected-event append, M for safe final staging/publication. P1 diagnostic log; P0 final-content checks if delivering approved artifacts. **Risk is not None**: permissions, crash/partial writes and TOCTOU remain. No need for a hash-chained event-sourcing platform. |

None of R01–R20 needs wholesale REJECT under these narrowed scopes. Reject the universal-security guarantees and unsupported provenance/clean-room assertions, rather than rejecting the useful smaller mechanisms. R21–R24 are largely sensible cautions, but a three-trial rule and blanket ban on concurrent evaluations are not experimental validity guarantees: isolated randomized concurrency can be valid, and sequential execution can still be confounded.

## Missing competitors

Two omissions materially limit ecosystem conclusions, without requiring a full new research round:

- **[obra/superpowers](https://github.com/obra/superpowers)**: a directly comparable composable engineering-skills methodology; AEK already credits adaptations of its debugging and verification skills (`AEK docs/THIRD-PARTY-NOTICES.md`). It is a natural low-complexity control when comparing R07/R08 skill cost and prompt discipline. Its omission biases the narrative toward large factories. Add a small pinned-source comparison before making exclusivity or novelty claims; no claim here that it implements AEK's proposed selectors/approval contracts.
- **[open-gsd/gsd-core](https://github.com/open-gsd/gsd-core)**: the retained GSD README **explicitly redirects here** (`GSD README.md:1-12`). The active successor advertises the same context/spec-driven multi-host scope. Inspecting an archived ancestor is useful historical evidence, but is insufficient for conclusions about the current GSD alternative or its current fail-open paths. Add a narrow successor delta check; do not transfer ancestor defects automatically.

Closest additional exclusion considered: **[Aider](https://github.com/Aider-AI/aider)** is a coding agent/runtime rather than a loadable SDLC/pack kit. Excluding it from the twelve-kit mechanism matrix is reasonable. Its existence reinforces the need to qualify empirical-superiority claims by the defined sample; this review does not expand into agent benchmark research.

Read-only GitHub CLI attempts through the agent-reach routing skill returned **HTTP 401** for all three. Official public repository pages were then opened through web browsing as fallback on 2026-11-30. These are targeted README-level omission checks, not cloned/pinned mechanism audits of new competitors. No new competitor implementation, license portability or performance is marked verified here. The report should retract universal market claims now, not wait for a comprehensive survey.

## AEK self-critique: corrected denominators and interpretation

The source inventory also matches **40 Python files / 8,919 LOC** at the subject SHA (tracked `src/aek/**/*.py`, newline-count method). The report is right to retain AEK's negative observed trade-offs. The README acknowledges no demonstrated correctness advantage (`AEK README.md:67`); calling omission of other metrics selective is fair editorial criticism, but not evidence that its two summary bullets are false.

| Committed run | Trial count | Native acceptance | Full AEK acceptance | Ablation acceptance |
|---|---:|---|---|---|
| phase05-py-ledger | 15 | 2/3; startup failure is 4.067s, zero tokens | 3/3 | 9/9 |
| phase05-ts-taskboard | 6 | 3/3 | 3/3 | — |
| phase05-brownfield-billing | 6 | 3/3 | 3/3 | — |
| phase05-py-textstats (pre-opt) | 6 | 3/3 | 3/3 | — |
| phase05-py-textstats-post-opt | 6 | 3/3 | 3/3 | — |
| **All committed trials** | **39** | **14/15 attempted; 14/14 completed** | **15/15** | **9/9** |

The often-quoted **11/11 vs 12/12** is the first four rows, excluding native's startup failure. There are **15 native + 15 AEK + 9 ablation** attempts in the 39, rather than 39 independent native/AEK pairs. Native has profile `null`; all AEK/ablation arms are `rapid`. No committed Phase-5 standard/regulated run was found. In this report, capitalized **STANDARD route** and lowercase **standard governance profile** must stay distinct.

Computed STANDARD means/deltas and ledger ablations are C32/C33. FAST means are **48.929333→61.836667s (+26.379541%)** before optimization and **46.809→41.616333s (-11.093308%)** afterward. These figures reproduce the report's rounded percentages. The two completed ledger native trials average **123.337s**; full AEK's 129.021333s is **+4.609%, rounded +4.61% from the raw values** (the Phase-5 prose says +4.60%). Use raw values for ratios, retaining the original report as historical evidence.

Source: each AEK `docs/evals/phase05-*/eval-run.json`, trial times at `33,65,97,129,161,193` for two-arm runs; ledger times/context line locations are in C33 and the startup failure at `343-363`. `PHASE-05-REPORT.md:51-89` supplies the interpretation, including the disclosed infrastructure error. These are committed historical results, not fresh experiments in this review. No statistically established equivalence or general improvement follows from all completed trials passing.

## Roadmap and G1–G10: minimal core, excessive bundle

**§6 is not yet genuinely minimal.** It adds useful integrity work but combines it with user-scope resolution, prompt compilation, multiple approval providers, shell guards, rendering-style checks, telemetry and host-trigger benchmarking before the pilot has shown which are necessary. A numeric LOC/dependency ceiling does not make that scope small; squeezing validation into ~1,250 LOC can make it less robust.

Its own M2 line estimates sum to **1,570 LOC**, not 1,250: R01 450 + R02 80 + R03 90 + R04 280 + R05 60 + R06 95 + R07 110 + R08 120 + R10 85 + R14 110 + R20 90. This is not a measured forecast; tests, schemas, error handling and integration are additional. The ~1,400 total-hardening estimate is also unexplained. Replace net-LOC promises with staged acceptance evidence. Keeping runtime dependencies small is worthwhile; treating two dependencies as an inviolable rule can encourage unsafe reimplementation of parsers or signature handling.

| Gap | Review ranking and smallest justified action |
|---|---|
| G1 | **P0**, load one explicit external pack and bundled engineering through one path; minimal typed DAG/resume with schema and path validation. Defer user-global resolution and broad overlay precedence until needed. |
| G2 | **P0 interface + one authenticated pilot verifier**, tested with wrong key/role/digest and changed policy; extra PR/MR providers and amend UX later. Independent-review identity requires more than a reviewer string. |
| G3 | **Split. P0** stable definition/input digests and changed-input invalidation. Selectors/cross-run binding are approved pilot contracts, but implement one explicit projection form from a real fixture, not a general query DSL. **P1** optional version probes/output heuristics and blanket HEAD/CI policy changes. |
| G4 | **P0** trusted eval receipts/freshness and protected acceptance inputs; **P2** best-effort host hooks. The combined P1 rank hides a high-value evaluator flaw behind a much larger adapter/security project. |
| G5 | **P1** measure/trim current skill/context cost; **P2** global budget enforcement, renderer language and collision matrices until there is evidence of a multi-pack routing failure. Five AEK skills do not establish a truncation problem. |
| G6 | **P1 Design Pack** schema/required-ID/reference validity when pilot outputs exist; **P2** theme/uppercase/responsiveness cosmetics. Excel rendering correctness cannot be inferred from a text regex checker. Keep Windows Print QA deferred as the approved scope says. |
| G7 | **P1** positive/negative grader proofs and explicit infrastructure denominators; **P2** transcript waste telemetry. No need for a new universal exit-3 convention. |
| G8 | **Promote run locking to P0** for the run engine. Do not install/upgrade project templates yet unless required; ownership/conflict protection becomes necessary at the first such write, not a mandatory general three-way merge engine today. |
| G9 | **P1** honest live verification for the pilot's actual host; **P2** new hosts, freshness automation and shared symlink install mode. Adapter count is not success. |
| G10 | **P2** optional external config scanner and broad anti-theater lint; targeted existing CLI/docs parity checks when interfaces change. Do not require an unrelated scanner to certify every host before the first pack works. |

Demanded **P0 demotions**: the full R04 provider suite (keep just interface + one backend), R05 blanket Markdown conflict scanning, R06 all optional cache/output embellishments, and R10 regex weakening scanner (retain trusted evaluation/freshness work at P0). R01's broad resolution/overlay bundle also leaves the initial P0 slice. Retain nonzero incomplete-gate status, single-writer state, input invalidation and authenticated pilot approvals as actual prerequisites. Move profile-compliance evaluation out of §6's “later”: a pilot that depends on approval/semantic governance needs representative verification **before** claiming those paths work.

A reviewable minimal sequence is: (1) explicit pack load + engineering compatibility + resumable run and lock; (2) fixed artifact/projection contracts + one verifier + trusted final-output validation; (3) one Kiokoto design flow and its real schemas/links; (4) deterministic grader controls and controlled comparative evaluation, including the actual governance profile. Add hooks, prompt languages, export formats, and multi-provider abstractions only when a demonstrated pilot need justifies them. Keep DT/RB/TD domain logic in the external Design Pack until a second consumer exists.

## Executed evidence and reproducibility

Commands used included `git -C <clone> rev-parse HEAD`, `git -C <clone> status --porcelain`, `git ls-files`, targeted `nl -ba`/`sed`/`rg` source reads, Python AST/CSV inventories, and `git show 31cbd25:<path>` reads. No dependencies were installed and no full research/suite rerun was performed.

The following compact independent aggregation reproduces the principal AEK checks (uses only committed JSON and stdlib):

```python
import collections, json, statistics, subprocess
sha = '31cbd25'
paths = subprocess.check_output(
    ['git', 'ls-tree', '-r', '--name-only', sha, 'docs/evals'], text=True
).splitlines()
all_trials = []
for path in paths:
    if 'phase05-' not in path or not path.endswith('/eval-run.json'):
        continue
    data = json.loads(subprocess.check_output(['git', 'show', sha + ':' + path]))
    trials = data['trials']
    all_trials.extend(trials)
    print(path, len(trials))
    for arm in dict.fromkeys(t['arm'] for t in trials):
        selected = [t for t in trials if t['arm'] == arm]
        print(arm, collections.Counter(t['outcomes']['acceptance_status'] for t in selected),
              statistics.mean(t['metrics']['wall_clock_seconds'] for t in selected),
              sorted({t['metrics']['context_injected_bytes'] for t in selected}))
print('total', len(all_trials))
```

Recorded output summary from the executed aggregation:

```text
brownfield-billing: 6; native 100.076; aek 121.72266666666667
py-ledger: 15; native 83.58033333333333; aek 129.02133333333333
  no-routing 137.22633333333334; no-skills 117.03633333333333; no-gates 142.003
py-textstats-post-opt: 6; native 46.809; aek 41.61633333333333
py-textstats: 6; native 48.92933333333333; aek 61.836666666666666
ts-taskboard: 6; native 135.89466666666667; aek 156.02833333333334
total 39; native 15/PASS14; aek 15/PASS15; ablations 9/PASS9
```

Tracked source LOC measurement used:

```python
from pathlib import Path
import subprocess
for name in ['sdlc-harness', 'harness-eval', 'spec-kit', 'spec-kitty']:
    root = Path('/tmp/aek-competitors') / name
    files = [root / p for p in subprocess.check_output(
        ['git', '-C', str(root), 'ls-files', 'src'], text=True
    ).splitlines() if p.endswith('.py')]
    print(name, len(files), sum(p.read_bytes().count(b'\n') for p in files))
```

Executed output:

```text
sdlc-harness 26 5102
harness-eval 189 24519
spec-kit 308 85292
spec-kitty 1496 528376
OpenSpec graph inventory: 8 files / 1895 LOC; schema YAML 273 lines
SDLC unittest AST inventory: 11 modules / 152 test definitions
Harbor CSV: 296 rows; frontier-cs-algorithm source=22.05 target=0.94
```

Two stdlib offline probes were executed against pinned source imports. SDLC probe used an HTTP stub returning `verification.verified=True`, `author.login='receipt-approver'`, `committer.login='different-identity'`, and no signing-key identity; `GitHub(...).signature('abc')` returned **`(True, 'receipt-approver')`**. HEK probe replaced only `fingerprint` with a constant digest function and invoked `benchmark(Path('/tmp'), [], [], 1000, .995)`; output **`hit_rate=0.999, provider_verified=False, rc=0`**. These isolate the exact source behaviors; neither is a live API/provider test.

The analysis file's initial SHA-256 was `4d335ff32d88ffcdbeaa8d902bdec0308018f7357d931c9af512ac4a36d181cf`. It is preserved unchanged. This task's explicit restriction to `docs/research/` takes precedence over the repository's general same-commit `STATE.md` update rule; no milestone implementation or state-file change is made. No merge or push is authorized or performed.

Final document consistency check **PASS**: 37 numbered rows (**23 PASS / 11 FAIL / 3 APPROXIMATE**), every R01–R20 present in order, exactly seven ADOPT→ADAPT changes, original analysis SHA-256 unchanged, and branch `codex/aek-competitive-review`. Only this review file is included in the commit. Application/upstream suites remain **NOT_RUN** as stated above.

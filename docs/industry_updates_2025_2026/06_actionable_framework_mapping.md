# 06 — Mapping 2025–2026 SEO & Web Sales Updates to This Repository

Every row below lands in a file already present in this repository. No new module paths are introduced. Cross-references (`U1`–`U9b` for the matrix, `L1`–`L12` for the numeric ledger, `T1`–`T17` for the assertions) tie the sections together.

## 1. Impact Mapping Matrix

| Ref | 2025–2026 update | Repo modules | Required engineering change | Priority |
|---|---|---|---|---|
| U1 | GSC generative AI reporting and Search Analytics API `generativeAi` scope (clicks, CTR, query groups, impression share) | `src/seo_analytics.py`; `src/orchestrator.py`; `src/ai_overview_optimizer.py`; `src/automators/section_e/` | Add the `generativeAi` scope to the existing OAuth flow in `src/seo_analytics.py`. Pull the generative query-group dimension and store it beside classic rows with a `surface` discriminator. Recompute CTR as `clicks ÷ impressions` and impression share as `impressions ÷ eligible impressions`. Pass AI-surface deltas into `src/ai_overview_optimizer.py`. Call the pull from an existing orchestrator phase. | P0 |
| U2a | Core Updates (Dec 2025, Mar 2026, May 2026, Nov 2026, Dec 2026), plus multipart query handling | `src/seo_analytics.py`; `src/decay.py`; `src/orchestrator.py` | Load the dated update calendar (`updates_catalog.json`) as configuration. Tag every anomaly whose measurement window starts within 7 days of an update start with attribution `update_window`. Suppress decay-driven refresh decisions inside those windows. | P0 |
| U2b | Spam Updates (Mar, Jun, Aug, Sep, Dec 2026) targeting AI slop | `src/validation_gates.py`; `src/qa_gatekeeper.py`; `src/humanization_patterns.py`; `src/content_generator.py`; `src/master_copywriter.py`; `src/automators/section_k/` | Add scaled content abuse, thin-section, and doorway checks to the existing gates. Decompose multipart queries into sub-questions in `src/content_generator.py` and assert each sub-question is answered. Block release where anti-slop metrics fail. | P0 |
| U3 | Feb 2026 Discover Core Update (local relevance, anti-clickbait, topical expertise) | `src/content_generator.py`; `src/master_copywriter.py`; `src/validation_gates.py`; `src/entity_extractor.py`; `src/automators/section_i/` | Add a clickbait title and meta-description linter. Require locality entity coverage from `src/entity_extractor.py` for Discover-eligible templates. Require topical depth (sub-topic count, named entity density) before publish. | P1 |
| U4 | Official GEO stance ("GEO is still SEO"), query fan-out coverage, anti-artificial-chunking warning, `llms.txt` ignored by Google | `src/geo_researcher.py`; `src/geo_optimizer.py`; `src/ai_overview_optimizer.py`; `src/content_generator.py`; `src/validation_gates.py`; `src/automators/section_e/` | Set `llms.txt` scoring weight to `0.0` and remove it from scored deliverables. Score query fan-out as `covered sub-queries ÷ total sub-queries` per cluster. Add a single-sentence-section ratio check to detect artificial chunking. Keep SSR HTML deliverable as the substitute signal. | P0 |
| U5 | Core Web Vitals INP below 200ms, SSR requirement for AI fetchers | `src/auditor.py`; `src/technical_seo_auditor.py`; `src/log_analyzer.py`; `src/automators/section_d/` | Read field p75 for LCP, CLS, and INP from CrUX or PSI. Add a JS-disabled raw HTML fetch and diff token coverage against the rendered DOM. Emit `INSUFFICIENT_DATA` when the field sample is under threshold. Use `src/log_analyzer.py` to confirm AI fetcher hits land on server-rendered URLs. | P0 |
| U6 | JSON-LD focus on `Organization`, `Person`, `Product`, `Article`, `LocalBusiness`, `Event` (`FAQ` and `HowTo` rich results retired) | `src/schema_engineer.py`; `src/schema_graph.py`; `src/validation_gates.py`; `src/qa_gatekeeper.py` | Narrow the emitted `@type` allowlist. Add `LocalBusiness` and `Event` templates. Retire `FAQPage` and `HowTo` emission. Keep `@id` unique across the `@graph` and reconcile `Person` and `Organization` nodes against `src/entity_extractor.py`. | P0 |
| U7 | Agentic Commerce (Google UCP, Merchant Center conversational attributes, `handling_cutoff_time`, 500x500 images, Shopify Catalog/ChatGPT discovery, Stripe ACP) | `src/ecommerce_seo.py`; `src/schema_engineer.py`; `src/validation_gates.py`; `src/orchestrator.py` | Extend the product record with conversational attributes, `handling_cutoff_time`, and image dimension validation. Add `Offer` shippingDetails and handling time to `Product` JSON-LD. Add a checkout readiness probe for ACP and UCP surfaces. | P0 |
| U8 | AI Max / PMax (`GENERATE_IMAGE_EXTRACTION` opt-out, first-party customer list exclusions) and Shopify Web Pixel migration | `src/ecommerce_seo.py`; `src/validation_gates.py`; `src/automators/section_d/`; `src/ab_testing.py` | Record the asset-generation opt-out flag and suppress generated image assets while active. Emit the customer list exclusion config and assert it is non-empty. Verify the Web Pixel purchase event fires once per order with deduplication. | P1 |
| U9a | 2026 CRO benchmarks, bot filtering and re-baselining | `src/seo_analytics.py`; `src/ab_testing.py` | Filter bots before any CVR computation. Emit raw and filtered CVR side by side. Report CVR by device and store the three published bands as independent references. Re-baseline on filter rule change. | P0 |
| U9b | Objection-snapping microcopy | `src/master_copywriter.py`; `src/content_generator.py`; `src/validation_gates.py`; `src/automators/section_k/` | Add objection-handling microcopy blocks adjacent to the CTA. Require their presence in the gate for commercial templates. Segment A/B reads by device and by surface. | P1 |

## 2. Numeric Reconciliation Ledger

| Ref | Quantity | Arithmetic | Tolerance |
|---|---|---|---|
| L1 | Generative AI CTR | `CTR = clicks ÷ impressions`, per query group | ±0.0005 absolute |
| L2 | Impression share | `IS = impressions ÷ eligible impressions`, per query group; `0 ≤ IS ≤ 1`; `Σ query-group impressions ≤ surface impressions` | Exact bounds |
| L3 | CVR | `CVR = conversions ÷ sessions`, bot-filtered, split by device | ±0.0005 absolute |
| L4 | Benchmark band consistency | Device minimum blend at any mix = `2.0%`. Global floor `1.6%` sits below `2.0%`, so the global band cannot be derived from the device bands. | Store the three bands independently; record sample mix with each |
| L5 | INP | `p75 ≤ 200ms` (never substitute mean for p75) | Hard threshold |
| L6 | CWV bundle | `LCP ≤ 2500ms`, `CLS ≤ 0.10`, `INP ≤ 200ms`, all at p75, same collection window | Hard threshold, same window |
| L7 | Product image floor | `min(width, height) ≥ 500 px`; area `≥ 250,000 px²` | Zero failures |
| L8 | Artificial chunking ratio | `single-sentence sections ÷ total sections ≤ 0.20` | Ceiling |
| L9 | Query fan-out coverage | `covered sub-queries ÷ total sub-queries ≥ 0.80`, minimum 5 sub-queries per cluster | Ceiling plus floor |
| L10 | Decay accrual | `Σ daily increments over N days = score_N − score_0` | ±1e-6 |
| L11 | Crawl budget partition | `Σ verified bot hits + Σ unverified hits = total parsed log lines` | Exact |
| L12 | Handling cutoff | `0 < cutoff − order_window_start ≤ 24h`; one timezone declared per offer | Exact |

## 3. P0 / P1 / P2 Upgrade Checklist

### P0 (ship before the next publish cycle)
- [ ] **U1:** Add the `generativeAi` OAuth scope and generative query-group pull to `src/seo_analytics.py`; register inside an existing `src/orchestrator.py` phase (`L1`, `L2`).
- [ ] **U2a:** Load `docs/industry_updates_2025_2026/updates_catalog.json` and gate anomaly attribution and decay decisions on it in `src/seo_analytics.py` and `src/decay.py`.
- [ ] **U2b:** Add scaled content abuse, thin-section, and doorway checks to `src/validation_gates.py` and `src/qa_gatekeeper.py`; add multipart query decomposition to `src/content_generator.py`.
- [ ] **U4:** Set `llms.txt` weight to `0.0` in `src/geo_optimizer.py` and `src/automators/section_e/`; add fan-out coverage score and chunking ratio gate.
- [ ] **U5:** Add field p75 INP collection and JS-disabled HTML diff to `src/auditor.py` and `src/technical_seo_auditor.py`; add `INSUFFICIENT_DATA` handling.
- [ ] **U6:** Narrow `@type` allowlist in `src/schema_engineer.py`, retire `FAQPage` and `HowTo`, add `LocalBusiness` and `Event`, and assert `@id` uniqueness in `src/schema_graph.py`.
- [ ] **U7:** Add conversational attributes, `handling_cutoff_time`, and `500×500` image check to `src/ecommerce_seo.py`; add `Offer` shipping and handling to `Product` JSON-LD.
- [ ] **U9a:** Apply bot filtering before CVR in `src/seo_analytics.py` and store the three benchmark bands independently.
- [ ] Enforce assertions `T1`–`T17` in CI.

### P1 (next sprint)
- [ ] **U3:** Clickbait linter, locality entity coverage, and topical depth check in `src/content_generator.py`, `src/master_copywriter.py`, `src/entity_extractor.py`, and `src/automators/section_i/`.
- [ ] **U8:** `GENERATE_IMAGE_EXTRACTION` opt-out handling and customer list exclusion config in `src/ecommerce_seo.py` and `src/validation_gates.py`.
- [ ] **U8:** Shopify Web Pixel purchase-event deduplication checks in `src/automators/section_d/` and `src/ab_testing.py`.
- [ ] **U9b:** Objection-handling microcopy blocks and CTA proximity gate in `src/master_copywriter.py` and `src/validation_gates.py`.
- [ ] **U5:** AI fetcher verification against server-rendered URLs in `src/log_analyzer.py`.

### P2 (backlog)
- [ ] Segment A/B reads by AI surface in `src/ab_testing.py`.
- [ ] Weight decay refresh priority by fan-out coverage in `src/decay.py`.
- [ ] Add benchmark band drift monitoring per device and per surface in `src/seo_analytics.py`.
- [ ] Add ACP and UCP checkout readiness probe reporting to `src/orchestrator.py` output.

## 4. Suggested Automated Test Assertions

| ID | Module under test | Assertion | Fails when |
|---|---|---|---|
| T1 | `src/seo_analytics.py` | For every generative AI row, CTR equals `clicks ÷ impressions` within `0.0005` | Drift beyond tolerance or `impressions == 0` |
| T2 | `src/seo_analytics.py` | Impression share in `[0,1]` and `Σ query-group impressions ≤ surface impressions` | Out of range or double counted |
| T3 | `src/seo_analytics.py` | CVR computed on bot-filtered sessions only; raw and filtered values both emitted | Benchmark comparison uses unfiltered sessions |
| T4 | `src/seo_analytics.py` | Device CVR bands carry source sample and mix; never derive global band from device bands | Derivation function exists |
| T5 | `src/seo_analytics.py` | Anomaly events within ±7 days of a listed update carry attribution `update_window` | Causal alert emitted inside a window |
| T6 | `src/decay.py` | No refresh scheduled where decay signal falls inside an update window | Refresh queued from window-contaminated signal |
| T7 | `src/decay.py` | `Σ daily increments` equals net score change within `1e-6` | Cumulative drift |
| T8 | `src/auditor.py`, `src/technical_seo_auditor.py` | Field p75 `INP ≤ 200ms`, `LCP ≤ 2500ms`, `CLS ≤ 0.10` from one collection window | Threshold exceeded or windows mixed |
| T9 | `src/technical_seo_auditor.py` | JS-disabled raw HTML contains H1, body text, and price; token coverage `≥ 0.90` | Hydration-only content |
| T10 | `src/log_analyzer.py` | Verified bot hits + unverified hits = total parsed log lines | Unaccounted log line |
| T11 | `src/schema_engineer.py`, `src/schema_graph.py` | Emitted `@type` subset of allowlist; `FAQPage == 0`; `HowTo == 0`; unique `@id` | Retired type emitted or duplicate `@id` |
| T12 | `src/ecommerce_seo.py` | Primary image `min(width, height) ≥ 500` and parseable `handling_cutoff_time` with timezone | Either check fails |
| T13 | `src/geo_optimizer.py`, `src/ai_overview_optimizer.py` | `llms.txt` weight `== 0.0`; fan-out coverage `≥ 0.80` with `≥ 5` sub-queries | Non-zero weight or insufficient cluster size |
| T14 | `src/validation_gates.py`, `src/qa_gatekeeper.py` | Single-sentence-section ratio `≤ 0.20` and sentence-length std dev `≥ 4` words | Over-chunked or flat rhythm |
| T15 | `src/ecommerce_seo.py`, `src/validation_gates.py` | Active `GENERATE_IMAGE_EXTRACTION` opt-out blocks generated assets; non-empty exclusion list | Opt-out bypassed or empty exclusion list |
| T16 | `src/ab_testing.py` | Purchase events per order `== 1` after Web Pixel migration; reads stratified by device | Duplicate events or unstratified read |
| T17 | `src/orchestrator.py` | Phase count remains `10`; new checks register as sub-steps of existing phases | Phase count changes |

> **Note on U9a:** The published global CVR floor (`1.6%`) cannot be produced by any weighted mix of the published device bands (lowest device floor is `2.0%`). They come from different benchmark samples — store them independently and never compute one from another.

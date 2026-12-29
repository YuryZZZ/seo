# 08 — Ready-to-Use Checklists, Incident Runbook & Agent Prompts

Copy-paste operational tools built from the Dec 2025 – Dec 2026 SEO & Web Sales findings.

---

## 1. Ranking / Traffic Drop Diagnostic Runbook (5-Minute Triage)

Run in this exact order before touching any page or rewriting content:

1. **Rule out tracking breakage first (especially Shopify):**
   - Did Google Ads purchase conversion timestamps flatline while store orders continued? → Check Shopify **Web Pixel / Checkout extensibility** migration (legacy `Additional Scripts` silently fail).
   - Did analytics bot filtering or session continuity rules change? → Compare *unique user conversion* alongside *session conversion*.
2. **Check if the drop overlaps a Google update window:**
   - Run the bundled helper:
     ```powershell
     python docs/industry_updates_2025_2026/query_updates.py --date 2026-12-09
     ```
   - **If inside a Core Update window** (e.g., `2026-12-02` → `2026-12-18` or `2026-11-10` → `2026-11-24`): **DO NOT** trigger reactive mass rewrites or decay refreshes. Wait until rollout completes + 7 days.
   - **If a sharp cliff hits on `2026-12-08`–`09`, `2026-09-24`–`10-08`, `2026-08-18`–`21`, `2026-06-24`–`26`, or `2026-03-24`–`25`:** Diagnose as **Spam Update** (check scaled AI content, thin pages, intrusive redirects/back-button hijacking, and spammy links).
   - **If Discover-only drop in Feb 2026 (`2026-02-05`–`27`):** Check headline clickbait, local/country relevance, and author expertise.
3. **Separate Classic Organic vs. AI Surface Shifts in GSC:**
   - Pull GSC **Generative AI** metrics (`clicks`, `impressions`, `CTR`, `query groups`, `AI impression share`).
   - Remember: AI Overview / AI Mode **impressions only count when your site gets a clickable link**. An unlinked brand mention registers `0`.
   - High impressions + falling CTR on commodity queries = AI answer absorption (move content up to non-commodity depth, original data, or commercial comparison).

---

## 2. Pre-Publish Content & GEO Gate Checklist

Use before publishing or refreshing any SEO/commercial page:

- [ ] **Non-commodity value:** Contains at least one element an LLM cannot synthesize from generic consensus (proprietary data, real test results, pricing breakdown, firsthand photos, case numbers, expert opinion).
- [ ] **Query fan-out coverage:** Answers the core query **plus** ≥ 4–5 secondary/tertiary sub-questions a user (or AI model) asks next.
- [ ] **No artificial chunking / bot gimmicks:** Natural human prose; single-sentence sections kept `≤ 20%` of total sections; no Markdown bloat purely for scrapers.
- [ ] **No clickbait (Discover safety):** Title accurately reflects substance; regional/local entity signals included where relevant.
- [ ] **Verifiable E-E-A-T:** Named author (`Person` schema) linked to credentials, publishing/updated dates accurate.
- [ ] **Commercial pages only — Objection-snapping microcopy:** Risk-reversal / fit / delivery / guarantee microcopy placed immediately next to the primary CTA.

---

## 3. Technical SEO & Schema Pre-Launch Checklist

- [ ] **SSR / SSG verified:** Disable JavaScript (raw HTTP fetch) and confirm `<h1>`, primary body copy, price/stock, and JSON-LD are all present in the initial HTML payload.
- [ ] **Core Web Vitals (p75 field data, same window):** `INP ≤ 200ms`, `LCP ≤ 2500ms`, `CLS ≤ 0.10`.
- [ ] **JSON-LD allowlist check:** Use `Organization`, `Person`, `Product`, `Article`, `LocalBusiness`, `Event` with unique `@id`s. Do **not** rely on retired `FAQPage` / `HowTo` rich results.
- [ ] **Clean crawlability:** Zero multi-hop redirect chains (`301 → 301 → 200`); XML sitemap contains canonical, absolute, indexable URLs with accurate `lastmod`.
- [ ] **Log check:** Confirm AI user-agent fetchers and Googlebot receive `200 OK` on SSR pages (not rate-limited or JS-walled).
- [ ] **`llms.txt` reality check:** Optional developer aid only; zero priority over sitemaps, SSR, internal linking, and schema.

---

## 4. E-Commerce / Agentic Commerce Feed & CRO Checklist

### Product Feed & Merchant Center (Google UCP + ChatGPT / Shopify Catalog)
- [ ] Primary product image resolution **`≥ 500×500 px`** across all categories.
- [ ] Conversational attributes populated: common product Q&As, compatible accessories, sizing specifics, substitutes.
- [ ] Logistics fields populated: `handling_cutoff_time` (with explicit timezone), `minimum_order_value`.
- [ ] Loyalty fields populated where applicable: `loyalty_program_label`, `loyalty_tier_label`.
- [ ] Optional `video_link` added for multimodal AI visibility.
- [ ] Shopify stores: confirm **Shopify Catalog / Agentic Storefronts** syndication is clean and product descriptions carry rich semantic use-case context.
- [ ] Checkout readiness: guest checkout enabled, one-tap wallets (`Shop Pay`, `Apple Pay`, `Google Pay`, `PayPal`) on PDP/cart.

### High-ROI CRO Quick Audit (2026 Benchmarks)
- [ ] Benchmark *separately* by device (do not blend): **Mobile `2.0%–2.5%`**, **Desktop `4.5%–5.0%`**, Shopify top-20% **`2.9%–4.1%+`**.
- [ ] PDP image gallery follows narrative order: (1) core utility, (2) real-world scale, (3) fear/durability proof, (4) collapsible specs.
- [ ] Above-the-fold passes the **3-second confidence rule** (*why trust this brand* + *why buy now*).
- [ ] Segment A/B tests by traffic source (paid social ≠ organic search ≠ email).

---

## 5. Paid Media Protection Checklist

### Google Ads (AI Max & PMax)
- [ ] **Audit PMax `GENERATE_IMAGE_EXTRACTION` (default ON since `2026-12-04`):** Explicitly set `OPTED_OUT` for any campaign whose landing pages contain noisy/unbranded imagery.
- [ ] **Exclude first-party customer lists** in PMax where goal is net-new customer acquisition.
- [ ] **Use channel prioritization (`High` / `Low`)** to stop PMax from starving high-intent standard Search/Shopping.
- [ ] **Audit PMax channel/network split** (Search, Search Partners, YouTube, Display, Gmail, Discover, Maps) for brand cannibalization.
- [ ] **AI Max search terms:** Enforce negative keywords and brand exclusions after DSA migration.

### Meta Ads & TikTok Shop
- [ ] **Meta Andromeda + GEM:** Prioritize creative diversity (distinct hooks, formats, angles) over manual micro-audience slicing.
- [ ] **TikTok Shop:** Keep bulk catalog fields & category templates clean for in-app checkout conversion.

---

## 6. Reusable LLM / Agent System Rule Block (Copy-Paste)

Paste this block into any content, audit, or strategy agent prompt in this repository:

```text
2026 SEO, GEO & WEB SALES OPERATING RULES (MANDATORY):
1. Treat GEO as core SEO: AI Overviews & AI Mode pull from Google's core index via RAG + query fan-out. Cover 4-5+ sub-questions deeply. Never use artificial "content chunking" or bot-only Markdown hacks. Do not score or prioritize llms.txt.
2. Anti-slop & Core Update survival: Every draft must deliver non-commodity value (original data, firsthand insight, concrete proof, verifiable authorship). No clickbait headlines (Discover safe).
3. Technical & Schema: Require SSR/SSG HTML (critical text/price/JSON-LD visible without JS), p75 INP <= 200ms, and JSON-LD focused on Organization, Person, Product, Article, LocalBusiness, Event (never emit retired FAQPage/HowTo for organic rich snippets).
4. Measurement: Track GSC Generative AI clicks, CTR, query groups, and impression share (impressions require a clickable link). Never diagnose a drop without checking Dec 2025–Dec 2026 Google update windows via updates_catalog.json.
5. E-Commerce & Web Sales: Optimize for agentic commerce (500x500+ images, conversational product attributes, handling_cutoff_time, loyalty tags, Stripe ACP / Google UCP readiness), objection-snapping microcopy next to CTAs, and device-segmented CRO (mobile vs desktop).
6. Paid Media Guardrails: Flag PMax GENERATE_IMAGE_EXTRACTION (default ON since 2026-12-04), require first-party customer exclusions for acquisition, and verify Shopify Web Pixel purchase tracking.
```

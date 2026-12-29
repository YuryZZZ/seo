# 03 — Technical SEO Standards (2026)

## 1. Structured Data & Schema Markup (Context Layer for LLMs)
- **Strategic shift:** Schema markup moved from chasing legacy SERP rich snippets to acting as a **machine-readable context/translation layer** for LLMs and RAG pipelines.
- **Format & placement:** Clean **JSON-LD** in the document `<head>`, strictly aligned with visible page content and explicit entities.
- **Deprecated/low-impact types:** Generic `FAQ` and `HowTo` rich results remain retired for standard organic listings; avoid spending effort solely for legacy SERP accordions.
- **Priority schema types:**
  - `Organization`
  - `Person` (verifiable authorship / E-E-A-T)
  - `Product` (pricing, availability, attributes, reviews)
  - `Article`
  - `LocalBusiness`
  - `Event`

## 2. Core Web Vitals & Rendering Reality
- **INP (`Interaction to Next Paint`):** Remains the most commonly failed Core Web Vital — roughly **40%–43% of sites** still fail the `<200ms` (p75 field data) threshold. Main causes: heavy JS bundles, unoptimized third-party tags, and long main-thread tasks.
- **Server-Side Rendering (SSR) / Static Generation:** Because many AI crawlers and lightweight fetchers **do not reliably execute heavy client-side JavaScript (CSR)**, SSR/SSG is critical so raw semantic HTML, copy, and JSON-LD are present in the initial response payload (simultaneously improving LCP and AI discoverability).

## 3. Crawl Budget, Sitemaps & Log Analysis
- Eliminate multi-hop redirect chains (`301 → 301 → 200`).
- Keep XML sitemaps clean: canonical, absolute, indexable URLs only, with accurate `lastmod` timestamps.
- Monitor **server log files** to distinguish traditional search crawlers (Googlebot, Bingbot) from AI user-agent fetchers and prevent rate-limiting or blocking high-value crawl activity.

## 4. Checklist for Technical Audits
- [ ] All core pages deliver full content & JSON-LD via SSR/SSG (no CSR-only critical text).
- [ ] p75 field **INP < 200ms** verified via CrUX / GSC.
- [ ] Schema graph links `Organization` → `Person` → `Article`/`Product` cleanly using explicit entity `@id`s.
- [ ] Zero redirect chains/loops; clean canonical XML sitemaps.
- [ ] Server logs audited for AI fetcher status codes and crawl traps.

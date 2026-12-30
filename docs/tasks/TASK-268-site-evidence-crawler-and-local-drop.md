# TASK-268 — 403-Resilient Site Evidence Crawler & Local File Drop Ingestor (`site_evidence_crawler.py`)

- **Sprint**: Product Sprint 1 (`neon-4`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/site_evidence_crawler.py`
  - `waterfall-content-os/waterfall-content-os/tests/test_site_evidence_crawler.py`

## Summary
- Built stdlib-only `site_evidence_crawler.py` supporting BOTH:
  1. `ingest_local_site_files(paths, site_url)` — offline HTML/Markdown/TXT/JSON directory & file ingestor extracting structured page records (`url`, `title`, `meta_description`, `headings`, `text_blocks`, `json_ld`, `page_role` across 8 roles).
  2. `crawl_site_pages(site_url, max_pages, timeout_seconds, fetcher)` — SSRF-guarded polite crawler prioritizing `/about`, `/services`, `/case-studies`, `/pricing`, `/reviews`, `/contact` and cleanly reporting HTTP `403`/`401`/`429`/Cloudflare blocks with actionable fallback instructions to Local File Drop instead of crashing.
- Added 37 unit tests covering multi-format ingestion, 403/Cloudflare graceful fallback, 23 SSRF/malformed-URL cases, CLI `--json`, and AST hygiene.

## Verification Evidence
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_site_evidence_crawler.py -q`
  - Exit `0`: **`37 passed in 1.86s`** (`0 failed`, `0 skipped`, `0 warnings`).

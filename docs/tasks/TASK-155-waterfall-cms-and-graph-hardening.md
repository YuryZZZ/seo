# TASK-155 — Waterfall Local CMS Release Pack Integrity & Local Graph Endpoint SSRF/Input Hardening

- **Status:** COMPLETED & VERIFIED (Local-First Wave 4)
- **Date:** 2026-12-30
- **Owner:** Wave 4 `Wave4-Neon-2` (Orchestrator verified)

## Summary of Changes

1. **`waterfall-content-os/waterfall-content-os/scripts/local_cms_exporter.py` (`+346/-` lines)**
   - Added safe MDX YAML frontmatter serialization (`_yaml_double_quoted` using `json.dumps` with NUL stripping and Unicode line-separator escaping) plus `_single_line_md_text()` to prevent YAML corruption and frontmatter key injection.
   - Removed fabricated current-date `<lastmod>` stamps; added `_normalize_iso_lastmod()` and `_extract_article_lastmod()` to emit `<lastmod>` only from verified per-article ISO-8601 dates (omitting when absent, failing closed on malformed dates).
   - Added `_is_placeholder_host()`, `_validate_site_base_url()`, and `_validate_canonical_url()` rejecting RFC 2606 placeholder origins (`example.com`/`example.org`/`example.net` and subdomains), embedded credentials, non-`http(s)` schemes, and silent `https://localhost/{slug}` sitemap fallbacks with `ReleasePackValidationError`.
   - Added fail-closed duplicate normalized slug detection across batch articles (including post-72-char `_slugify` truncation collisions) and duplicate `<loc>` checks in `_build_sitemap_xml()`.
2. **`waterfall-content-os/waterfall-content-os/scripts/local_graph_endpoints.py` (`+278/-` lines)**
   - Added `_validate_local_endpoint_url()` and `_is_allowlisted_host()` on `runner_url`/`proxy_url`: allows only `http`/`https`, blocks embedded credentials, cloud metadata/link-local/unspecified/multicast addresses (`169.254.169.254`, `fe80::/10`, `metadata.google.internal`, `0.0.0.0`, etc.), and restricts local mode to loopback unless explicitly allowlisted via `LOCAL_GRAPH_ALLOWED_HOSTS` / `WATERFALL_LOCAL_GRAPH_ALLOWED_HOSTS` (returning HTTP `400` on invalid URLs).
   - Added `_parse_strict_bool()` for `dry_run`, `defer_media`, and `include_raw_pipeline_state` so `"false"` never evaluates to `True` (invalid types return HTTP `400`).
   - Sanitized HTTP `500` and `404` responses to log server-side and return generic error payloads without leaking raw exception types, paths, or secrets.
3. **Regression Tests (`waterfall-content-os/waterfall-content-os/tests/test_local_cms_and_graph_hardening.py`, new)**
   - Covers YAML injection resistance, honest `<lastmod>`, placeholder origin rejection, duplicate/truncated batch slug collisions, SSRF/loopback/allowlist validation, strict boolean parsing, and sanitized HTTP `500` payloads.

## Verification Evidence

- Orchestrator pytest: `.\venv\Scripts\python.exe -m pytest waterfall-content-os/waterfall-content-os/tests/test_local_cms_and_graph_hardening.py waterfall-content-os/waterfall-content-os/tests/test_local_cms_exporter.py waterfall-content-os/waterfall-content-os/tests/test_local_graph_endpoints.py -q` -> exit `0`, **`17 passed in 14.35s`**.
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.

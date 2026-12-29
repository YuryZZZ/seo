# TASK-106: W3C Server-Timing, HTTP 103 Early Hints, Resource Hints & Critical Request Chain Engine

**Status**: DONE  
**Component**: `src/api/server_timing_engine.py`, `src/api/schemas.py`, `src/api/routes/server_timing.py`, `tests/test_api_server_timing.py`  
**Completed**: 2026-09-07T08:20:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `536f5806-f849-4c78-b152-068e15567aae/task-27`)  
**Related**: TASK-088 (Core Web Vitals & CrUX Diagnostic Engine), TASK-097 (Multi-Region CDN Edge Caching Engine), TASK-100 (JavaScript Rendering Budget & DOM Depth Engine), TASK-104 (CWV RUM INP & LoAF Engine)  

---

## 1. Goal & Requirements

1. **W3C Server-Timing Specification Parsing & TTFB Attribution**:
   - Parse RFC / W3C `Server-Timing` headers:
     * Syntax: `metric;dur=123.4;desc="Description", cache;desc="HIT"`
     * Extraction of metric name, duration in milliseconds, and optional description.
   - Stage category classification:
     * `database`: `db`, `sql`, `query`, `postgres`, `mongo`, etc.
     * `caching`: `cache`, `redis`, `memcached`, `cdn`, etc.
     * `rendering`: `render`, `template`, `ssr`, `view`, etc.
     * `authentication`: `auth`, `session`, `token`, `jwt`, etc.
     * `upstream_network`: `api`, `gateway`, `upstream`, `proxy`, etc.
   - Performance Attribution:
     * Calculate server execution vs total TTFB ratio.
     * Flag bottlenecks where server processing $>500\text{ms}$ or any single stage consumes $>50\%$ of server time.

2. **Resource Hints & Anti-Pattern Auditing**:
   - Analyze HTML `<link rel="..." href="..." as="..." crossorigin="...">` tags and HTTP `Link` headers.
   - Supported hint types: `preload`, `preconnect`, `prefetch`, `dns-prefetch`, `modulepreload`, `prerender`.
   - Comprehensive anti-pattern heuristic detection:
     * `MISSING_AS_ATTRIBUTE`: `preload` missing `as` attribute (defaults to low priority, fails to preload correctly).
     * `FONT_PRELOAD_MISSING_CROSSORIGIN`: Web fonts preloaded without `crossorigin` attribute (leads to double-download due to CORS anonymous requirement).
     * `EXCESSIVE_PRECONNECT`: More than 3 unique `preconnect` origins (exhausts HTTP/2 socket limits, causes head-of-line blocking).
     * `REDUNDANT_DNS_PREFETCH`: Both `dns-prefetch` and `preconnect` declared for the identical domain.
     * `UNUSED_OR_LATE_PRELOAD`: Preloading non-critical resources like footer scripts or below-the-fold assets.
     * `PRELOAD_AND_PREFETCH_COLLISION`: Simultaneously declaring `preload` and `prefetch` on the same resource.
   - Composite Health Scoring (0.0 - 100.0) with risk bands: `OPTIMAL` ($\ge 85$), `ACCEPTABLE` (70-84), `DEGRADED` (50-69), `CRITICAL` ($<50$).

3. **Critical Request Chain (CRC) Analysis**:
   - Trace render-blocking resource dependencies (HTML $\to$ CSS $\to$ `@import` or Web Font $\to$ Synchronous JS).
   - Compute maximum chain depth, estimated serial round-trip latency, and total critical transfer byte weight.
   - Generate prioritized remediation steps to flatten deep chains ($>2$ hops) and reduce critical weight ($>150\text{KB}$).

4. **HTTP 103 Early Hints (RFC 8297) & Server Rule Generation**:
   - Formulate standard RFC 8297 `Link` headers for pre-warming connections and streaming critical assets before the 200 OK body.
   - Multi-platform server configuration generation:
     * Cloudflare Workers (`Response(..., { status: 103, headers: { 'Link': ... } })`)
     * Nginx (`add_header Link ...;` with `early_hints on;`)
     * Apache (`Header add Link ...`)
     * Next.js (`next.config.js` headers array)

5. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `ResourceHintType(str, Enum)`
   - `ServerTimingMetric`
   - `ServerTimingAuditRequest`, `ServerTimingAuditResponse`
   - `ResourceHintItem`
   - `CriticalRequestNode`
   - `ResourceHintAuditRequest`, `ResourceHintAuditResponse`
   - `EarlyHintsGenerationRequest`, `EarlyHintsGenerationResponse`
   - `ServerTimingStandardsResponse`

6. **FastAPI Endpoints (`src/api/routes/server_timing.py`)**:
   - `POST /api/v1/server-timing/audit-timing`
   - `POST /api/v1/server-timing/audit-hints`
   - `POST /api/v1/server-timing/generate-early-hints`
   - `GET /api/v1/server-timing/catalog`

---

## 2. Verification Evidence

- **Unit & Integration Test Suite (`tests/test_api_server_timing.py`)**:
  - `37 / 37 passed in 74.53s` with 0 failures across 7 test classes.
- **Statement Code Coverage**:
  - `src/api/routes/server_timing.py`: **100%** (53 / 53 statements).
  - `src/api/server_timing_engine.py`: **95%** (316 / 332 statements).
  - **Combined Coverage**: **96%** (369 / 385 statements), far exceeding the 60% requirement.
- **Multi-Suite Regression Verification**:
  - Ran `pytest tests/test_api_server_timing.py tests/test_api_inp_loaf.py tests/test_api_entity_embedding.py tests/test_api_cwv.py -v`.
  - Result: **125 / 125 passed in 23.29s** with 0 regressions.
- **Standing Cron Daemon Status**:
  - Active: `536f5806-f849-4c78-b152-068e15567aae/task-27` (`0 * * * *`).


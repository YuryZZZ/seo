# TASK-104: Core Web Vitals Real-User Monitoring (RUM), Interaction to Next Paint (INP) & Long Animation Frame (LoAF) Diagnostic Engine

**Status**: DONE  
**Component**: `src/api/inp_loaf_engine.py`, `src/api/schemas.py`, `src/api/routes/inp_loaf.py`, `tests/test_api_inp_loaf.py`  
**Started**: 2026-09-07T00:15:00+01:00  
**Completed**: 2026-09-07T08:07:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `536f5806-f849-4c78-b152-068e15567aae/task-27`)  
**Related**: TASK-088 (Core Web Vitals & CrUX Diagnostic Engine), TASK-091 (Crawler Log Budget Intelligence), TASK-100 (DOM Depth & Hydration Budget Engine), TASK-102 (GEO & Information Gain Engines), TASK-103 (SERP Snippet Preview Engine)  

---

## 1. Goal & Requirements
1. **Official Interaction to Next Paint (INP) Specification**:
   - Accurately models the Google Web Vitals v4 INP standard:
     * In-page interaction sampling: evaluates all tap, click, and keypress gestures throughout the full session lifecycle.
     * Outlier protection: for sessions with $\le 50$ interactions, INP is the maximum interaction duration. For sessions with $> 50$ interactions, drops the worst interaction for every 50 interactions (i.e. selects the $(100 - 2 \times \lfloor N/50 \rfloor)$-th percentile equivalent to Chrome's 98th-percentile rule).
     * Field aggregation: computes 75th percentile (p75) and 90th percentile (p90) across user sessions.
     * Status rating thresholds:
       - `GOOD`: $\le 200\text{ ms}$
       - `NEEDS_IMPROVEMENT`: $> 200\text{ ms}$ and $\le 500\text{ ms}$
       - `POOR`: $> 500\text{ ms}$

2. **INP Subpart Latency Decomposition**:
   - Deconstructs total interaction latency into 3 discrete subparts:
     * **Input Delay**: Queue waiting time from user action to initial event listener execution (identifies main-thread saturation from background tasks and 3rd-party tags).
     * **Processing Duration**: Sum of JavaScript execution time spent in all synchronous event listener callbacks.
     * **Presentation Delay**: Time elapsed from event handler resolution to final frame rasterization and display compositing (detects layout thrashing, DOM recalcs, and expensive paint cycles).
   - Identifies the primary bottleneck phase with relative latency share percentage.

3. **Long Animation Frame (LoAF) API Attribution**:
   - Ingests W3C Long Animation Frame API entries ($> 50\text{ ms}$ frame render times).
   - Correlates LoAF entries with user interaction timestamps.
   - Extracts culprit script attribution:
     * Script source URLs, inline origins, and function names.
     * Invoker types (`event-listener`, `user-callback`, `resolve-promise`, `reject-promise`, `classic-script`, `module-script`).
     * Script execution duration vs style & layout recalculation duration.
     * Blocking duration ($> 50\text{ ms}$ task chunks).
   - Identifies top offending first-party vs third-party script assets.

4. **Actionable Remediation Strategy Engine**:
   - Generates contextual engineering recommendations and code solutions based on the identified bottleneck:
     * Main-thread yielding: `scheduler.yield()` polyfills, microtask chunking, `setTimeout(..., 0)` breaking points.
     * Event debouncing and passive event listeners.
     * Web Worker offloading for CPU-intensive calculations.
     * Rendering optimization: avoiding forced synchronous reflows, CSS `content-visibility`, container queries.

5. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `InpRating`, `InpBottleneckSubpart`, `LoafInvokerType` enums.
   - `InpSubpartTimings`, `LoafScriptAttribution`, `LoafEntry`.
   - `RumInteractionSample`, `InpSessionSummary`, `InpDiagnosticAnalysis`.
   - `RumAuditRequest`, `RumAuditResponse`.
   - `SingleInteractionAuditRequest`, `SingleInteractionAuditResponse`.
   - `LoafStandardsCatalogResponse`.

6. **FastAPI Endpoints (`src/api/routes/inp_loaf.py`)**:
   - `POST /api/v1/inp-loaf/audit`: Aggregated RUM session corpus audit with field p75/p90 and LoAF attribution.
   - `POST /api/v1/inp-loaf/interaction`: Granular single-interaction latency diagnostic.
   - `GET /api/v1/inp-loaf/standards`: Authoritative Web Vitals and LoAF standards catalog.

7. **Verification Gates**:
   - $\ge 60\%$ statement coverage on new/changed code (achieved **99% combined coverage**).
   - Negative and error-path unit and route tests (400, 422, 500).
   - 100% pass rate in `tests/test_api_inp_loaf.py` (33/33 passed).
   - Multi-suite regression verification with 0 regressions.

---

## 2. Verification Evidence
- **Standing Daemon**: Registered `0 * * * *` background schedule (`536f5806-f849-4c78-b152-068e15567aae/task-27`).
- **Unit & Route Tests**: 33/33 passed in `tests/test_api_inp_loaf.py` in 27.88s with 0 failures.
- **Coverage**:
  * `src/api/inp_loaf_engine.py`: 188/191 statements covered (**98%**).
  * `src/api/routes/inp_loaf.py`: 41/41 statements covered (**100%**).
  * Total combined: 229/232 statements covered (**99%**).
- **FastAPI Router Integration**: Verified inclusion in `src/api/routes/__init__.py`.

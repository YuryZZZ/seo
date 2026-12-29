# TASK-102: AI Search Engine Optimization (GEO) & LLM Perplexity Citation Optimizer Engine

**Status**: COMPLETED  
**Component**: `src/api/geo_optimizer_engine.py`, `src/api/schemas.py`, `src/api/routes/geo_optimizer.py`, `tests/test_api_geo_optimizer.py`  
**Started**: 2026-09-06T22:00:00+01:00  
**Completed**: 2026-09-06T22:12:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-084 (Content Outlines), TASK-086 (E-E-A-T), TASK-087 (GEO Simulator), TASK-098 (Mobile-First Parity), TASK-099 (Edge Prerendering & Anti-Cloaking), TASK-100 (Internal PageRank)  

---

## 1. Goal & Requirements
1. **Generative Engine Optimization (GEO) & LLM Citation Optimizer (`src/api/geo_optimizer_engine.py`)**:
   - **Direct Answer / BLUF (Bottom Line Up Front) Evaluator**:
     * Audits the opening 40-70 words of content for direct, high-value factual resolution of the user query.
     * Flags preamble filler clichés ("In today's digital landscape...", "When it comes to...", "It is widely known that...").
     * Computes a dedicated BLUF Score (0.0 to 100.0).
   - **Information Gain & Data Point Density Analyzer**:
     * Detects original empirical data, quantitative metrics, percentages (`\d+%`), currency values (`\$\d+`), temporal anchors (`2024-2026`), and named comparative studies.
     * Computes `data_point_density` (metrics per 1,000 words) and assigns an `InformationGainGrade` (`exceptional`, `strong`, `moderate`, `low`, `commodity`).
   - **RAG Chunkability & Contextual Coherence Engine**:
     * Evaluates semantic chunk segmentation for vector retrieval databases.
     * Identifies unanchored pronouns at chunk boundaries ("This enables...", "They found...", "It is important...").
     * Audits chunk token length (ideal 150-400 tokens) and heading proximity.
   - **Multi-Model Citation Propensity Model**:
     * Computes engine-specific retrieval and citation scores (0.0 - 100.0) for:
       - **Google AI Overviews**: High weight on clean BLUF, H2 question formatting, bulleted extractability.
       - **Perplexity Pro**: High weight on verified citations, recent year anchors, quantitative density.
       - **OpenAI SearchGPT**: High weight on conversational tone, clear primary entity definitions.
       - **Claude 3.5 Sonnet / Gemini 1.5 Pro**: High weight on structured reasoning, analytical depth, low fluff.
   - **Remediation & Direct Synthesis**:
     * `synthesize_bluf`: Automatically generates an optimized, high-density BLUF answer block for target queries.
     * `audit_rag_chunks`: Produces chunk-by-chunk diagnostics with remediation recommendations.
   - **Authoritative Reference Catalog**:
     * Published guidelines on LLM retrieval heuristics, citation ranking factors, and anti-patterns.

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `GeoPlatform` enum
   - `InformationGainGrade` enum
   - `GeoAuditRequest` and `GeoAuditResponse` models
   - `BlufSynthesisRequest` and `BlufSynthesisResponse` models
   - `RagChunkAuditRequest` and `RagChunkAuditResponse` models
   - `GeoStandardsCatalogResponse` model

3. **FastAPI Endpoints (`src/api/routes/geo_optimizer.py`)**:
   - `POST /api/v1/geo-optimizer/audit`: Full GEO content and citation propensity audit.
   - `POST /api/v1/geo-optimizer/synthesize-bluf`: Generate / refine high-impact BLUF block.
   - `POST /api/v1/geo-optimizer/chunk-audit`: RAG semantic chunk boundary diagnostic.
   - `GET /api/v1/geo-optimizer/benchmarks`: Authoritative GEO criteria and model benchmarks.

4. **Verification Gates**:
   - >60% statement coverage on changed code (>90% target).
   - Negative and error-path unit and route tests.
   - 100% pass rate in `tests/test_api_geo_optimizer.py`.
   - Zero regressions across full multi-suite regression pack.

---

## 2. Verification Evidence

### Automated Test Suite Results
- **Command**: `python -m pytest tests/test_api_geo_optimizer.py -v --cov=src.api.geo_optimizer_engine --cov=src.api.routes.geo_optimizer --cov-report=term-missing`
- **Result**: `44 passed in 37.14s (100% pass rate)`
- **Statement Coverage**:
  * `src/api/geo_optimizer_engine.py`: **99%** (243/245 statements)
  * `src/api/routes/geo_optimizer.py`: **100%** (52/52 statements)
  * Total Changed Lines Coverage: **99%** (295/297 statements, far exceeds >60% L2 policy requirement)

### Multi-Suite Regression Test Suite
- **Command**: `python -m pytest tests/test_api_geo_optimizer.py tests/test_api_pagerank.py tests/test_api_dom_rendering.py tests/test_api_edge_prerender.py tests/test_api_mobile_parity.py -v`
- **Result**: `178 passed, 1 warning in 28.40s (0 regressions)`



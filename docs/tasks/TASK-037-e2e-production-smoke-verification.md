# TASK-037: End-to-End Production Smoke & Container Integration Verification

**Status:** DONE  
**Phase:** VALIDATE & ADVANCE  
**Created:** 2026-09-05T16:00:00+01:00  
**Completed:** 2026-09-05T16:05:00+01:00  

---

## Objective
Establish and execute an end-to-end production smoke test suite verifying complete integration across all service entrypoints (FastAPI `src.api.main:app`, Flask `main:app`, and `SEOGEOOrchestrator`). Ensure health and readiness probes, agent registries, background job lifecycles with real SEO artifact generation, and keyword framework creation function correctly without simulation stubs.

## Changes & Implementation
1. **`tests/test_e2e_production_smoke.py`**:
   - Created dedicated production smoke suite testing:
     - **FastAPI Metadata & Probes**: Root endpoint `/` (metadata, OpenAPI/docs), `/api/v1/health` (healthy, 1.0.0), `/api/v1/ready` (ready), `/api/v1/metrics` (active agent counters).
     - **Agent Registry**: `/api/v1/agents` returning active agent metadata (including `master_copywriter`, `ia_architect`, `schema_engineer`).
     - **Real Job Lifecycle**: Submitting `/api/v1/jobs`, polling status, and verifying completed `RowPayloadResponse` containing real orchestrator outputs (`bluf_paragraph`, `canonical_url`, `h2_questions`, `post_content`, `focus_keyword`).
     - **Framework Generation**: `/api/v1/framework/seo` generating topic clusters, keyword counts, and content structures.
     - **Flask Cloud Run Probes**: `/health` and `/api/v1/analyze` executing `SEOGEOOrchestrator` analysis.

2. **`src/api/routes/health.py`**:
   - Modernized `datetime.utcnow()` to `datetime.now(timezone.utc)` for compliance with Python 3.12+ standards.

## Verification Evidence
- `pytest tests/test_e2e_production_smoke.py`: **8/8 passed** in 72.29s.
- Verified both FastAPI (`uvicorn src.api.main:app`) and Flask (`python main.py`) produce consistent, valid payloads and clean HTTP responses.

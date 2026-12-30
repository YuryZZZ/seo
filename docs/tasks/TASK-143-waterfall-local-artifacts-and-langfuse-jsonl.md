# TASK-143 — Waterfall Local Artifact Serving, Offline Langfuse JSONL Sink & Local Env Parsing Hardening

- **Status:** COMPLETED & VERIFIED (Local-First Wave 2)
- **Date:** 2026-12-30
- **Owner:** Wave 2 Neon-2 (Waterfall Local Artifacts & Offline Telemetry Engineer), approved & merged by Orchestrator

## Summary of Changes

1. **Local Artifact Read API (`waterfall-content-os/waterfall-content-os/scripts/local_state_store.py`)**
   - Added `LocalStateStore.read_artifact_bytes(name, *, bucket=None) -> tuple[bytes, str, str] | None` supporting published `output/<job_id>/<file>` deliverables, `bucket="local-output"`, and bucketed objects under `objects/<bucket>/...`.
   - Enforced strict `_normalize_rel_path(..., strict=True)` + `Path.resolve()` containment inside `output_dir` / `objects_dir` (rejecting `..`, `.`, null bytes, control chars, backslashes, absolute/drive paths, and unsafe bucket names with `ValueError`).
   - Added `_guess_content_type()` with sidecar `.meta.json` `content_type` resolution (without letting generic `application/octet-stream` mask known `.html`/`.md`/`.json` extensions).
2. **Local HTTP Artifact File Endpoint (`waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py`)**
   - Added `GET /v2/published-artifacts/file?name=<rel_path>[&bucket=<bucket>][&download=1]` in both `dispatch_local_request` and `LocalWaterfallV2Handler.do_GET` / `_send_bytes`.
   - Returns `200` with accurate `Content-Type`, `X-Content-Type-Options: nosniff`, and sanitized `Content-Disposition: attachment; filename="..."` when `download=1`; returns `400` on invalid/traversal params, `404` when missing, and `405` on non-GET.
   - Preserves all Wave 1 local runtime hardening (`_LOCAL_STATE_STORE`, strict localhost CORS with `403` on untrusted `OPTIONS`, strict JSON object validation).
3. **Offline Langfuse JSONL Trace Sink (`waterfall-content-os/waterfall-content-os/scripts/langfuse_client_v2.py`)**
   - Added optional `local_trace_path` parameter (falling back to `WATERFALL_LOCAL_TRACES_FILE` in dry-run mode) to `LangfuseClientV2`, with thread-safe fail-open single-write JSONL append (`_append_local_trace_jsonl`) and `load_local_traces()` / `read_local_traces()` reload helpers.
   - Wired `_dry_run_events()` into `list_traces`, `list_observations`, and `list_scores` so offline traces persist across restarts without duplicating buffered events; surfaced `local_trace_path` in CLI `--status`.
4. **Local `.env` quote & inline-comment parsing (`waterfall-content-os/waterfall-content-os/scripts/local_env_loader.py`)**
   - Fixed `parse_env_text` to handle UTF-8 BOM, `export`, single/double-quoted values followed by inline `#` comments, and space/tab-preceded inline comments on unquoted values; added `WATERFALL_LOCAL_TRACES_FILE` to `KNOWN_LOCAL_SAFE_VARS`.
5. **Regression tests (`waterfall-content-os/waterfall-content-os/tests/test_local_artifact_serving_and_traces.py`)**
   - Added 9 tests (28 subtests) covering `read_artifact_bytes`, E2E local HTTP artifact download/preview + security headers + CORS + traversal rejection, offline Langfuse JSONL persistence/resilience/fail-open, and `local_env_loader` quote/comment/BOM edge cases.

## Verification Evidence

- Command: `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_local_artifact_serving_and_traces.py waterfall-content-os/waterfall-content-os/tests/test_local_runtime_hardening.py waterfall-content-os/waterfall-content-os/tests/test_local_waterfall_server.py -v`
- Observed result: `41 passed, 28 subtests passed in 139.94s (0:02:19)`.
- Zero GCP or paid API calls; zero unrelated files staged.

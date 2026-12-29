# TASK-110: Video SEO, VideoObject Schema, Key Moments (Clip & SeekToAction) & Video Rich Result Optimization Engine

**Status**: COMPLETED  
**Component**: `src/api/video_seo_engine.py`, `src/api/schemas.py`, `src/api/routes/video_seo.py`, `tests/test_api_video_seo.py`  
**Started**: 2026-09-07T09:51:30+01:00  
**Completed**: 2026-09-07T09:56:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `536f5806-f849-4c78-b152-068e15567aae/task-27`)  
**Related**: TASK-083 (Schema.org Validation Engine), TASK-107 (XML Sitemap Index & Google Video Sitemap Extension), TASK-108 (Next-Gen Image Optimization & Media SEO), TASK-109 (Local SEO & NAP Engine)

---

## 1. Goal & Architectural Requirements

1. **Duration Normalization & Parsing Engine**:
   - Bi-directional conversion between common duration strings (`PT1M33S`, `PT15M`, `PT1H23M45S`, `MM:SS`, `HH:MM:SS`, and raw seconds) and ISO 8601 duration format.
   - Robust regex parsing handling hours, minutes, and seconds fractions.

2. **Google Video Page Indexing Requirements & Readiness Audit**:
   - Determine **primary video eligibility**: Google Video Page Indexing requires video to be the primary content of the page (not secondary, background, or below multiple screenfuls of irrelevant text).
   - Enforce player display dimensions: minimum $256 \times 144$ pixels (16:9 minimum standard).
   - Validate thumbnail specifications: resolution $\ge 60 \times 30\text{ px}$, valid format (JPG, PNG, WebP), accessible without authentication or blocked by robots.txt.
   - Host platform identification: automatically recognize YouTube, Vimeo, Wistia, TikTok, or Self-Hosted media (MP4, HLS/M3U8, DASH/MPD).
   - Transcription & accessibility audit: verify presence of `<track kind="captions">`, VTT transcripts, or on-page text transcript for spoken keyword discovery.
   - Compute `readiness_score` (0-100) with risk band assignment (`OPTIMAL`, `ACCEPTABLE`, `DEGRADED`, `CRITICAL`) and prioritized remediations.

3. **Schema.org VideoObject Structured Data Generator**:
   - Required Google Rich Result properties: `@context`, `@type: "VideoObject"`, `name`, `description`, `thumbnailUrl`, `uploadDate` (ISO 8601 with timezone).
   - Video file / player: `contentUrl` (direct media file) and/or `embedUrl` (player iframe URL).
   - Duration: ISO 8601 formatted `duration`.
   - **Key Moments (Google Search Feature)**:
     - `Clip` specification: Array of `hasPart` objects with `@type: "Clip"`, `name`, `startOffset`, `endOffset`, and anchor URL (`...#t=120`).
     - `SeekToAction` specification: `potentialAction` with `@type: "SeekToAction"`, `target` URL template containing `{seek_to_second_number}`, and `startOffset-input`.
   - Transcript indexing: include `transcript` text property for deep semantic relevance.
   - Rich Result validation: confirm whether all mandatory Google search criteria are satisfied.

4. **Authoritative Video SEO Standards Catalog**:
   - Provide comprehensive guidelines on Google Video Search features (Key Moments, Live badge, Video carousels, Google Discover video feeds, and Video sitemaps).

5. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `VideoPlatform(str, Enum)`
   - `VideoKeyMomentType(str, Enum)`
   - `VideoClipItem`, `VideoSeekToAction`
   - `VideoAuditRequest`, `VideoAuditResponse`
   - `VideoSchemaRequest`, `VideoSchemaResponse`
   - `VideoDurationParseRequest`, `VideoDurationParseResponse`
   - `VideoStandardsResponse`

6. **FastAPI Endpoints (`src/api/routes/video_seo.py`)**:
   - `POST /api/v1/video-seo/audit`
   - `POST /api/v1/video-seo/generate-schema`
   - `POST /api/v1/video-seo/parse-duration`
   - `GET /api/v1/video-seo/standards`

7. **Verification Gates**:
   - $\ge 60\%$ statement coverage on new/changed code (target $>95\%$).
   - Negative, edge-case, and 400/422/500 error tests.
   - Multi-suite regression verification with 0 regressions.

---

## 2. Verification Evidence

### Coverage Report
```
Name                          Stmts   Miss  Cover   Missing
-----------------------------------------------------------
src\api\routes\video_seo.py      59      0   100%
src\api\video_seo_engine.py     219      0   100%
-----------------------------------------------------------
TOTAL                           278      0   100%
```
- **Tests**: 29/29 passed in 33.77s.
- **Statement Coverage**: **100%** (278/278 statements across engine and router).

### Multi-Suite Cross-Service Regression Results
- **Command**: `pytest tests/test_api_local_seo.py tests/test_api_image_optimizer.py tests/test_api_sitemap.py tests/test_api_inp_loaf.py tests/test_api_cwv.py tests/test_api_video_seo.py -q`
- **Result**: **171 passed in 17.80s, 0 failures, 0 regressions**.


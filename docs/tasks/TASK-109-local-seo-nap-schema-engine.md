# TASK-109: Local SEO, NAP Consistency, Multi-Location Schema & Geo-Targeting Landing Page Engine

**Status**: COMPLETED  
**Component**: `src/api/local_seo_engine.py`, `src/api/schemas.py`, `src/api/routes/local_seo.py`, `tests/test_api_local_seo.py`  
**Started**: 2026-09-07T09:44:00+01:00  
**Completed**: 2026-09-07T09:50:30+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `536f5806-f849-4c78-b152-068e15567aae/task-27`)  
**Related**: TASK-083 (Schema.org Validation Engine), TASK-086 (E-E-A-T & Brand Authority), TASK-090 (International SEO), TASK-105 (Knowledge Graph Entity Disambiguation), TASK-108 (Image Optimization & CLS Engine)

---

## 1. Goal & Architectural Requirements

1. **NAP (Name, Address, Phone) Normalization & Consistency Audit**:
   - Normalize telephone numbers into standard E.164 and clean domestic formats, stripping non-numeric noise.
   - Standardize address street types (Street $\to$ St, Avenue $\to$ Ave, Boulevard $\to$ Blvd, Road $\to$ Rd, Suite $\to$ Ste, etc.) and directional indicators (North $\to$ N, South $\to$ S, etc.).
   - Normalize business entities by stripping corporate suffixes (LLC, Inc, Ltd, Co) during fuzzy matching while preserving legal names.
   - Audit directory citations across platforms (Google Business Profile, Bing Places, Apple Maps, Yelp, Facebook, YellowPages) against canonical baseline NAP data.
   - Categorize discrepancies by severity (`critical`, `high`, `medium`, `low`) and calculate a 0-100 `consistency_score` with health status (`OPTIMAL`, `ACCEPTABLE`, `DEGRADED`, `CRITICAL`).

2. **Schema.org LocalBusiness & Subtypes Structured Data Generator**:
   - Support specialized subtypes: `LocalBusiness`, `Store`, `Restaurant`, `MedicalBusiness` (Physician, Dentist, Pharmacy), `LegalService` (Attorney, Notary), `FinancialService`, `AutomotiveBusiness`, `AutoRepair`, `LodgingBusiness`, `Hotel`, `HomeAndConstructionBusiness` (Plumber, Electrician, GeneralContractor), `ProfessionalService`.
   - Comprehensive property synthesis: `@id` URI, `name`, `legalName`, `alternateName`, `url`, `telephone`, `email`, `description`, `address` (`PostalAddress`), `geo` (`GeoCoordinates` with latitude [-90, 90] and longitude [-180, 180] boundary verification), `openingHoursSpecification` (day of week, opens, closes), `areaServed`, `hasMap`, `priceRange`, `currenciesAccepted`, `paymentAccepted`, `sameAs`, and `image`.
   - Validate Google Rich Results eligibility and produce clean JSON-LD script tags.

3. **Multi-Location Landing Page (State/City/Neighborhood) SEO & Cannibalization Diagnostics**:
   - Analyze city/state keyword presence in `<title>`, `<meta name="description">`, `<h1>`, and introductory content (first 100 words).
   - Verify on-page local trust signals: NAP in footer/body, Google Map embed iframe, LocalBusiness schema markup, localized driving directions, and regional landmarks.
   - Measure duplicate content & boilerplate cannibalization across multiple location pages (token Jaccard / n-gram similarity) to prevent Google doorway page penalties.
   - Calculate `local_readiness_score` (0-100) with risk band assignment and prioritized remediation recommendations.

4. **Authoritative Local SEO Standards Catalog**:
   - Return Google Local Pack ranking factors (relevance, distance, prominence), review thresholds, NAP citation weights, and Schema.org specifications.

5. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `LocalBusinessType(str, Enum)`
   - `DayOfWeek(str, Enum)`
   - `OpeningHoursItem`, `PostalAddressItem`, `GeoCoordinatesItem`
   - `NAPLocation`, `CitationSource`, `NAPDiscrepancy`
   - `NAPAuditRequest`, `NAPAuditResponse`
   - `LocalBusinessSchemaRequest`, `LocalBusinessSchemaResponse`
   - `LocalPageAuditRequest`, `LocalPageAuditResponse`
   - `LocalStandardsResponse`

6. **FastAPI Endpoints (`src/api/routes/local_seo.py`)**:
   - `POST /api/v1/local-seo/audit-nap`
   - `POST /api/v1/local-seo/generate-schema`
   - `POST /api/v1/local-seo/audit-page`
   - `GET /api/v1/local-seo/standards`

7. **Verification Gates**:
   - $\ge 60\%$ statement coverage on new/changed code (target $>90\%$).
   - Negative, edge-case, and 400/422/500 error tests.
   - Multi-suite regression verification with 0 regressions.

---

## 2. Verification Evidence

### Coverage Report
```
Name                          Stmts   Miss  Cover   Missing
-----------------------------------------------------------
src\api\local_seo_engine.py     283      1    99%   579
src\api\routes\local_seo.py      70      0   100%
-----------------------------------------------------------
TOTAL                           353      1    99%
```

- **Unit & Route Tests**: 34 passed in 32.14s (`tests/test_api_local_seo.py`)
- **Code Coverage**: 99% statement coverage (352/353 statements covered)
- **Multi-Suite Regression**: 179 passed in 9.82s (`test_api_server_timing.py`, `test_api_cwv.py`, `test_api_sitemap.py`, `test_api_inp_loaf.py`, `test_api_image_optimizer.py`, `test_api_local_seo.py`)
- **Regressions**: 0 failures, 0 regressions across all existing APIs.


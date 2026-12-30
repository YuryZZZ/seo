# TASK-133: Search Silo silo-map public-origin integrity — no fabricated example.com in JSON-LD or GEO audit

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T00:55:00Z
- **Skill**: orchestrator-loop

## Goal
Keep the Search Silo silo map (`search-silo/search_silo/silo_mapper.py`, used by `POST /silo/map`
and the persisted `site_silo_maps` rows served by `GET /silo/site/{own_domain}/content-pack`)
from emitting a fabricated `https://example.com` site origin when `own_domain` is missing, blank,
or an RFC 2606 placeholder host. This is the Search Silo counterpart of TASK-128's waterfall
public-origin integrity fix.

## Gap found (probe 2026-12-30T00:52Z)
- `silo_mapper._schema_jsonld_templates` sets `base_url = f"https://{domain}" if domain else
  "https://example.com"`. `POST /silo/map` accepts a blank/omitted `own_domain` (existing
  behavior, tests assert HTTP `200`), so the returned `jsonld_templates` contain
  `https://example.com` in Organization `@id`/`url`, Service `@id`/`url`/`provider`, offer
  item URLs, author `worksFor`, and Breadcrumb `item` values (13 placeholder occurrences in
  a one-service map).
- `build_silo_map` passes `own or "example.com"` into `geo_2027_brief`, so the stored
  `geo_2027_audit` reports `own_domain: "example.com"` and treats that placeholder host as
  the site being audited (14 placeholder occurrences with a store).
- The generated JSON-LD is consumed verbatim by `POST /silo/generate-page` (it becomes the
  saved page's JSON-LD), so publishing such a page would emit placeholder canonical/entity
  URLs.

## Steps
1. Add an origin helper in `silo_mapper.py` that returns the publishable host or `""` for a
   blank host or an RFC 2606 placeholder host (`example.com` / `example.org` / `example.net`
   and their subdomains).
2. `_schema_jsonld_templates`: emit absolute URL fields only when a publishable origin is
   available; otherwise omit `@id`/`url`, `provider`, offer item URLs, `worksFor`, and
   Breadcrumb `item` values instead of substituting `https://example.com`. Keep the existing
   output unchanged for real domains.
3. `build_silo_map`: build the JSON-LD templates and the `geo_2027_brief` own domain from the
   publishable origin; skip `geo_2027_audit` (keep `None`) when no publishable origin exists
   rather than auditing `example.com`. Add a top-level `warnings` list explaining the omission.
4. Add regression tests: blank own_domain (API and direct builder, with and without a store),
   explicit placeholder own_domain, and real-domain output that still carries absolute URLs.

## Non-goals
- No change to blank `own_domain` acceptance (existing tests require HTTP `200`).
- No prompt, contract, waterfall runtime, billing, deploy, or paid-probe changes.

## Verification
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_silo_mapper.py" -v`
- Full Search Silo suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Read-only billing / Cloud Run re-check (`gcloud`).

### Observed Results
- Targeted: `test_silo_mapper.py` **Ran 8 tests in 0.436s — OK** (`EXIT=0`).
- Full Search Silo suite: **Ran 702 tests in 78.771s — OK** (`EXIT_FULL=0`).
- Full waterfall gate: `python -m pytest waterfall-content-os/waterfall-content-os/tests -q` → **398 passed in 123.16s**.
- Contracts (from `waterfall-contracts`): `python -m unittest discover -s tests` → **191 tests OK (skipped=1)**; `validate_contracts.py` → **60 passed, 0 failed**.
- Spec validator: `scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json` → **27 passed, 0 failed**; `scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` → **0 pending / 0 errors** on all four production specs.
- Read-only billing / Cloud Run re-check (2026-12-30T00:59Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai` (`EXIT_BA=0`)
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue` (`EXIT_BP=0`)
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api\tsearch-silo-api-00049-zlg\tTrue\t` (`EXIT_SILO=0`)
  - `gcloud run services describe seo-waterfall-v2-runner --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.traffic[0].percent)" --quiet` → `seo-waterfall-v2-runner\tseo-waterfall-v2-runner-00024-2n2\t100` (`EXIT_WF=0`)
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, Cloud Build, deploy, or paid probe was run. Live revisions remain `search-silo-api-00049-zlg` and `seo-waterfall-v2-runner-00024-2n2`, which predate TASK-133.

## Done Criteria
- [x] No `example.com`/`example.org`/`example.net` origin is fabricated in silo-map JSON-LD or GEO audit output.
- [x] Real-domain silo maps keep absolute URLs and their GEO own-domain.
- [x] Targeted and full Search Silo tests pass.
- [x] Docs (`CURRENT_STATUS.md`, compliance matrix/review) updated with evidence and deployment blocker.
- [x] Live deployment / live revision verified or exact billing blocker recorded — **BLOCKED** by closed billing account `015094-392C87-F3FF6E` (`open=False`).

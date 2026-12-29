# TASK-128: Honest Public-Origin Integrity in Publish Manifests & Deliverables

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-29T23:28:00Z
- **Skill**: orchestrator-loop

## Goal
Stop the SEO Waterfall publication paths from fabricating the RFC 2606 placeholder origin
`https://example.com` when no valid public site origin is available. Deliverables and the
L6-502 publish manifest must omit origin-dependent URLs and warn instead of emitting a wrong
canonical, continuing the origin-integrity rule already enforced for the release-bundle and
site-cluster endpoints (TASK-126).

## Gap found (concrete, reproduced on the current tree)
Verified by a dry-run pipeline probe on the current tree (`dry_run=True`,
`main_service_page`, `industrial heat pumps`):

1. `assemble_masterpiece_deliverable._build_document` sets
   `base = "https://example.com"` when `site_base_url` / `L1-007` / `SITE_BASE_URL` is missing
   or not an absolute http(s) URL. The compiled deliverable then contains
   `<link rel="canonical" href="https://example.com/...">`, an `og:url` with that origin,
   `canonical_url: "https://example.com/..."` in the Markdown frontmatter, and a summary
   `canonical_url` with the placeholder.
2. `compile_multi_cms_import_pack` builds its JSON-LD fallback with
   `canonical or f"https://example.com/{slug}"`, so CMS payloads can carry the placeholder
   even when the assembled summary has no canonical.
3. `run_enterprise_waterfall_7stage.py` L6-502 (unified publish manifest) derives
   `base_url` as `L1-007 or "https://example.com"` and emits the placeholder in
   `canonical_url`, `open_graph.og_url` and the summary.
4. L6-902 and L6-903 deterministic summary strings insert
   `fields.get("L1-007") or "https://example.com"`.
5. A valid but placeholder host supplied by the caller (`https://example.com`,
   `https://www.example.com`, `example.org`, `example.net`) is currently accepted as an
   origin; the same placeholder guard used by TASK-126 must apply here.

In a dry run, `L1-007` itself is scaffolded as `https://example.com` because its contract
requires a non-empty URI (`VAL_NON_EMPTY`, format `uri`). The downstream publication paths
must not treat that scaffold value as a real public origin.

## Steps
1. In `assemble_masterpiece_deliverable.py`:
   - Add a placeholder-origin-aware validator for `site_base_url` (absolute `http`/`https`
     with a host; reject credentials, query, fragment, whitespace and
     `example.com`/`example.org`/`example.net` and subdomains).
   - Add a canonical-URL validator for a caller-supplied `canonical_url`.
   - In `_build_document`, derive the canonical only from a valid origin (or a valid supplied
     canonical); omit `canonical`/`og:url` and append an explicit warning when unavailable.
   - Make the `build_json_ld` fallback omit `@id`/`url` when the canonical is empty instead of
     emitting `#webpage`/`""`.
   - Remove the `compile_multi_cms_import_pack` `https://example.com/{slug}` fallback.
   - Extract `L1-007` contract-object values (`{status, missing, value}`) cleanly.
2. In `run_enterprise_waterfall_7stage.py`:
   - Add a shared small origin validator and use it in L6-502, L6-902 and L6-903.
   - L6-502 emits empty `canonical_url` / `og_url` and an explicit summary note when no valid
     origin exists; do not change `publish_status` semantics (the pre-publish gate already
     blocks HTML without a canonical).
   - Keep L1-007's deterministic scaffold value unchanged (its schema requires a URI); only the
     publication artifacts stop treating placeholders as real origins.
3. Add `tests/test_public_origin_integrity.py` covering:
   - missing origin: no canonical tag/og:url/Markdown placeholder, explicit warning;
   - placeholder and malformed origins: same omission, covering subdomains and credentials;
   - valid origin: canonical tag, Markdown frontmatter, JSON-LD and summary carry the real URL;
   - L6-502 missing/placeholder origin emits empty canonical and no `example.com`;
   - L6-502 valid origin still emits the expected canonical;
   - L6-902/L6-903 summaries do not insert the placeholder origin.
4. Run targeted tests, the full waterfall pytest suite, contract suite when contracts change,
   and the spec validators.

## Non-goals
- No change to endpoint URLs, the 60-column contract spec, production prompt layers, the
  hybrid contract-reading policy, or the advisory five-agent prompt approval.
- No billing relink, live deployment, paid provider probe, or fabricated external inputs.
- Not changing the L1-007 dry-run scaffold, Excel template defaults, or historical generator
  samples; those are inputs/templates, not publication output.

## Verification
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_public_origin_integrity.py -q`
- `python -m pytest waterfall-content-os/waterfall-content-os/tests -q`
- `python -m unittest discover -s tests` (from `waterfall-contracts`; only if contracts change)
- `python scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json`
- `python scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` (as applicable)
- Read-only billing / deployment re-check.

### Observed Results
- **Deliverable origin:** `_build_document` validates the origin and omits canonical/`og:url` with an explicit warning for missing, malformed or placeholder origins; a valid origin still produces `<link rel="canonical">`, OG URL, JSON-LD `@id`/`url` and the summary canonical. A contract-shaped `L1-007` `{status, missing, value}` is resolved correctly.
- **CMS / JSON-LD:** the `https://example.com/{slug}` fallback is removed; `build_json_ld` omits `@id`/`url` when canonical is empty.
- **Gate audit:** `audit_rendered_html_seo` returns `canonical_url_problem` and fails `passed` for placeholder/malformed canonicals; gate-approval fixtures that previously used a placeholder canonical were updated to compile with valid `proof.*.example` origins.
- **Publish manifest / summaries:** L6-502 emits empty `canonical_url`/`og:url` and an explanatory summary; L6-902/L6-903 say `site origin unavailable`; no `example.com` is inserted. Publish-status semantics and contract/spec files are unchanged.
- **Tests (observed):** `tests/test_public_origin_integrity.py` **10 passed** in 1.37s; full `python -m pytest waterfall-content-os/waterfall-content-os/tests -q` **398 passed** in 125.01s; `waterfall-contracts` `python -m unittest discover -s tests` **Ran 191 tests — OK (skipped=1)**; contract validator **60 passed, 0 failed**; spec validator **27 passed, 0 failed**; `patch_and_validate_waterfall_v4_8_17_spec.py --input full_enterprise_waterfall_v4_8_audit_clean.json --check-only` **pending_changes=0 | errors=0**.
- **Deployment / blocker (read-only re-check 23:30 UTC):** project `billingEnabled=True` with billing account `billingAccounts/015094-392C87-F3FF6E`, but that account reports `open=False`; live `seo-waterfall-v2-runner` remains `seo-waterfall-v2-runner-00024-2n2` at 100% traffic and `search-silo-api` remains `search-silo-api-00049-zlg`. No Cloud Build, billing relink, or paid probe was run.
- **Concurrent cycle note:** another autonomous loop did not honor this cycle's fresh `docs/.seo_autoloop.lock` (23:20:12Z) and committed Search Silo TASK-127 (`ce92653`) and TASK-129 (`8b34cb8`) while this waterfall task was in progress; no Search Silo files were modified by this cycle.

## Done Criteria
- [x] No publication artifact or L6-502 manifest emits a fabricated `https://example.com`
  origin for a missing/invalid/placeholder site origin.
- [x] Valid real origins still produce the same canonical/OG/JSON-LD output.
- [x] New regression tests and the full waterfall test suite pass.
- [ ] Live deployment & revision verification — **BLOCKED** while the linked GCP billing
  account remains closed.

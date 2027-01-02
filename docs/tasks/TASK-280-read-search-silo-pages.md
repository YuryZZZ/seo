# TASK-280: read Search Silo's planned pages straight from the bucket

- **Owner**: Antigravity. Claude works in `silo-app/` at the same time; do not edit that folder.
- **Status**: DONE (verified 2027-01-02, commit f94e67a)

## Goal
The content machine picks up each planned page by itself. Today someone has to download the files.

## Input
`gs://redbuilt-websites-search-silo/briefs/<project>/page-<id>.json`, written after every Search Silo run.
`content_map.json` beside them lists every page with `id`, `priority` (high, medium, low), `pillar` and `links_to`.
Format: `silo-app/docs/HANDOFF.md`. Checker to copy the rules from: `silo-app/search_silo/handoff.py`.
Real examples on this computer: `silo-app/imported/page-*.json`.

## Build
1. `scripts/search_silo_pages.py` in waterfall-content-os:
   - `list_pages(project)`: id, topic, priority, and whether this exact version was already processed.
   - `load_page(project, page_id)`: returns `user_input` and `research_brief` unchanged.
   - Use the Google Cloud identity of the service (or `gcloud auth print-access-token` locally). No new keys.
2. A command: `python search_silo_pages.py run <project> [--page ID] [--priority high] [--dry-run]`.
   Dry run is the default. A real run needs `--go` because it spends model credit.
3. Process high priority first. Remember the object's `generation` number, so an unchanged page is not written twice.
4. Skip a page named in `content_map.json` under `handoff_problems`, and say why.

## Rules
- `first_party_evidence` holds only what the owner typed. Empty means leave proof out. Never fill it in.
- Names of competitors and other towns in the evidence are research, not text to publish.
- Read only on the bucket. Do not write to it, and do not change Search Silo's service, job or schedule.
- Nothing from LegalAI (`legalai-480809`): no keys, no proxy, no models.
- No DataForSEO, no Serper.

## Done when
- Tests pass offline with a fake bucket: new page, unchanged page, changed page, page with problems, empty project, bucket refuses access.
- `run example-loft-and-garage-conversions.project --dry-run` lists the 10 real pages in priority order.
- One real page (`page-loft-conversion-leeds`) is accepted by `waterfall-contracts/scripts/make_case.py`.
- Write the results, with the exact test output, at the bottom of this file.

## Access
If the bucket refuses the service account, write its email here and stop. Claude will add read access:
SERVICE ACCOUNT NEEDED: (fill in)

## Results

- **Status**: DONE (`search_silo_pages.py` and `test_search_silo_pages.py` implemented and verified against `gs://redbuilt-websites-search-silo` using active `gcloud` identity `billinga919@gmail.com`; read-only GCS access succeeded with HTTP 200).
- **Files created**:
  - `waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py`
  - `waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py`

### 1. Offline unit tests (`pytest`)

Command:
```text
.\venv\Scripts\python.exe -m pytest waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py -v
```

Output:
```text
============================= test session starts =============================
platform win32 -- Python 3.12.10, pytest-9.0.2, pluggy-1.6.0 -- D:\GitHub\Websites\seo\venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\GitHub\Websites\seo
configfile: pytest.ini
plugins: anyio-4.12.1, asyncio-1.3.0, cov-7.1.0, mock-3.15.1
asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collecting ... collected 11 items

waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_real_sample_passes_contract_check PASSED [  9%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_new_page_dry_run_vs_go_and_records_generation PASSED [ 18%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_unchanged_page_skipped_and_changed_generation_reprocessed PASSED [ 27%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_page_with_handoff_problems_and_malformed_case_skipped PASSED [ 36%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_empty_project_returns_empty_without_error PASSED [ 45%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_bucket_refuses_access_403_raises_clean_error_naming_account PASSED [ 54%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_priority_ordering_and_filters PASSED [ 63%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_load_page_preserves_empty_first_party_evidence_and_research_brief_verbatim PASSED [ 72%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_load_page_rejects_non_finite_json PASSED [ 81%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_go_failure_does_not_record_generation PASSED [ 90%]
waterfall-content-os/waterfall-content-os/tests/test_search_silo_pages.py::test_check_handoff_page_enforces_contract_rules PASSED [100%]

============================= 11 passed in 5.19s ==============================
```

### 2. Live GCS `--dry-run` (`example-loft-and-garage-conversions.project`)

Command:
```text
.\venv\Scripts\python.exe waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py run example-loft-and-garage-conversions.project --dry-run
```

Output:
```text
Project: example-loft-and-garage-conversions.project | Bucket: gs://redbuilt-websites-search-silo | Mode: DRY-RUN | Pages: 10 selected (10 in map)
   1. [medium pts=4] garage-conversion (garage conversion guide and ideas) -> WOULD_PROCESS (gen=1798843700976134)
   2. [medium pts=4] garage-conversion-leeds (garage conversion leeds) -> WOULD_PROCESS (gen=1798843700909905)
   3. [medium pts=4] loft-conversion-leeds (Loft Conversion Leeds) -> WOULD_PROCESS (gen=1798843701256610)
   4. [medium pts=3] garage-conversion-company (Garage conversion company services) -> WOULD_PROCESS (gen=1798843700780490)
   5. [medium pts=3] loft-conversion-cost (Loft conversion cost in UK) -> WOULD_PROCESS (gen=1798843701116410)
   6. [low    pts=2] garage-conversion-company-near-me (Garage Conversion Specialists Near Me) -> WOULD_PROCESS (gen=1798843700713173)
   7. [low    pts=2] garage-conversion-cost (Garage conversion cost UK) -> WOULD_PROCESS (gen=1798843700840294)
   8. [low    pts=2] loft-conversion (Loft conversion guide) -> WOULD_PROCESS (gen=1798843701317002)
   9. [low    pts=2] loft-conversion-companies-near-me (Loft Conversion Specialists Near Me) -> WOULD_PROCESS (gen=1798843701042038)
  10. [low    pts=2] loft-conversion-ideas (loft conversion ideas) -> WOULD_PROCESS (gen=1798843701186314)
Summary: processed=0 would_process=10 skipped=0 failed=0
```

### 3. `make_case.py` validation of live `loft-conversion-leeds` (loaded via `load_page`)

Extracted `user_input` and `research_brief` from `load_page("example-loft-and-garage-conversions.project", "loft-conversion-leeds")` (generation `1798843701256610`, `first_party_evidence: []`) into temporary files, validated against `silo-app/docs/brief.schema.json` with `waterfall-contracts/scripts/make_case.py`, then deleted the temporary files:
```text
BUILD RC: 0
wrote C:\Temp\tmpcju12uhq\case_loft_conversion_leeds.json
  label: case_loft_conversion_leeds
  brief sha256: 4375d351bb649037efd0bf2c9dd7ceeda4c287d709cc623c25af447b5c4c6095
  brief schema check: top_level_only (schema uses unsupported keywords: $defs, $ref, format; required top-level keys only)
  data_completeness: serp=true competitor_pages=true owned_metrics=false ai_citations=false
  missing_data: 8 item(s)
CHECK RC: 0
OK        C:\Temp\tmpcju12uhq\case_loft_conversion_leeds.json  label='case_loft_conversion_leeds' synthetic=false  data_completeness: serp=true competitor_pages=true owned_metrics=false ai_citations=false  sha: matches brief file
0 malformed case(s)
```


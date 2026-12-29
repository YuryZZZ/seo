# Test cases

A case is one JSON file holding a user's intake (`user_input`) and the research
brief built from real search data (`research_brief`), plus a `_meta` block that
records the brief's SHA-256, its label and how completely it was measured.
The pipeline runs each case end to end; the case is the test input.

## Make a case from a real brief

1. Copy `user_input.template.json` to a working file and fill in every
   `<...>` placeholder with the owner's own words. Use `[]` for
   `first_party_evidence` when there is none. Never invent facts.
2. Build the case:

       python scripts/make_case.py --user-input my_input.json \
           --brief path/to/brief.json \
           --brief-schema path/to/brief.schema.json \
           --out cases/<name>.json [--label TEXT]

   The tool refuses an empty keyword, a brief without SERP data (unless
   `--allow-incomplete`), an existing `--out` file (unless `--force`), and an
   unfilled template placeholder.
3. Check every case in the folder:

       python scripts/make_case.py --check cases/

## Coverage

We need at least 12 real cases across the four page types
(`landing_page_sales`, `main_service_page`, `informational_blog`,
`technical_deep_dive`) and several kinds of site. Hold a few back and never use
them for tuning, so they stay an honest check.

## Synthetic files

A file marked `"synthetic": true`, or the legacy `sample_synthetic_case.json`
(which has a `_note` and no `_meta`), holds invented values. Use it for
plumbing tests only. Never use a synthetic file to judge quality.

# Spec changes the contracts need (for Yury's decision)

The contracts follow the spec's `depends_on` lists exactly. Where a column is asked to
use data from a column it does not depend on, the contract cannot read it and the
output stays empty. Each row below is a proposed change to the spec, not yet applied.

## A. Dependency additions

| Column | Add dependency | Why | Effect today without it |
|---|---|---|---|
| L6-502 publish manifest | L1-901, L1-007 | page type and site URL for `content_type` and `canonical_url` | manifest is always BLOCKED |
| L4-910 schema graph | L1-000, L1-007 | author node from first-party evidence; absolute URLs | author node empty; no organisation URL |
| L3-905 offer stack | L1-000 | pricing, guarantee and timeline terms must come from the user | offer lines have no source |
| L5-907 video brief | L1-007 | call-to-action destination | destination empty |
| L5-913 captions | L5-908 | caption start and end times come from the storyboard | timings null |
| L2-902 query fan-out | L1-904 | measure coverage against the page's own topics | coverage measure is weak |
| L6-515 asset queue | (already has L5-905) read gallery prompts | gallery assets are not queued | gallery assets missing from queue |

## B. New intake fields (L1-000, supplied by the user)

| Field | Used by | Why |
|---|---|---|
| `site_url` | L1-007 | added in the contracts already |
| `offer_terms` {pricing, guarantee, timeline} | L3-905, L4-908, L4-911 | these are business facts; a model must never invent them |
| `site_pages` (list of existing page URLs and titles) | L3-903 | internal links to real pages; today only in-page anchors are possible |
| `author` {name, role, credentials, profile_url} | L4-910 | author markup needs a real person |

## C. Data sources that do not exist yet

| Column | Needs | Possible source |
|---|---|---|
| L1-902 update window | a dated list of search ranking updates | a maintained catalogue file read as an input |
| L2-904 device conversion baseline | conversion rate by device | the site's analytics export |
| L6-902 field performance | real-user speed metrics | search-silo already collects page speed and field data; add them to the research brief |
| L6-901 raw HTML parity | the rendered page HTML | a fetch of the staged page after build |
| L6-501 factual grounding | sources for each claim | human review; the column lists every claim for a person to verify |
| L7-604 cluster plan | volume and ranking for proposed pages | run search-silo on each proposed keyword |

## D. Columns that should move or change kind

| Column | Change | Why |
|---|---|---|
| L2-903 clickbait check | move after the draft (L4) | it cannot judge text that does not exist yet |
| L4-909 rhythm score | run as code (`harness/rhythm.py`), not a model | it is a count, and the spec already marks it as a tool |
| L6-502 `publish_status` | a person records approval in `human_review`; the pipeline never sets a ready status | enforces the human review gate |

## E. Further items raised by the review fixes

Full lists: `docs/FIXES_L5.md` and `docs/FIXES_L1_L2.md` ("Needs a spec change").

| Item | Change | Why |
|---|---|---|
| Video timing | a user-supplied target runtime reaching L5-907 | no column may invent a duration; today every runtime and scene length is null |
| L5-913 captions | add dependency L5-908 | caption timings come from the storyboard |
| L5-914 cutdowns | add dependency L5-913 | cutdowns need the captions |
| L5-908 storyboard | add dependency L5-901 | scenes should follow the art direction |
| L5-905 gallery | add dependency L1-901 | only applies to some page types |
| L2-102 gap map | add dependency L1-000 | proof opportunities need first-party evidence; today always empty |
| L1-000 pass-through fields | copy `first_party_evidence`, brief path, checksum and `site_url` in code, not by a model | a model must not be trusted to copy evidence unchanged |
| L2-904 conversion baseline | skip outside landing and service page types | not meaningful elsewhere |
| Update catalogue | add `research_brief.update_catalog` to the brief and its exporter | L1-902 has no data until then |
| Fan-out threshold | choose one value (the spec says 85%, the old validator 0.80) | two numbers disagree |
| Validator | support conditional rules ("status OK requires non-empty fields") | today that is a written rule only |

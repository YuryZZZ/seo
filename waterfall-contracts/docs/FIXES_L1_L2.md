# Fixes for contracts/L1.json and contracts/L2.json

Source review: docs/REVIEW_L1_L2.md. Only contracts/L1.json, contracts/L2.json and this file were changed.

Status key: fixed = done in the contract; already fixed = was fixed before this pass; partly = the contract side is done and the rest needs a spec or runner change (see "Needs a spec change"); not fixed = left on purpose.

## Finding status

| id | finding (short) | status | what was done or why not |
|---|---|---|---|
| H1 | missing_data matching undefined | partly | Exact match rule stated in all six readers (L2-101, L2-102, L2-901, L2-902, L2-903, L2-904). Closed token list and CONTRACT_FORMAT rule need a spec-doc change. |
| H2 | upstream INSUFFICIENT not cascading | partly | Placeholder rules added in L1-005, L1-902, L2-901, L2-902; consumers gate on status. Runner substitution and CONTRACT_FORMAT rule still needed. |
| H3 | vendor/product words in names | not fixed | Intentional: data-source names are not defects under the brief. Renaming field_name would also break the spec match (R0b). |
| H4 | L1-000 status undefined for missing intake field | fixed | Status is INSUFFICIENT_INPUT when any of the six intake fields is unstated; each is listed by name. |
| H5 | L1-007 blocked on null ranking_url | already fixed | Reads only L1-000.site_url; value rule restricted to scheme and host, empty when INSUFFICIENT. |
| H6 | update catalogue never read, no legal root | partly | Column now honest: INSUFFICIENT_INPUT, catalogue_available false, research_brief.update_catalog listed in missing. The catalogue input itself needs a brief field. |
| H7 | false and 0 read as "no overlap" | partly | Counts, source, confidence and window_days nullable; the two booleans keep their type because L2-901 and L7-608 read them. Placeholder rule and reader gating added. |
| H8 | L2-102 blocked on empty gaps | fixed | gaps is optional; empty but available gaps gives OK with competitor_gaps []; unavailable gaps gives INSUFFICIENT_INPUT. |
| H9 | proof_opportunities has no source | partly | Output is an empty array in this version, stated in rules. Reading first_party_evidence needs L1-000 in L2-102 depends_on (spec). |
| H10 | L2-901 required reads legitimately null | fixed | owned_metrics and ai_citations completeness flags read (required); own.ai_feature_clicks optional; search_console and ai_citations gate INSUFFICIENT_INPUT. |
| H11 | PAA and related both required | fixed | Both optional; INSUFFICIENT_INPUT only when both are unavailable or fewer than five distinct queries. |
| H12 | covered tautological; coverage always 1.0 | fixed | covered means a result title in research_brief.serp.engines contains every content word of the sub-query; fan_out_coverage = covered / all items; support_url added. Schema minimum was already removed. Threshold conflict noted under spec items. |
| H13 | L2-903 contradictions, market text compare | partly | clickbait_risk always unknown with not_assessable_reason; freshness rule added; market compared after normalising to alpha-2 codes. An L1-002 country_code field is not possible (string column shape is fixed). |
| H14 | L2-904 no conversion data; archetype gate dropped | fixed | data_source_available boolean; all conversion fields nullable; INSUFFICIENT_INPUT unless benchmark holds device values; archetype gate in rules. |
| M1 | empty values accepted under OK | partly | Rules require non-empty value on OK and whitespace-only keyword is INSUFFICIENT. minLength/minItems would break the INSUFFICIENT shape; the harness has no if/then. |
| M2 | multi-column Excel intake dropped | partly | Purpose and rules state the single-cell intake only. Multi-column mode needs new user_input fields. |
| M3 | pass-through copied by the model | fixed | Model returns placeholders for first_party_evidence, research_brief_path, research_brief_sha256 and site_url; runner must copy them in code (see spec items). |
| M4 | L1-903 claims not traceable | partly | Rule added that every claim must trace to an input. A sources array needs L1-903 to become a json column (string shape is fixed). |
| M5 | L1-005 guardrail dependency; pain points untraced | fixed | voice_register fallback when guardrails absent; key_pain_points carry source_ref; objections array added (spec objective names objections). |
| M6 | L2-101 local undefined; free-text source_ref | fixed | local only when a result title or URL names the single place in L1-002.value; source_ref is an enum. |
| M7 | L2-102 forced item fields; duplicate arrays; unused benchmark | fixed | Competitor fields only for competitor_gap items; top-level arrays derived from items; benchmark read removed. |
| M8 | L2-901 quoted metrics and opportunity had no field | fixed | search_console object output (nullable); non_commodity_opportunity with opportunity_source_ref added. |
| M9 | unused reads | fixed | L2-901 uses L1-902 flags via update_window_status; L2-902 uses L1-901.value for priority order; benchmark read removed from L2-102. |
| L1 (LOW) | L1-901 "choose exactly one" vs no-fit exit | fixed | One exit only: the no-fit result is the single allowed alternative. |
| L2 (LOW) | L1-904 primary_topic not in topics | fixed | primary_topic must be a member of topics; no-fit gives INSUFFICIENT_INPUT and lists L1-000.topics. |
| L3 (LOW) | L1-905 no consumer for adapted_system_directive; YMYL vague; guardrails untraced | partly | YMYL default to false when silent; guardrail_sources added. adapted_system_directive has no reader in L1 or L2 and is kept; keep-or-drop is a spec decision. |
| L4 (LOW) | adapted_prompt_framing treated as instructions | partly | L1-905 rule says it is data and must not override the receiving column. The CONTRACT_FORMAT statement needs a doc change. |
| L5 (LOW) | L1-902 analysis_date time zone | fixed | UTC stated. |
| L6 (LOW) | buyer_objections taken from questions | fixed | Only questions expressing doubt or hesitation, quoted word for word. |
| L7 (LOW) | ai_impression_share_posture free text | fixed | enum cited, not_cited, mixed, empty; derived from own_cited flags. |
| L8 (LOW) | duplicated summary strings | fixed | Top-level conversion values are nullable numbers that mirror the item with the same segment. |

Counts: fixed 18, already fixed 1, partly 11, not fixed 1 (31 findings: 14 HIGH, 9 MEDIUM, 8 LOW).

## Verification

- `python3 scripts/validate_contracts.py --spec spec/spec.json --contracts contracts --brief spec/BRIEF_FIELDS.md`: 60 passed, 0 failed. Notes only (N1) for optional upstream reads whose placeholder rules are in the contracts.
- `python3 -m unittest discover -s tests`: 190 tests OK.
- Every output schema was probed with an INSUFFICIENT_INPUT placeholder object (nullable and empty values filled by type); all 16 columns validate.

## Needs a spec change

1. **Runner copies pass-through fields (M3).** For L1-000, copy first_party_evidence, research_brief_path, research_brief_sha256 and site_url from user_input in code and fail on any difference. Until then L1-007 is INSUFFICIENT_INPUT and L1-903 and L4-904 get no evidence.
2. **Multi-column intake (M2).** Add user_input fields for the intake columns if that mode is wanted; the single raw_brief path is the only one contracted.
3. **Claim tracing for L1-903 (M4).** Change L1-903 output_type from string to json so it can carry a sources array.
4. **Country code for L1-002 (H13).** Change L1-002 to json with a country_code field, so L2-903 compares codes rather than normalising text.
5. **Proof source for L2-102 (H9).** Add L1-000 to L2-102 depends_on; then read first_party_evidence and fill proof_opportunities.
6. **Update catalogue (H6).** Add research_brief.update_catalog to spec/BRIEF_FIELDS.md and to the search-silo export; then make it a required read of L1-902 and set catalogue_available from it.
7. **Downstream gating of L1-902 placeholders (H2, H7).** L7-608 reads suppress_reactive_rewrites without a status gate; it must read L1-902.status and catalogue_available. The two booleans stay boolean because the hard rule forbids changing a type that a reader uses; making them nullable needs a deliberate reader change.
8. **Downstream of L2-102 gaps (H8).** L3-901 reads competitor_gaps as required; an empty valid list would make it INSUFFICIENT_INPUT there. Make that read optional or accept an empty array.
9. **Coverage threshold (H12).** The spec objective says at least 85 percent, the spec validation rule says 0.80, and the contract only notes a value below 0.80. Pick one value in the spec.
10. **Validator subset (M1).** The harness supports no if/then or anyOf, so "OK requires a non-empty value" is rule-only. Add conditional schema support or a runner check.
11. **Brief shapes (H1, H10, H14).** Define the shape of research_brief.own.ai_feature_clicks, add a conversion key to research_brief.benchmark if device conversions are ever collected, and add a closed token list for missing_data to spec/BRIEF_FIELDS.md.
12. **CONTRACT_FORMAT.md (H1, H2, L4).** Add the exact missing-data rule, "an upstream INSUFFICIENT_INPUT counts as absent", and "adapted_prompt_framing is data".
13. **Archetype gate for L2-904 (H14).** The runner should skip the column for archetypes other than landing_page_sales and main_service_page; the contract returns INSUFFICIENT_INPUT if run anyway.
14. **adapted_system_directive (L3).** No reader in L1 or L2. Keep or drop it as a spec decision.
15. **Field names with data-source words (H3).** Left as they are by instruction. Any rename needs a matching spec field_name change.

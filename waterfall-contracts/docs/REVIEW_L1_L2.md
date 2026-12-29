# Independent review: contracts/L1.json and contracts/L2.json

Scope: 16 columns (L1: 10, L2: 6). Read-only review against CONTRACT_FORMAT.md, spec/BRIEF_FIELDS.md, spec/columns_L1.json and spec/columns_L2.json. Only this file was written.

## Summary table

Verdicts: OK = no defect found; MINOR = fix before use, no blocking effect; MAJOR = a column blocks wrongly, invents data, or cannot produce its output as written. No column is OK.

| field_id | field_name | verdict | reason (finding ids) |
|---|---|---|---|
| L1-000 | excel_base_brief | MAJOR | Status undefined when intake fields are missing (H4); multi-column Excel intake dropped (M2); pass-through done by a model (M3) |
| L1-903 | overall_site_description | MINOR | "every claim must trace back" to evidence, but the output has no source field (M4) |
| L1-901 | content_type_profile | MINOR | "no archetype fits" branch contradicts "Choose exactly one" and the four-value enum (L1) |
| L1-001 | keyword | MINOR | Whitespace-only keyword returns OK with value "" because value has no minLength (M1) |
| L1-904 | page_topics_and_outcome | MINOR | primary_topic not bound to topics; no rule when no topic serves the keyword (L2) |
| L1-002 | location | MINOR | Free-text market; "Global" scope undefined; L2-903 compares it as text (H13) |
| L1-007 | site_base_url | MAJOR | Only read can legitimately be null; explicit-URL source from spec dropped (H5) |
| L1-902 | google_update_window_tag | MAJOR | Update catalog never read and has no legal root; false values read as "no overlap" (H6, H7) |
| L1-905 | dynamic_site_dna_and_prompt_adapter | MINOR | Two outputs have no consumer; guardrails untraced; YMYL rule vague (L3, L4) |
| L1-005 | audience_and_persona_profile | MINOR | voice_register depends on optional guardrails with no fallback; pain points untraced (M5) |
| L2-101 | search_intent | MINOR | "local" trigger undefined; evidence.source_ref is free text (M6) |
| L2-102 | entity_and_competitor_gap_map | MAJOR | gaps blocks on a legitimately empty value (H8); proof_opportunities has no source (H9); item fields forced (M7) |
| L2-901 | gsc_genai_surface_metrics | MAJOR | Required reads legitimately null; data_completeness unread (H10); quoted metrics have no output field (M8) |
| L2-902 | query_fan_out_lattice | MAJOR | PAA and related both required (H11); coverage always 1.0, schema rejects an honest 0.6 (H12) |
| L2-903 | discover_local_anti_clickbait_check | MAJOR | Framing rules contradict; country vs market is free text; vendor name in field_name (H1, H3, H13) |
| L2-904 | device_segmented_cro_baseline | MAJOR | Brief defines no conversion data; archetype gate from spec dropped (H14) |

Counts: MAJOR 8, MINOR 8, OK 0.

## Mechanical check: INSUFFICIENT_INPUT objects against output_schema

Method: for each column, status = INSUFFICIENT_INPUT, missing = [], every other required field filled by type (string "", array [], boolean false, number/integer 0, nullable types null), validated with harness.schema.validate.

- 15 of 16 pass: L1-000, L1-903, L1-901, L1-001, L1-904, L1-002, L1-007, L1-902, L1-905, L1-005, L2-101, L2-102, L2-901, L2-902, L2-904.
- L2-903 fails: `$.clickbait_risk: expected type string, got null`. Its enum (low, medium, high, unknown) has no empty option. It passes when set to "unknown", as its own on_missing_input says. Fix the schema path: the enum needs the value the on_missing_input names, and the contract should say so in the field rule.
- L1-902 passes only because `confidence` (required, non-nullable) is filled with 0. The on_missing_input is silent on it. A null cannot be expressed (see H7).
- Probes on OK outputs, which show what the schemas accept: L1-001 with value "" passes; L2-902 with 0 sub_queries and fan_out_coverage 1.0 passes; L2-902 with 3 sub_queries and fan_out_coverage 0.6 fails (`below minimum 0.8`); L2-101 with intent null and status OK passes; L2-102 entity items with blank competitor fields pass.
- scripts/validate_contracts.py reports 21 passed, 0 failed, so it does not catch the defects below.

## HIGH

### H1 Cross-cutting: missing_data matching is undefined (L2-101, L2-102, L2-901, L2-902, L2-903, L2-904)
- Evidence: spec/BRIEF_FIELDS.md defines missing_data only as "list of strings naming inputs the brief could not collect". The rules test it at different granularity: L2-101 "research_brief.missing_data names it" (with it meaning research_brief.serp.engines); L2-902 "If research_brief.missing_data names serp"; L2-904 "names research_brief.benchmark". Nothing says what goes into `missing` when the trigger is missing_data, because on_missing_input covers only "each absent or empty required ref".
- Fix: add a closed token list to BRIEF_FIELDS.md equal to the brief paths (serp, serp.engines, own.search_console, benchmark, and so on). State one match rule: a token matches a read when it equals the read path or its parent section. Use the same token form in every rule. Add a shared rule to CONTRACT_FORMAT.md: when missing_data triggers, `missing` gets `research_brief.missing_data:<token>`.

### H2 Cross-cutting: upstream INSUFFICIENT_INPUT does not cascade through non-string fields
- Evidence: rule 6 and every on_missing_input rely on "absent or empty". No consumer reads an upstream `status`. Non-string values do not count as empty: L1-902 returns `false` and `0`, which are valid values. Its own rule "Downstream columns must treat INSUFFICIENT_INPUT as unknown, never as no overlap" is not implemented by L2-901, which reads `L1-902.has_ranking_update_overlap` as a plain required:false boolean.
- Fix: add to CONTRACT_FORMAT.md: an upstream read whose column status is INSUFFICIENT_INPUT counts as absent. Each consumer of a non-string upstream field adds `<upstream>.status` as a read, or the runner substitutes null. Combine with H7.

### H3 Cross-cutting: vendor and product names in field names and brief keys (rule 10)
- Evidence: field_name `google_update_window_tag` (L1-902); field_name `gsc_genai_surface_metrics` (L2-901; GSC is Google Search Console); field_name `discover_local_anti_clickbait_check` (L2-903; Google Discover); read `research_brief.own.search_console` (L2-901). Rule 10 forbids vendor and product names anywhere. The validator's VENDOR_WORDS list (gpt, claude, gemini, openai, anthropic, qwen, wan2, happyhorse, perplexity, fish audio) does not include these, so it passes them.
- Fix: rename the field_names to `update_window_tag`, `surface_metrics` and `local_framing_check`. Ask the search-silo export to use a neutral key (for example `own.engine_metrics`) and update BRIEF_FIELDS.md. Add "google", "search console", "gsc" and "google discover" to VENDOR_WORDS. Do not add bare "discover", because it matches "discovery".

### H4 L1-000 excel_base_brief: status undefined when an intake field is missing
- Evidence: on_missing_input covers only an absent or empty raw_brief. The rules say "Mark a field absent and list it in missing when the brief does not state it". So a brief with no main_keyword has no defined status. Rule 6 requires INSUFFICIENT_INPUT for an absent required value. Downstream L1-001 reads `L1-000.main_keyword` as required, so any OK status with "" becomes the only signal.
- Fix: state that status is INSUFFICIENT_INPUT when any of overall_site_description, content_type_profile, main_keyword, topics, target_outcome or market is not stated, and list each one in missing by name. Split the pass-through fields out (M3).

### H5 L1-007 site_base_url: the only read can legitimately be null, and the explicit-URL source is dropped
- Evidence: read `research_brief.own.ranking_url`, required:true. BRIEF_FIELDS.md: "string or null". It is null for any keyword the site does not rank for, so the column blocks on a normal run. Spec L1-007: "Canonical root domain / site base URL (from {{row.L1-000.excel_base_brief}} or explicit override)". The contract's depends_on includes L1-000, but no L1-000 field is read.
- Fix: add an optional intake field (for example `site_base_url`) to L1-000, sourced from user_input.site_base_url. In L1-007, read it with required:false, and read research_brief.own.ranking_url with required:false. Rule: take the explicit value first, then derive from the ranking URL. Return INSUFFICIENT_INPUT only when both are empty. Add a pattern to value, such as `^https?://[^/\s]+$`.

### H6 L1-902 google_update_window_tag: the update catalog is never read and has no legal root
- Evidence: reads contain only `research_brief.generated_at`. The rules say "Match the analysis date only against entries in the update catalog supplied to you", and on_missing_input says "list updates_catalog in missing". Rule 1 allows only depends_on fields, research_brief paths and user_input (L1-000 only), so no L1-902 read can supply a catalog. The model is forbidden to recall rollout dates, so the column returns INSUFFICIENT_INPUT on every run. window_days, source and the counts have no source either.
- Fix: move the catalog into the search-silo brief as `research_brief.update_catalog` (entries with id, title, category, date_start, date_end, is_ranking_rollout, window_days), add it to BRIEF_FIELDS.md, and read it with required:true. Or add an explicit catalog root to rule 1. Replace "list updates_catalog" with `research_brief.update_catalog`. Set `source` from an export field, not from a file name the model invents.

### H7 L1-902 google_update_window_tag: false and 0 mean "no overlap" when the column is INSUFFICIENT
- Evidence: on_missing_input: "return false for both booleans and 0 for the counts". The output also requires `confidence` as a non-null number, which on_missing_input does not mention. Probe: `has_ranking_update_overlap: null` fails schema (`expected type boolean, got null`), so the contract cannot express unknown.
- Fix: type has_ranking_update_overlap and suppress_reactive_rewrites as ["boolean","null"], the counts as ["integer","null"], and confidence as ["number","null"]. On INSUFFICIENT_INPUT, return null for all of them. Consumers gate on `L1-902.status` (H2).

### H8 L2-102 entity_and_competitor_gap_map: gaps is required, but an empty gaps is a valid result
- Evidence: `research_brief.gaps` required:true, described in BRIEF_FIELDS.md as "keywords competitors rank for and the own site does not". Rule: "If research_brief.competitors or research_brief.gaps is empty or research_brief.missing_data names it, return INSUFFICIENT_INPUT." A site that already covers every competitor keyword has empty gaps and gets blocked wrongly. The same applies to a "no gaps" result of this kind.
- Fix: make gaps required:false. Return INSUFFICIENT_INPUT only when missing_data names it or competitors is empty. When gaps is empty and competitors is not, return OK with competitor_gaps []. Keep competitors required:true.

### H9 L2-102 entity_and_competitor_gap_map: proof_opportunities has no permitted source
- Evidence: output field proof_opportunities (purpose: "non-commodity proof opportunities"). No read carries proof. L1-903.value describes "authority posture" only. L1-000.first_party_evidence is the only source, but L2-102's depends_on (L1-001, L1-903, L1-905) does not allow it. Rule 8: "No fact may be asked for that is not derivable from reads". The model would have to invent proof.
- Fix: add L1-000.first_party_evidence to L2-102's depends_on in spec/columns_L2.json, read it with required:false, and add the rule "proof_opportunities only from first_party_evidence; each item cites its entry in source_ref; otherwise []". Or drop the field and say so in the purpose.

### H10 L2-901 gsc_genai_surface_metrics: required reads that are legitimately null, and data_completeness is never read
- Evidence: `research_brief.own.search_console` (required:true), `research_brief.own.ai_feature_clicks` (required:true) and `research_brief.ai_citations` (required:true). BRIEF_FIELDS.md says search_console and ai_feature_clicks are "object or null", with no statement that null means "not collected". The rule "If ... own.ai_feature_clicks ... is null ... return INSUFFICIENT_INPUT" therefore blocks a keyword with no generative-feature clicks, which is a zero result. No column in either file reads `research_brief.data_completeness`, the only brief field that separates "not collected" from "zero" (owned_metrics, ai_citations).
- Fix: read `research_brief.data_completeness.owned_metrics` and `research_brief.data_completeness.ai_citations` (required:true). Set `own.ai_feature_clicks` to required:false. Return INSUFFICIENT_INPUT only when a completeness flag is false or missing_data names the input. Define the shape of ai_feature_clicks in BRIEF_FIELDS.md; the query_groups rule depends on it and the brief does not define it.

### H11 L2-902 query_fan_out_lattice: one empty real-query source blocks the column
- Evidence: `research_brief.serp.people_also_ask` required:true and `research_brief.serp.related_searches` required:true. The rule says "if the brief shows fewer than five real queries, return INSUFFICIENT_INPUT". A SERP with five PAA questions but no related_searches is blocked, which conflicts with the rule.
- Fix: make both required:false. Return INSUFFICIENT_INPUT only when the combined distinct queries are fewer than five, or when missing_data names serp.

### H12 L2-902 query_fan_out_lattice: covered and fan_out_coverage are tautological, and the schema rejects an honest result
- Evidence: rules say to take every sub_query from people_also_ask or related_searches "word for word" and to "Set covered to true only for a sub_query found in those fields". Covered is therefore true for every item and fan_out_coverage is always 1.0. The metric measures nothing. Schema minimum 0.8: a result with 3 of 5 covered (0.6) fails validation (probe above), which pushes the model to misreport. The spec is inconsistent: its objective says ">=85% planned coverage", its dynamic prompt says ">= 0.85", and its validator says 0.80. The contract silently uses 0.80 without noting the conflict. sub_queries and items have no minItems, so an OK result can have zero items (probe above).
- Fix: define covered as "a page topic in L1-904.topics addresses this sub_query". Add L1-904.topics (required:false) as a read and a rule for it. Remove the minimum from the schema and enforce the threshold in the rule with a status note, or keep 0.8 and cite the chosen spec value. Add minItems:5 to sub_queries and items.

### H13 L2-903 discover_local_anti_clickbait_check: contradictory framing rules and an unverifiable market check
- Evidence: rule "Judge framing only from the titles in research_brief.serp.engines", then "set clickbait_risk to unknown and say so in the summary". The purpose is to check framing, yet clickbait_risk is forced to unknown, so the check has no output. Market: "Judge market relevance only by comparing research_brief.country with the target market in L1-002.value". research_brief.country is "string or null" (BRIEF_FIELDS.md), and L1-002 is free text that may be "Global" or a region (its rules allow "Global scope"). There is no normalisation (for example "GB" vs "United Kingdom") and no rule for Global. The freshness check exists in the check enum, but no rule uses date_modified, even though the reads say "modification date".
- Fix: pick one. Either output clickbait_risk from titles with verdicts (drop the forced unknown and state that the judgement is title-only), or drop the field. Make L1-002 output an ISO 3166-1 alpha-2 code or "GLOBAL", a change to its rules. Set research_brief.country to required:false and state how a null country is handled. Write a freshness rule using only date_modified, or remove the freshness check.

### H14 L2-904 device_segmented_cro_baseline: the brief has no conversion data, and the archetype gate is dropped
- Evidence: BRIEF_FIELDS.md defines research_brief.benchmark only as "object (medians of competitor page measurements)", with no device or conversion key. The read is justified as "device-separated conversion values can be reported only from here", which the brief does not support. Rule 8 forbids numbers not supplied by reads, so the column can only return INSUFFICIENT_INPUT. The spec's content_types for L2-904 is ["landing_page_sales", "main_service_page"]. The contract has no applicability rule, so an informational_blog page gets a CVR baseline or an INSUFFICIENT_INPUT.
- Fix: either add explicit conversion keys to the brief export and to BRIEF_FIELDS.md (for example benchmark.cvr.desktop, .mobile and .top_quartile, each with its source), or remove L2-904 from the stage and record why. Add an applicability rule: when the archetype is not landing_page_sales or main_service_page, the orchestrator skips the column. Do not add a NOT_APPLICABLE status to only this schema.

## MEDIUM

### M1 Cross-cutting: schemas accept empty values under OK, and cannot condition on status
- Evidence: value fields in string columns (L1-001, L1-903, L1-901, L1-002, L1-007) have no minLength. The spec had minLength:1 and HF_NO_EMPTY_OUTPUT; the contract dropped both. Probes: L1-001 with status OK and value "" passes; L2-902 with zero sub_queries passes; L2-101 with status OK and intent null passes.
- Fix: add "minLength": 1 to value fields and minItems to required arrays. Use a JSON Schema `if`/`then` so that status OK requires the non-empty fields and status INSUFFICIENT_INPUT allows the empty ones. The harness validator supports minLength and minItems; `if`/`then` would need adding.

### M2 L1-000 excel_base_brief: the multi-column Excel intake mode is dropped
- Evidence: spec objective: "accept either a single structured/freeform Excel cell ... OR the merged record of the first few Excel intake columns". The contract reads only user_input.raw_brief. The spec's intake_mode is also removed.
- Fix: add optional user_input reads for each intake column (overall_site_description, page type, keyword, topics, outcome, market), required:false, with the rule that raw_brief and column values must not conflict. Or state in the purpose that only the single-cell mode is supported.

### M3 L1-000 excel_base_brief: pass-through fields are copied by a model
- Evidence: rule "Copy first_party_evidence, research_brief_path and research_brief_sha256 through unchanged". The spec marks this column deterministic_tool_tier, with is_deterministic_tool true. A model cannot guarantee an unchanged copy, and the checksum can silently change.
- Fix: copy these three fields in code, not in the prompt. Keep only the four text extractions for the model. Have the harness compare the copied values to user_input and fail on any difference.

### M4 L1-903 overall_site_description: claims cannot be traced to first_party_evidence
- Evidence: purpose: "business-supplied facts that every claim must trace back to". Output: value is a single string with no source list. Rules ("Ground every claim in the intake description or in first_party_evidence") cannot be checked.
- Fix: add `sources` as an array of {statement, source_ref}, where source_ref names the L1-000 field or the evidence index. Or limit the rule to a check on the output text.

### M5 L1-005 audience_and_persona_profile: optional-guardrail dependency and untraced pain points
- Evidence: rule "Set voice_register from compliance_guardrails when they are supplied" leaves voice_register undefined when L1-905.compliance_guardrails is absent, and that read is required:false. key_pain_points has no source. The spec's "objections" (in its objective) are not carried into any field.
- Fix: add a fallback rule: when guardrails are absent, derive voice_register from brand_voice_and_persona only. Give key_pain_points items a source_ref. Add objections as an item array, or state why it is dropped.

### M6 L2-101 search_intent: the "local" trigger is undefined, and evidence.source_ref is free text
- Evidence: purpose says market "decides whether a local intent applies". The rules say only "Base the choice only on the keyword, the market, the archetype and the research brief". No criterion says when "local" applies. evidence.source_ref is an unconstrained string, so the model can name any field.
- Fix: define the local criterion, for example "local only when the brief's results-page fields show location-specific results and the market is a single place". Make source_ref an enum of the column's read refs.

### M7 L2-102 entity_and_competitor_gap_map: forced item fields and duplicated arrays
- Evidence: each item must carry competitor_domain, best_position and word_count. For entity, relationship, proof_opportunity and buyer_objection items these have no meaning, and no rule says what to put in them. The top-level arrays core_entities, competitor_gaps, proof_opportunities and buyer_objections repeat content from items, with nothing requiring them to match. research_brief.benchmark is read with the purpose "to compare depth against", but no rule uses it.
- Fix: use oneOf per item_type, so that competitor fields are required only for competitor_gap items. Derive the top-level arrays from items, or drop them. Either add a rule that uses benchmark or remove the read.

### M8 L2-901 gsc_genai_surface_metrics: the quoted metrics and the opportunity have no output field
- Evidence: rule "Quote clicks, impressions and average position exactly as given in research_brief.own.search_console". The output has no field for these. The purpose says the column weighs "non-commodity opportunity" against CTR risk; neither the output nor a rule holds it. The rule "Name query groups only from data present in research_brief.own.ai_feature_clicks" depends on a shape that BRIEF_FIELDS.md does not define.
- Fix: add output `search_console` as an object {clicks, impressions, avg_position}, nullable, and `ai_feature_clicks` as a copy. Add `non_commodity_opportunity` as a string with a source_ref, or remove the phrase from the purpose.

### M9 Cross-cutting: reads that no rule uses, and rules that depend on optional reads
- Evidence: L2-901 reads L1-902.has_ranking_update_overlap, but no rule or output uses it. L2-902 reads L1-901.value ("decides which angles matter most"), but no rule uses it. L2-102 reads research_brief.benchmark (see M7). L2-901's CTR rule depends on research_brief.serp.engines, which is required:false.
- Fix: delete each unused read (rule 9: read only what the task needs), or add a rule and an output field for it. Make the reads a rule depends on required:true, or write what to do when they are absent.

## LOW

- L1 L1-901 content_type_profile: "Choose exactly one of ..." and "If no archetype fits, return status INSUFFICIENT_INPUT" conflict. Remove the second sentence, or write the no-fit rule as the only exit.
- L2 L1-904 page_topics_and_outcome: primary_topic is not required to be a member of topics. The rule "the intake topic that best serves the main keyword" has no fallback when none does. Require primary_topic to be in topics, and state the fallback.
- L3 L1-905 dynamic_site_dna_and_prompt_adapter: adapted_system_directive and visual_style_seed have no consumer in L1 or L2 (checked across all reads). Keep them only if a later stage consumes them, and say so. The YMYL rule ("describe advice or decisions that affect a person's health, money, safety or legal rights") has no answer when the inputs are silent. compliance_guardrails items have no source.
- L4 L1-905 dynamic_site_dna_and_prompt_adapter: adapted_prompt_framing is model-written instruction text that is injected into the user prompts of L2-101, L2-102 and L2-901. State in CONTRACT_FORMAT.md that such fields are data, and label them as framing terms in the prompts.
- L5 L1-902 google_update_window_tag: analysis_date is "the calendar date of the supplied brief timestamp" with no time zone. State UTC.
- L6 L2-102 entity_and_competitor_gap_map: buyer_objections are taken from people_also_ask, which holds questions, not objections. Write the mapping rule, or rename the field to buyer_questions.
- L7 L2-901 gsc_genai_surface_metrics: ai_impression_share_posture is free text with no enum or defined vocabulary, so it cannot be tested.
- L8 L2-904 device_segmented_cro_baseline: the summary strings desktop_cvr_benchmark_pct, mobile_cvr_benchmark_pct and top_quartile_cvr_pct repeat items as strings, while items holds numbers. Remove the duplicates.

# Independent review: contracts/L3.json and contracts/L4.json

Scope: 19 columns (L3: 5, L4: 14). Read-only review against CONTRACT_FORMAT.md, spec/BRIEF_FIELDS.md, contracts/L1.json and L2.json (field names and types), and the original spec columns spec/columns_L3.json and spec/columns_L4.json. The only file written is this one.

Verdicts: OK = no defect found; MINOR = fix before use, no blocking effect; MAJOR = a column blocks wrongly, invents data, cannot produce its purpose as written, or breaks part continuity. No column is OK.

Method note: spec system_instruction, validation rules, output contracts and dynamic prompts were read from a condensed dump that omitted langfuse_wiring, abstract_tier_binding and index fields, and long dynamic prompts were cut at 900 characters in the dump. The contracts were read in full for L3 and L4; L1 and L2 were read as field listings.

## Summary table

| field_id | field_name | verdict | reason (finding ids) |
|---|---|---|---|
| L3-901 | master_outline_multipart | MAJOR | Part identity and count undefined (H1); competitor_gaps blocks when empty (H15); word budget keys undefined (M1); no completeness rule (M2); proof candidates have no provenance (M3) |
| L3-902 | part_by_part_draft_plan | MAJOR | One entry per outline item, not per part (H1); visual_cue is always empty (M4); empty objection invites invention (M5) |
| L3-903 | internal_linking_graph_plan | MAJOR | source_part format differs from L4 (H1); in-page hash links replace cross-page links (M6) |
| L3-904 | three_second_confidence_hero | MINOR | trust_proof and CTA deliverables have no source (M7); page outcome not read (M7) |
| L3-905 | conversion_offer_stack | MAJOR | Offer has no source, so it is circular (H8); guarantee, pricing and timeline lack provenance and invite invented cost drivers (H9) |
| L4-301 | seo_meta_title | MINOR | Length rules contradict (M11); no schema cap (H17) |
| L4-302 | seo_meta_description | MINOR | Cap differs from spec (M11); no schema cap; banned list absent (M13) |
| L4-303 | canonical_url_slug | MINOR | "translate the keyword" assumes English; Latin-only filter drops letters (M12) |
| L4-901 | longform_part_01_intro_bluf | MAJOR | Whole plan arrays read without selector (H2); "who the page is for" has no audience read (H6); numbers may come from competitor data (H7); no CTA (M8); silent optional upstream (H16) |
| L4-902 | longform_part_02_core_deep_dive | MAJOR | Heading, entities, sub-queries and budget never read (H3); continuity from optional read (H16); vague rules (M9) |
| L4-903 | longform_part_03_framework_or_process | MAJOR | Self-contradictory table rule (H10); outline entry not read (H3); "Trade-Off" header and rule of thumb changed (L2) |
| L4-904 | longform_part_04_proof_cases_data | MAJOR | Empty evidence blocks L4-904 and four downstream columns (H4); no evidence references in output (M15) |
| L4-905 | longform_part_05_pitfalls_and_advanced | MAJOR | Whole plan array, no part selector (H2); failure rows not grounded in any read (M10) |
| L4-906 | longform_part_06_conclusion_cta | MAJOR | CTA deliverable and guarantee not read (H11); whole plan array (H2) |
| L4-907 | faq_human_ux_section | MAJOR | Count not enforced by schema; questions are keyword strings; objections dropped; covered/priority unread (H13) |
| L4-908 | objection_snapping_microcopy | MAJOR | Five placements from a two-role CTA ladder (H12); three required reads block the column (H12) |
| L4-909 | anti_chunking_rhythm_score | MAJOR | Deterministic metrics computed by a language model (H5); threshold differs from spec (H5) |
| L4-910 | entity_schema_graph_2026 | MINOR | Author branch always empty (M16); no site URL for @id (M16); headline/description mapping undefined (M16) |
| L4-911 | agentic_commerce_feed_attrs | MAJOR | 8 of 13 fields are fixed or null by rule, and the 500 px constant violates hard rule 8 (H14) |

Counts: MAJOR 14, MINOR 5, OK 0. Findings: HIGH 17, MEDIUM 20, LOW 6.

## Mechanical checks

1. INSUFFICIENT_INPUT objects. Built with harness.runner._insufficient_object(output_schema, []) for all 19 columns and validated with harness.schema.validate: 19 pass, 0 fail. Caveat: an empty missing list is accepted, so the schema cannot require the list to be filled (M19).

2. Token and reads parity. For all 19 columns the set of {{...}} tokens in dynamic_prompt equals the set of reads[].ref, and system_instruction contains no tokens. 19 of 19 pass.

3. Existing validator. `python3 scripts/validate_contracts.py --spec spec/spec.json --contracts contracts --brief spec/BRIEF_FIELDS.md` reports L3 5 of 5 and L4 14 of 14 passing. It prints 11 NOTE lines for L3 and L4 saying an upstream INSUFFICIENT_INPUT "would pass silently" through an optional read (H16).

4. Part identifier fields. The only fields that identify a part are the following. No rule defines a format, uniqueness or count for any of them.

| Long-form part | L3-901.items | L3-902.items | L3-903.items |
|---|---|---|---|
| L4-901 (Part 01) | `part_number` ("use the entry whose part_number is 01") | `part_number` ("the part_number 01 entry") | `source_part` ("source_part is 01") |
| L4-902 (Part 02) | not read | `part_number` ("part_number 02") | `source_part` ("source_part is 02") |
| L4-903 (Part 03) | not read | `part_number` ("part_number 03") | not read |
| L4-904 (Part 04) | not read | `part_number` ("part_number 04") | not read |
| L4-905 (Part 05) | not read | none named; the whole array is read | not read |
| L4-906 (Part 06) | not read | none named; the whole array is read | not read |

L3-901.items has no identifier except `part_number`, and it is not unique by rule. L3-902.items has `part_number` only. L3-903.items has `source_part` only; the spec example for it is "Part 02", not "02" (spec/columns_L3.json, L3-903 dynamic_prompt).

5. Upstream fields never read by any L3 or L4 column: L1-000 overall_site_description, topics, target_outcome, market, site_url; L1-903 (all); L1-904 (all); L1-005 (all); L1-007 (all); L1-902 (all); L1-905 is_regulated_ymyl, visual_style_seed, adapted_system_directive; L2-101 (all); L2-102 items; L2-901 (all); L2-902 fan_out_coverage; L2-903 (all); L2-904 (all).

## HIGH

### H1 Part identity and grain (L3-901, L3-902, L3-903, L4-901 to L4-904)
- Evidence: L3-901.items.part_number is `{"type": "string"}` with no pattern, enum or uniqueness rule. The rule "Create one section per planned part, numbered in order from Part 01, and set heading_level for each section" allows H1 to H4 entries, so several entries can share one part number. L4-901 says "the entry whose part_number is 01" as if one entry exists. L3-903 emits `source_part`, while the spec example is "Part 02" and L4-901 and L4-902 compare against "01" and "02". No rule fixes the part count, but L4-901 to L4-906 assume six.
- Fix: Make L3-901 emit `parts`, with exactly six items, `part_number` enum ["01","02","03","04","05","06"], minItems 6 and maxItems 6. Move H2 to H4 headings into a nested `sections` array. Apply the same enum to L3-902.items.part_number and L3-903.items.source_part, and state the format `NN` in each rule. Make the runner select entries by part number before building the prompt.

### H2 L4-905 and L4-906 read the whole plan with no selector (L4-905, L4-906, also every part prompt)
- Evidence: L4-905 reads L3-902.items with the reason "the per-part plan ... that Part 5 must follow". L4-906 reads it with "the part plan, whose closing part sets the goal". Neither rule names a part number. Every part prompt also inserts the full array, for example "Outline items (use the part_number 01 entry): {{L3-901.items}}" in L4-901. The model therefore sees every part's goal and objection, which invites copying from another part.
- Fix: Add a selector to reads (for example `select: {part_number: "05"}`) applied by the runner, and make L4-905 and L4-906 state "take the entry whose part_number is 05 (06)". Do the same for L3-901 and L3-903 entries in L4-901 and L4-902.

### H3 Under-read: L4-902 to L4-906 never read their own outline entry (L4-902 to L4-906)
- Evidence: L4-902 reads L4-901.value, L3-902.items, L3-903.items and L1-905 fields. L4-903 reads L4-902.value, L3-902.items and L1-905. L4-904 reads L1-000.first_party_evidence, L3-902.items and L4-903.value. L4-905 and L4-906 read L3-902.items and the prior part. None reads L3-901.items, so no part after Part 01 knows its heading, `entities_covered`, `sub_queries_mapped`, `objections_addressed` or `word_budget`. The rule "Give no length target, because no read field carries one" (L4-902, L4-904) is false, because L3-901.items.word_budget exists.
- Fix: Add `L3-901.items` (required, selected to the part) to L4-902 to L4-906. Replace the "no length target" rules with "use word_budget of the part entry; when it is empty, give no target".

### H4 One empty first-party evidence set blocks five columns (L4-904, L4-905, L4-906, L4-907, L4-909)
- Evidence: L4-904 reads L1-000.first_party_evidence as required:true, and its on_missing_input returns INSUFFICIENT_INPUT when it is empty. L4-905 requires L4-904.value, L4-906 requires L4-905.value, L4-907 requires L4-904, L4-905 and L4-906 values, and L4-909 requires all six part values. A site with no case studies therefore returns INSUFFICIENT_INPUT for five columns, though Parts 5 and 6 need no proof to be written.
- Fix: L4-905 and L4-906 read `L4-904.status` and write without a proof section when it is not OK. L4-904 returns status "NO_EVIDENCE" (not INSUFFICIENT_INPUT) with an empty value, and L4-907 and L4-909 take the list of parts that exist rather than requiring all six.

### H5 L4-909 asks a language model to compute deterministic metrics (L4-909)
- Evidence: The rule says "Split each read part into sections at its Markdown headings, then count its words, sentences and single-sentence sections exactly as written", and "Set sentence_len_std_words to the population standard deviation". The spec marks this column `is_deterministic_tool: true` with `execution_policy: run_once`. The contract's execution_tool rule accepts "an empty string when the counts were made by reading the text". The numbers cannot be checked against the text, so the harness untraceable_numbers check cannot catch errors. The threshold is also inconsistent: the contract's passed rule uses "at least 4.0", while the spec output contract says "sentence_len_std_words (>= 4.5)" and the part columns say "std dev >= 4.5".
- Fix: Turn L4-909 into a code column. Set execution_tool to a stdlib script identifier and remove the model call. Define the splitters in the contract: heading split pattern, sentence terminator rule, word tokenizer and whether table rows count. Use one threshold everywhere.

### H6 "Who the page is for" has no audience read (L4-901)
- Evidence: The rule says to open with a sentence and then give "the value promise, who the page is for and a short roadmap". Its reads are research_brief keyword and missing_data, L3-901.items, L3-902.items, L3-903.items and L1-905 framing, voice and guardrails. L1-005 audience_and_persona_profile (primary_audience, key_pain_points) is read by no L3 or L4 column, so the audience must be invented.
- Fix: Read L1-005.primary_audience (required) in L4-901 and L3-901, and L1-005.key_pain_points (optional) in L3-902. Rule: name the audience only as stated in primary_audience.

### H7 Competitor-derived numbers can reach first-party copy (L4-901, L4-902, L4-903, L3-901, L3-904)
- Evidence: L4-901 says "use a number with its unit only when a read field states it". The read fields that carry numbers are research_brief.benchmark (competitor medians, through L3-901) and proof candidates from L2-102.proof_opportunities, which reach L3-901.items.proof_candidates, L3-902.items.proof_element and L3-904.trust_proof. Per REVIEW_L1_L2.md H9, proof_opportunities has no permitted source, so these may be competitor claims. Nothing separates internal research figures from proof the site may publish.
- Fix: Add a rule that research_brief values are never printed in copy. First-party numbers come only from L1-000.first_party_evidence, with a source_ref. Proof candidates may be used only when they carry a first_party_evidence source_ref.

### H8 The offer stack has no source for its offer (L3-905)
- Evidence: L3-905 reads L3-904 (headline, CTAs, items), L1-905 framing and guardrails. Rule 1 says: "Build core_offer, value_anchors and cta_ladder only from the hero headline, slots and CTAs, and never add a component the hero does not name." The hero reads no offer data (its reads are keyword, archetype, brand voice, guardrails, h1_title and outline items), so core_offer is circular. L1-903 overall_site_description, L1-904 desired_outcome and L1-000 target_outcome are never read.
- Fix: Read L1-903.value (required) and L1-904.desired_outcome (required) in L3-905, and L1-000.first_party_evidence (optional) for offer terms. Rule: core_offer must be a component named in L1-903.value; if none is named, return INSUFFICIENT_INPUT.

### H9 Guarantee, timeline and pricing lines have no provenance (L3-905 into L4-908, L4-911)
- Evidence: core_offer, risk_reversal_guarantee, timeline_promise and pricing_framing are top-level strings with no source_ref; only items[] carries source_ref. The rule "describe cost drivers in words instead" has no read to draw from, so the model names drivers from general knowledge. L4-908 copies risk_reversal_guarantee into microcopy, and L4-911 copies pricing_framing and timeline_promise into feed attributes.
- Fix: Make each commercial line an object {text, source_ref}, where source_ref points to an L1-000 evidence entry or a hero slot, and leave text empty when there is none. Drop "describe cost drivers" unless a read field lists cost drivers.

### H10 L4-903 contradicts itself on the comparison table (L4-903)
- Evidence: Rule 4 says "Include one Markdown comparison table ..., filled only with alternatives the read fields name; write no table when they name none." The only reads are L3-902.items (narrative_goal, reader_objection, proof_element, visual_cue, transition_hook) and L1-905. None carries alternatives, so every run hits both "include" and "write no table".
- Fix: Add `alternatives` (array of {name, source_ref}, minItems 2) to L3-902.items. Make the table conditional on that array. Delete "Include one ... table" from the rule.

### H11 Conclusion CTA and guarantee reminder have no source (L4-906)
- Evidence: The rules require a CTA that "names a deliverable found in the read fields" and forbid a guarantee, timeline or price "unless a read field states it". Reads are L4-905.value, L3-902.items and L1-905. L3-905.cta_ladder, risk_reversal_guarantee and timeline_promise are not read. The CTA deliverable is therefore invented, and it can disagree with the CTA that L4-908 writes beside the ladder. The spec's risk-reversal reminder cannot be produced.
- Fix: Read L3-905.cta_ladder (required) and L3-905.risk_reversal_guarantee (optional) in L4-906. Rule: copy the primary CTA verbatim from cta_ladder, and restate the guarantee verbatim or omit it.

### H12 L4-908 cannot place five items on a two-role CTA ladder, and three reads block it (L4-908)
- Evidence: Rule: "Write at least five items, each placed beside one call to action from the cta_ladder read field". L3-905.cta_ladder.role is an enum of primary and secondary only, so five placements must repeat a CTA or invent one. Required reads are cta_ladder, risk_reversal_guarantee, pricing_framing and timeline_promise, so an empty guarantee (see H9) returns INSUFFICIENT_INPUT for the whole column. The spec's five placements (Hero Primary CTA, Offer Stack CTA, Comparison Table CTA, Proof & Guarantee CTA, Conclusion CTA) are dropped without replacement.
- Fix: Define fixed placements: hero (L3-904.primary_cta), offer stack and conclusion (L4-906.value CTA line). Require at least one item per placement that has a CTA. Make risk_reversal_guarantee, pricing_framing and timeline_promise optional, and emit an item only when its source text is non-empty.

### H13 L4-907 FAQ count is unenforced, and questions can be keyword strings (L4-907)
- Evidence: "Write 10 to 15 items; this range is a rule of this contract, and the output schema sets no count limit." The items schema has no minItems or maxItems. The rule "Take every question from a sub_query value" makes sub-queries the questions, but they are search strings, while the spec asks for "specific natural reader/buyer question". The rule "add no objection, pricing or edge-case question that those items do not contain" drops the spec's objection, pricing and edge-case coverage. L2-902.items.covered and priority are not read, so answered sub-queries can be asked again.
- Fix: Schema minItems 10 and maxItems 15. A question may be a natural rewording of a sub_query, with fan_out_subquery_covered set to an exact sub_queries value that code checks. Read L2-902.items filtered to covered is false and sorted by priority. Read L2-102.buyer_objections (optional) and L3-905.pricing_framing and timeline_promise (optional) as additional question sources, each with its own source_ref.

### H14 L4-911 commerce feed is mostly void (L4-911)
- Evidence: The rules fix min_product_image_px to 500, width and height to null, handling_cutoff_time and minimum_order_value to null, and compatible_accessories, substitutes and loyalty_labels to empty arrays. That is 8 of the 13 top-level fields, fixed in every run. The spec required width and height of at least 1024 px and real handling and minimum-order data. The 500 is a number no read supplies, which breaks hard rule 8.
- Fix: Remove the fixed fields from the output, or move min_product_image_px into a harness constant. Read first-party product and logistics facts from L1-000 (optional) for the fields that are needed. Confirm the feed applies to service archetypes at all, since L1-901 has no product archetype.

### H15 L3-901 blocks when competitor_gaps is legitimately empty (L3-901)
- Evidence: L2-102.competitor_gaps is read with required:true. A site that already covers every competitor gap has an empty list, and that returns INSUFFICIENT_INPUT for the outline. This is the same defect as REVIEW_L1_L2.md H8 for L2-102.gaps.
- Fix: Make it required:false. Return INSUFFICIENT_INPUT only when competitors are absent or research_brief.missing_data names gaps. With empty gaps, plan from core_entities and sub_queries and state "no gap" in summary.

### H16 Upstream INSUFFICIENT_INPUT is never read, so optional reads write weaker content silently (L3-903, L4-901, L4-902, L4-903, L4-904, L4-908, L4-910)
- Evidence: No L3 or L4 read targets `<upstream>.status`. The validator's NOTE lines name 11 optional reads that pass silently: L3-903 (L1-905.adapted_prompt_framing), L4-901 (L3-903.items), L4-902 (L4-901.value, L3-903.items), L4-903 (L4-902.value), L4-904 (L4-903.value), L4-907 (L1-905.brand_voice_and_persona), L4-908 (L4-906.value, L1-905.brand_voice_and_persona), L4-910 (L1-002.value, L1-905.inferred_subject_vertical).
- Columns that would write poor output without stopping: L3-903 (no anchor terminology); L4-901 (no link map, and voice falls back to generic); L4-902 and L4-903 (continuity and links lost); L4-904 (tone lost); L4-908 (conclusion placement lost); L4-910 (contentLocation and articleSection silently omitted, and the graph still validates).
- Fix: Add these required reads: L1-905.status to L3-903 and L4-910; L3-903.status to L4-901 and L4-902; L4-901.status to L4-902; L4-902.status to L4-903; L4-903.status to L4-904; L4-906.status to L4-908; L1-002.status to L4-910. Rule: if the upstream status is INSUFFICIENT_INPUT, return INSUFFICIENT_INPUT and list the upstream field in missing.

### H17 The spec's hard gates are gone (cross-cutting, all L3 and L4)
- Evidence: The spec validators include VAL_LONGFORM_PART_MIN (550 words), VAL_ANTI_CHUNKING, VAL_FACT_JUDGE, val_max_chars_60 and val_max_chars_160, val_slug_pattern, VAL_LIST_RANGE_10_15, VAL_LIST_MIN_5, VAL_IMAGE_500_FLOOR, HF_NO_RETIRED_SCHEMA and HF_ANTI_AI_SLOP. In contracts/L3.json and L4.json, no output schema has maxLength, pattern, minItems or maxItems (only the status enums and nested types), and no column names a rule id. The remaining gates exist only as prompt sentences.
- Fix: Add a `checks` array to CONTRACT_FORMAT.md (maxLength, pattern, minItems, maxItems, banned_terms, min_words) and express what JSON Schema can express in the schema: maxLength 60 on L4-301, a slug pattern on L4-303, minItems and maxItems on L4-907, L4-908, L4-909 and L3-903. The harness must reject violations.

## MEDIUM

### M1 Word budgets: undefined benchmark keys, one median spread over parts, dropped archetype ranges (L3-901, L4-901 to L4-906)
- Evidence: L3-901: "Set word_budget and target_word_count only from research_brief.benchmark, and leave them empty when the benchmark is absent." BRIEF_FIELDS.md defines benchmark only as "object (medians ...)" with no keys. The spec gave archetype ranges (2,500 to 8,000 words for the page; 600 to 900, 900 to 1,400, 700 to 1,100, 800 to 1,200 and 400 to 700 for Parts 1 to 6). The contract keeps none. L4-902 and L4-904 say "give no length target", L4-905 hard-codes 700 to 1,100 and L4-906 hard-codes 400 to 700.
- Fix: Add a project-independent archetype table of part length ranges to the contract (archetypes are not site-specific), let benchmark refine it, name the benchmark key used, and give all six parts the same length rule.

### M2 No completeness rule for L3-901 (L3-901)
- Evidence: The purpose says "mapping every entity, competitor gap, fan-out sub-query, buyer objection and proof candidate to a numbered part", but no rule requires every value to appear in an item, and there is no unmapped list.
- Fix: Add a rule: every core_entities, competitor_gaps and sub_queries value appears in at least one item. List unmapped values in `missing` and return INSUFFICIENT_INPUT.

### M3 Provenance missing on mapped values (L3-901, L3-902)
- Evidence: entities_covered, sub_queries_mapped, objections_addressed and proof_candidates are string arrays with one item-level source_ref, so a single proof candidate cannot be traced to its input.
- Fix: Convert the four arrays to objects {text, source_ref}, where source_ref names the L2-102.items or L2-902.items entry.

### M4 visual_cue is always empty (L3-902)
- Evidence: Rule: "Write visual_cue only from data the outline item carries, and leave it empty when the item carries none." L3-901.items carries no visual field, so the field is always empty. The spec asked for a data table or visual cue. L1-905.visual_style_seed is the only visual source and is not read.
- Fix: Make visual_cue an enum (table, chart, diagram, image, none), read L1-905.visual_style_seed (optional) to choose it, or remove the field.

### M5 Empty objection invites invention; top-level transition_hooks is unspecified (L3-902)
- Evidence: reader_objection has no rule for an empty source, although objections_addressed is optional upstream (L2-102.buyer_objections). The Part writers then answer an objection that was never supplied. transition_hooks (top level) has no rule and repeats items[].transition_hook.
- Fix: Allow reader_objection to be empty and say so in the rule; the Part writers then state no objection. Remove transition_hooks or give it a rule and a source.

### M6 In-page hash links replace cross-page internal linking; slug scheme undefined (L3-903)
- Evidence: The spec's href is a relative `/slug` link to other pages of the site. The contract's rule is "a hash sign followed by a lowercase, hyphenated slug of the target section heading". Cross-page linking is lost even though L1-007.site_base_url exists and is not read. The slug algorithm is undefined (accents, punctuation, duplicates), and no check confirms that the heading exists, so an anchor can point nowhere.
- Fix: Restore cross-page links from a read list of site pages (a new L1 field), or document the in-page scheme. Define the slug as one shared function used by the renderer, and require unique headings. Add minItems 5 when the outline has at least five parts.

### M7 Hero: trust proof, CTA deliverables and outcome (L3-904)
- Evidence: trust_proof, subheadline and CTAs are top-level strings with no source_ref. "Write each CTA as a specific action with its deliverable" invents a deliverable, because no read names one. The spec's subheadline quantified the buyer outcome and timeframe; that is dropped. L1-904.desired_outcome, which holds the page's outcome, is not read.
- Fix: Read L1-904.desired_outcome (required) for the subheadline. Give trust_proof a source_ref. A CTA names a deliverable only when it appears in L1-904 or first_party_evidence; otherwise it names the action alone.

### M8 Vague rules and a dropped CTA cue (L4-901)
- Evidence: "Open with one short sentence" has no limit (spec: 16 words or fewer). "a short roadmap" has no length. The spec's above-the-fold CTA cue is not produced, because L3-904 is not read. The spec's keyword-in-first-60-words check is now "in the opening paragraph", which has no measure.
- Fix: First sentence of 16 words or fewer; keyword within the first 60 words; roadmap of one sentence per part entry; read L3-904.primary_cta (optional) and end Part 1 with it.

### M9 Vague and conflicting rules in Part 2 (L4-902)
- Evidence: "one practitioner analogy" and "one line that begins 'Rule of thumb:'" conflict with "With no number in the read fields, write no number", because a rule of thumb is usually numeric. "a trade-off in plain comparison words" has no word list.
- Fix: Give a list of comparison phrases (for example "compared with", "versus", "instead of"). State that a rule of thumb may be qualitative.

### M10 Failure rows are not grounded, and advanced tactics are unspecified (L4-905)
- Evidence: "Use only claims, terms and figures found in the read fields" conflicts with "one row per failure". Neither L4-904 nor L3-902 holds any failure mode, so each row is invented. The field name and purpose promise "advanced tactics", but no rule asks for them.
- Fix: Source the failure rows from first-party evidence or from a new L3-902.risks array with source_ref. Allow zero rows when none is supported. Align the field name and purpose with the rules.

### M11 Title and description length rules contradict and are not enforced (L4-301, L4-302)
- Evidence: L4-301: "Keep the title no longer than the H1 wording" conflicts with "aim for 50 to 60 characters and never exceed 65". The spec capped it at 60 characters (resolved text: 58). L4-302 caps at 160 characters where the spec says 155. The schemas have no maxLength.
- Fix: One rule per field: L4-301 50 to 60 characters, maxLength 60; L4-302 140 to 155 characters, maxLength 160. Delete the H1 clause.

### M12 Slug rule assumes English and drops letters (L4-303)
- Evidence: "translate the keyword and add no words" changes the keyword the URL must match and assumes English. "keep only the characters a to z and 0 to 9" removes accented letters ("café" becomes "caf") and empties non-Latin keywords, which then return INSUFFICIENT_INPUT silently.
- Fix: No translation. Fold to ASCII (NFKD, drop combining marks), then apply the rule, and return INSUFFICIENT_INPUT only when nothing remains. Add the pattern as a schema check.

### M13 Banned phrases enforced in some columns only (L3-904, L3-905, L4-301 to L4-303, L4-901 to L4-904, L4-907, L4-908, L4-910, L4-911)
- Evidence: The six banned phrases appear in the rules of L4-905 and L4-906 and in the L4-909 counter. The other prose columns say only "avoid AI-style clichés", which is undefined. The spec made the six phrases a hard fail on all of them.
- Fix: Use one shared banned list in CONTRACT_FORMAT.md, applied to every prose column and enforced by the harness.

### M14 No control over repetition across parts (L4-902 to L4-906)
- Evidence: L4-902 to L4-904 see only the previous part. L4-905 and L4-906 see only the previous part too, so Part 5 can restate Part 1. "Do not repeat" is an untested instruction.
- Fix: Have each part output `claims_used` (short list of points made). Pass the accumulated list forward. Add an 8-word shingle overlap check between parts to the L4-909 code column.

### M15 The worked numbers have no evidence references (L4-904)
- Evidence: The output is one string. The rule "Show a worked calculation only from numbers that a first_party_evidence statement gives" cannot be checked, because no number is tied to an evidence index.
- Fix: Output `evidence_used`: list of {evidence_index, number, unit}. Validate each number against L1-000.first_party_evidence in code.

### M16 Schema graph branches are dead, and identifiers cannot resolve (L4-910)
- Evidence: author_node is always empty, author_bio is null and author_evidence_available is false by rule, although L1-005.author_persona is unread. The spec's Organization, Person and BreadcrumbList branches are dropped. @id, isPartOf and mainEntityOfPage need an absolute site URL, but L1-007.site_base_url is not read. L1-903 site description, read in the spec, is also dropped. The mapping from fields to name, headline, description and identifier is undefined.
- Fix: Read L1-007.value (optional) for absolute URLs. Read L1-005.author_persona only if it is verified as a bio, and otherwise leave author_node empty. Define the mapping: name and headline from L4-301, description from L4-302, identifier from L4-303, about from L1-001, articleSection from L1-905.inferred_subject_vertical.

### M17 Schema looseness: free text where enums belong, and string arrays that should be objects (cross-cutting)
- Evidence: L4-909.execution_tool is a free string (spec: deterministic tool identifier). L3-902.visual_cue is free text (M4). L3-903.source_part and href are free strings. word_budget and target_word_count are strings, not integer ranges. L4-907.fan_out_subquery_covered is free text and should equal a sub_queries value. L4-911.handling_cutoff_time has no time pattern. L3-901.entities_covered, sub_queries_mapped, objections_addressed and proof_candidates are string arrays (M3); L4-911 compatible_accessories, substitutes and loyalty_labels are string arrays that are always empty.
- Fix: Enums and patterns for the fields above, integer minimum and maximum for word budgets, objects for the arrays (see M3), and removal of the always-empty arrays (H14).

### M18 Markdown outputs expose no structure (L4-901 to L4-906)
- Evidence: Each part returns one `value` string. L4-909 must split at headings, L4-907 must ground FAQ answers per part, and L4-910 needs a headline and description, but none of them has a headings list or word count to read.
- Fix: Add `headings: [{level, text}]` and `word_count` to the six part outputs. Let L4-909 and L4-910 read them.

### M19 The schema cannot condition on status (cross-cutting)
- Evidence: An INSUFFICIENT_INPUT object with missing [] validates. An OK object with empty items validates (L3-901.items, L3-902.items, L3-903.items and L4-908.items have no minItems). The harness check in mechanical item 1 therefore cannot prove the missing list is filled.
- Fix: Use JSON Schema conditionals: when status is INSUFFICIENT_INPUT, missing has minItems 1; when status is OK, the item arrays have minItems 1. Same issue as REVIEW_L1_L2.md M1.

### M20 Signals that are produced upstream and never read (L3-901, L3-904, L4-901, L4-910)
- Evidence: L1-905.is_regulated_ymyl (not read) decides whether claims need stricter limits. L2-903.clickbait_risk and author_authority_angle (not read) are the checks the rules ask for: L3-901 and L3-904 say "non-clickbait", and L4-910 needs an author. L1-902.suppress_reactive_rewrites (not read) is not used by any L3 or L4 column.
- Fix: Read is_regulated_ymyl (optional) in L3-904 and L4-901, L4-905 and L4-906, and add a stricter-claims rule when true. Read clickbait_risk in L3-901. Read author_authority_angle in L4-910. Confirm the intent of suppress_reactive_rewrites or record why L3 and L4 ignore it.

## LOW

### L1 Part labels are inconsistent (L4-905, L4-906, L4-907, L4-909)
- Evidence: L4-905 and L4-906 say "Part 5" and "Part 6", while L4-901 to L4-904 say "Part 01" to "Part 04" and L3-901 uses "01".
- Fix: Use the `NN` format from H1 everywhere.

### L2 Spec drift in the comparison table and the analogy (L4-903)
- Evidence: The contract header is "| Criterion | Approach A | Approach B | Trade-off |". The spec is "Trade-Off". The spec's "Rule of thumb or analogy" requirement is dropped from L4-903.
- Fix: Restore the spec header and the rule of thumb or analogy.

### L3 Over-reads (L4-908, L4-910, L4-901)
- Evidence: L4-908 reads all of L4-906.value "for conclusion placement", but needs only the CTA line. L4-910 reads all of L4-901.value for the description, although L4-302 already holds the meta description. L4-901 receives the whole L3-903.items array.
- Fix: Select only the needed entry or field (see H2 for the selector).

### L4 Headline rule is not testable (L3-901)
- Evidence: "Write h1_title ... in plain, non-clickbait wording" has no test. L3-901 does not check that the keyword is in the H1.
- Fix: "h1_title contains research_brief.keyword verbatim, case-insensitive, and is 70 characters or fewer." Testable in code.

### L5 About property is a bare string (L4-910)
- Evidence: The output schema types `about` as a string. schema.org expects a Thing, and the rule gives no name mapping.
- Fix: Define the mapping explicitly (for example a Thing node with name equal to the keyword).

### L6 Coverage of the six parts is not checked (L4-907)
- Evidence: "cover all six parts across the list" is a rule with no schema or code test.
- Fix: Add a code check that every grounded_in value from L4-901 to L4-906 appears at least once, when those parts exist.

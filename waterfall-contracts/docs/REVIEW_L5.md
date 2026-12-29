# Independent review: contracts/L5.json

Scope: 14 columns (L5-901 to L5-914). Read-only review against CONTRACT_FORMAT.md, spec/columns_L5.json and the upstream output schemas in contracts/L1.json, L3.json and L4.json. Only this file was written.

Verdicts: OK = no defect found; MINOR = fix before use, no blocking or invention effect; MAJOR = a chain hop is broken, a column invents data or cannot produce its output as specified.

## Summary table

| field_id | field_name | verdict | reason (finding ids) |
|---|---|---|---|
| L5-901 | visual_brand_art_direction | MINOR | Pixel size and 500 px floor dropped (M5); ambiguous "include no text" (M13); no summary or confidence rule (L1, L2) |
| L5-902 | hero_image_prompt_pro | MINOR | Three aspect ratios never listed in rules (M5); setting forced when promise states none (M5) |
| L5-903 | editorial_illustration_prompts | MINOR | caption has no source rule; style_tokens is a string so token reuse is untestable (M6) |
| L5-904 | infographic_data_viz_spec | MAJOR | Charts allowed without numeric proof, so values can be invented (H7); annotations unbound (M7) |
| L5-905 | pdp_narrative_gallery_prompts | MAJOR | Fixed roles force a durability claim; archetype gate dropped; e-commerce field name (H8); linked_benefit unbound (M8) |
| L5-906 | social_thumbnail_variants | MINOR | Count (5+) dropped with no replacement; placement mapping absent (M12) |
| L5-907 | video_creative_brief | MAJOR | No duration source anywhere (H1); archetype over-read for length (H1); summary unruled and two dead fields (M3) |
| L5-908 | video_scene_storyboard_json | MAJOR | duration_seconds always null, no start or end (H1); narration_ref has no wording source (H3); scene identity (M2) |
| L5-909 | video_ai_generation_prompts | MINOR | Art direction read optional, so lighting can be invented (M1); start-frame image has no alt_text (M1) |
| L5-910 | voiceover_full_script_ssml | MAJOR | Break time set to scene length (H2); no scene markers (H2); speaks direction text (H3) |
| L5-911 | voice_casting_and_prosody_profile | MINOR | Pace basis ("sentence length and rhythm") is untestable (L3) |
| L5-912 | audio_sound_design_and_music_spec | MAJOR | Ducking read from a one-name summary (H4); cues carry no scene_id (M4); timing unavailable (H1) |
| L5-913 | video_captions_srt_and_chapters | MAJOR | Reads only narration SSML, so every cue time is null (H5); no SRT output despite the name (H5) |
| L5-914 | shortform_repurpose_cutdowns | MAJOR | Aspect hard-coded to 9:16, cutdown list never read (H6); social_cta can be invented (H6); count and length lost (M11) |

Counts: MAJOR 8, MINOR 6, OK 0.

## Mechanical checks

Method: inline Python (not saved). `harness.runner._insufficient_object(output_schema, [])` built for each column and checked with `harness.schema.validate`. Also checked: `{{...}}` token set equals `reads[].ref` set; every read resolves to a property of the upstream output schema; each column's `depends_on` in spec/columns_L5.json equals the set of read roots.

- Insufficient objects: 14 of 14 pass. No failures.
- Token parity: 14 of 14 match exactly.
- Read paths: every read resolves in its upstream schema. `depends_on` matches reads for all 14 columns.
- Vendor scan (case-insensitive, whole word, every string in the file): no hit for youtube, tiktok, instagram, facebook, linkedin, twitter, shopify, amazon, google, midjourney, runway, sora, elevenlabs, wan, qwen, kling, veo.
- "ssml" hits, all in L5-910 (field_name `voiceover_full_script_ssml`, purpose, role). SSML is a W3C markup standard, not a vendor, so no rule 10 vendor violation. "srt" in L5-913 field_name is a caption format name, also not a vendor.
- Not a vendor but a rule 10 issue: "pdp" in L5-905 field_name and "product gallery art director" in its role (H8).

## HIGH

### H1 Timing has no source anywhere in the chain (L5-907, L5-908, L5-909, L5-912, L5-913, L5-914)
- Evidence: no field in L1, L3, L4 or the L1-000 intake carries a runtime or a per-beat duration. "runtime" and "duration" appear only in L5.json. L5-907 `target_runtime_sec` has the rule "leave target_runtime_sec null unless a read field states one", and no read states one, so it is always null. L5-907 reads `L1-901.value` with why "the content archetype that sets the video's length and pacing", but that enum (landing_page_sales, main_service_page, informational_blog, technical_deep_dive) states no length: this is an over-read. L5-908 rule "Set duration_seconds only from a duration the read fields state, and use null when none is stated" is therefore always null. Downstream: L5-909 duration_seconds null; L5-912 start_sec and end_sec null; L5-913 start and end null; L5-914 duration_seconds null; L5-910 breaks omitted. Every run emits an untimed video chain.
- Fix: make timing an explicit input. Add an optional `user_input.target_runtime_sec` (or per-beat `target_seconds`) to the L1-000 intake, passed through unchanged. In L5-907 read it with required false and emit `target_seconds` (integer or null) per beat from that read only. Change the L5-907 `why` for `L1-901.value` to "content archetype for hook and pacing tone". In L5-908 add `start_seconds` and `end_seconds` (cumulative sums of target_seconds; null if any beat is null). Use `_seconds` names in L5-912, L5-913 and L5-914 (see M14). State the null-propagation rule once in each system_instruction.

### H2 L5-910 sets each pause to the scene length, and scene identity is lost
- Evidence: rule "Place a break element at each scene boundary and set its time attribute to that scene's duration_seconds; leave the time attribute out when the duration is null." A 6-second scene inserts 6 seconds of silence, which contradicts the purpose "pauses at scene boundaries". The rule gives no unit or format for `time` (SSML needs a value such as "0.5s"). No scene marker is written, so L5-911, L5-913 and L5-914 cannot map the script back to `scene_id`. L5-914 needs that mapping for `voiceover_excerpt`.
- Fix: replace the rule with "Place a break of 0.5s at each scene boundary, written as `time="0.5s"`." Add "Place `<mark name="{scene_id}"/>` at the start of each scene's narration, using the scene_id from L5-908." Restrict the allowed elements to speak, break, mark and emphasis, and state that list in the rules (also see M9).

### H3 Narration wording has no source, so L5-908 and L5-910 invent or speak directions
- Evidence: L5-907 items carry only `narration_direction`, which is an instruction, not spoken text. L5-908 rule "Write visual, on_screen_text and narration_ref using only wording found in the read fields, and add no fact, figure, name or claim that they do not state." No read field contains spoken wording, so `narration_ref` is either a direction (which L5-910 would then speak as narration) or model-written narration with no source. L5-910 rule "speaking only the narration_ref wording of each scene" makes the spoken script the output of that unsourced step. The field name `narration_ref` also describes a reference, not text.
- Fix: in L5-907 add `narration_text` per beat: spoken sentences quoted verbatim from `L4-901.value` or `L4-906.value`, with `source_ref` naming the part, and empty when no quote exists. Rename `narration_ref` to `narration_text` in L5-908 and state "copy narration_text; write no sentence that is not a quote from a read field". L5-910 then speaks only `narration_text`.

### H4 L5-912 derives voice ducking from a one-name summary
- Evidence: read `L5-911.summary`, why "the voice profile that sets how far the music bed ducks", required false. L5-911 rule "Write summary as one sentence naming the primary voice." The summary contains a name only. `voiceover_ducking` (light, moderate, strong) depends on `register` and `pace` in `L5-911.items`, so the output cannot be derived as specified. Because the read is optional, a missing voice profile silently gives `""`.
- Fix: read `L5-911.items` with required true. Add the mapping to the rule, for example "pace brisk or register conversational gives strong; pace slow gives light; otherwise moderate", and state that the mapping is the only source of the ducking value.

### H5 L5-913 captions cannot be timed, and the SRT name has no SRT output
- Evidence: the only read is `L5-910.value` (SSML). Rule "Set start and end from timing the narration states, and use null when it states none." The SSML states no absolute time, so every cue `start` and `end` is null, as are chapter `start` values. The field name `video_captions_srt_and_chapters` promises SRT but the schema has no SRT or VTT output. `start` and `end` units (seconds) are not stated.
- Fix: add `L5-908.items` as a required read and assign each cue to its scene's window (using `start_seconds` and `end_seconds` from H1 and the marks from H2). Either rename the field to `video_captions_and_chapters`, or add a required `srt` string with the format `HH:MM:SS,mmm` and cue times in seconds. State the units in the rule.

### H6 L5-914 hard-codes the aspect ratio, invents a CTA, and cannot map scenes
- Evidence: `aspect_ratio` enum is `["9:16"]` and the rule says "set aspect_ratio to 9:16". `L5-907.cutdown_aspect_ratios` (9:16, 1:1, 4:5) is never read (depends_on has only L5-908 and L5-910), so the 1:1 and 4:5 cutdowns that the brief asks for are never produced. Rule "Copy voiceover_excerpt, caption_text and social_cta word for word from the read narration or on-screen text" has no empty case, so when no CTA exists the model writes one. `start_scene_id` and `end_scene_id` need the scene mapping that L5-910 does not provide (H2).
- Fix: add `L5-907.items` as a read (required true). Make `aspect_ratio` an enum of the cutdown ratios, and write "one cutdown per listed ratio". Add "set social_cta to an empty string unless an exact sentence in the read narration or on-screen text is a call to action". Add the scene marks from H2 as a prerequisite.

### H7 L5-904 can draw charts from prose that contains no numbers
- Evidence: L4-904.value is "Part 04 as markdown prose, with its evidence-based cases and data". Rules: "Build charts only from the data points present in the proof data; never estimate, round or add a value." and "If the proof data is empty, return INSUFFICIENT_INPUT and empty items." Prose with no numbers is not empty, so the model may emit a bar, line or donut chart with values or labels drawn from prose, or `data_points` as an empty array. `chart_type` allows bar, line, area and donut with no minimum data count. `annotations` are free strings, so an annotation can state a claim the proof data does not contain.
- Fix: add the rule "Use bar, horizontal_bar, line, area or donut only when at least two numeric values appear verbatim in the proof data; each data_points value must be a verbatim substring, unit included. Otherwise use table or process_diagram only, or return INSUFFICIENT_INPUT with missing `L4-904.value: numeric data points`." Set `data_points` minItems to 2 for the chart types. Change `annotations` items to objects with `label` (equal to a data_points label) and `text` (verbatim from proof data).

### H8 L5-905 forces four roles, including a durability claim, and drops the archetype gate
- Evidence: rule "Write one shot per role, in the order core utility, real-world context, durability proof and close-up craftsmanship." and the fixed `shot_role` enum. The offer (`L3-905.core_offer`) may state no durability, guarantee or physical product, so the durability_proof shot forces a claim that the page does not make. This conflicts with "add no feature, price, guarantee or result they do not state." The spec restricted this column to landing_page_sales and main_service_page (content_types), and the contract dropped that gate: there is no archetype read, so an informational_blog or technical_deep_dive page gets a product gallery. `core_offer` is required true, so a page with no offer stack blocks rather than skips. The field name `pdp_narrative_gallery_prompts` uses an e-commerce product-detail term, and the role reads "product gallery art director", which is an industry framing that rule 10 forbids.
- Fix: add `L1-901.value` as a required read with the rule "Return INSUFFICIENT_INPUT and empty items unless the archetype is landing_page_sales or main_service_page." Make the durability role conditional: "durability_proof only when a value anchor states a durability benefit; otherwise leave shot_role empty and write no durability claim." Rename the field to `offer_gallery_prompts` and the role to "offer gallery art director". Set `core_offer` required to false if the archetype gate is used.

## MEDIUM

### M1 L5-909 can invent lighting, and the start-frame image has no alt text
- Evidence: `L5-901.items` is read with required false. The harness passes "(not provided)" to the model when an optional upstream is INSUFFICIENT, and the column still runs. The model then writes `lighting_continuity` and `continuity_lock` with no source. `start_frame_prompt` describes an image frame, and the item has no `alt_text`.
- Fix: set `L5-901.items` to required true. Add `alt_text` (a plain description of the start frame's visible content) to the item schema and to the rule for accessibility.

### M2 L5-908 has no source-beat link, no scene_id format and drops the SFX cue
- Evidence: `scene_id` has no pattern and no uniqueness rule. No field carries the source beat (`beat_order` or `beat_role`) from L5-907, so the 907 to 908 link is positional only. The spec's `sfx` cue and `framing` are dropped; the spec's minimum of 5 scenes is dropped, so one beat yields one scene. The locked art direction (`L5-901.items`) is not read, so the storyboard `visual` is not tied to the locked tokens; `L1-905.visual_style_seed` is read instead.
- Fix: add `source_beat_order` (integer) and `sfx_cue` (string, may be empty). Add the rule "scene_id is S plus a two-digit order, for example S01; unique within the storyboard." Add `L5-901.items` as an optional read with the rule "visual must reuse the names of the locked tokens".

### M3 L5-907 has an unruled summary, two dead fields and drops the 3-second hook
- Evidence: L5-908 reads `L5-907.summary` (required false), but no L5-907 rule says how to write the summary. `cta_destination` is required and its rule says leave it empty; `target_runtime_sec` is null on every run (H1). Two schema fields are therefore always empty. The spec's "3-second hook" was dropped without a replacement.
- Fix: add the rule "Write summary as one sentence naming the beat count and the main aspect ratio." Remove `cta_destination` or add a read that supplies one. Keep the hook timing as a rule: "The first beat must deliver the hook within 3 seconds when target_seconds is known." (The 3-second value is a design rule, not an asserted fact, so keeping it is correct.)

### M4 L5-912 cues have no scene link and no text for sound
- Evidence: cue objects contain `cue_id`, `kind`, `start_sec`, `end_sec` and `description`, with no `scene_id`, so an SFX cannot be matched to a scene. The spec's SFX timestamp table was per scene. `voiceover_ducking` (light, moderate, strong) has no defined amounts: the spec's dB range was dropped, which is right for an asserted value, but the replacement enum has no mapping. Music and SFX cues have no text, so a deaf viewer gets no sound description.
- Fix: add `scene_id` to each cue. Add `sound_caption` (string; required for sfx and music cues, for example "[door closes]") so captions can carry sound. Define the ducking levels in the rule text as ratios or relative amounts, and state that they are relative.

### M5 L5-901 and L5-902 drop the asset-size floor and leave the aspect list unstated
- Evidence, L5-901: `width`, `height` and the validation rule VAL_IMAGE_500_FLOOR (min 500 px) are dropped with no replacement. The floor is a technical constraint, not an asserted fact, so keeping it is correct. Evidence, L5-902: rule "Write exactly one item per aspect ratio" with no list of ratios; the placement enum (page_header_banner, card_preview, square_social_preview) has no mapping to the ratios. `setting` is required, but the rule "add no ... setting it does not state" forces a setting even when the promise gives none. `asset_id` has no format.
- Fix, L5-901: add the rule "Image sizes are downstream: any image is at least 500 px on its shorter side." Fix, L5-902: "Write exactly three items in this order: 16:9 page_header_banner, 1:1 square_social_preview, 4:5 card_preview." Add "write `none stated` in setting when the promise sets no setting." Give `asset_id` a format, for example `hero-16x9`.

### M6 L5-903 has no source for caption and a string where a token list is needed
- Evidence: `caption` appears in the item schema and in no rule. `style_tokens` is a single string, so "reuse the locked palette, lighting and style tokens" cannot be checked. The spec's minimum of five illustrations is dropped; the count now follows `L3-901.items`, which is fine, but no rule says so.
- Fix: rule "caption is the part heading copied verbatim." Change `style_tokens` to an array of `token_name` values from `L5-901.items`. Add "one item for each entry of L3-901.items; do not add or drop a part."

### M7 L5-904 annotations and values are untyped
- Evidence: `annotations` is an array of free strings (see H7). `data_points.value` is a string with no unit or numeric rule, so "12" and "12 per cent" are both valid.
- Fix: as H7. Add the rule "value copies the proof data exactly, unit included."

### M8 L5-905 linked_benefit is unbound and shot_number is free text
- Evidence: rule "link each shot to one value anchor in linked_benefit or write none". `L3-905.value_anchors` items have `component`, `buyer_benefit` and `source_ref`; the rule does not say which to copy. `shot_number` is a string with no enum.
- Fix: "linked_benefit is the buyer_benefit text of one value anchor, copied verbatim; write an empty string if none." `shot_number` becomes an enum of "1", "2", "3", "4".

### M9 L5-910 SSML contract drops the checks that make it testable
- Evidence: the original spec required a `<break` or pacing cue, a minimum length, pacing (WPM) notes and pronunciation guides, and it had a filler-phrase hard fail (HF_ANTI_AI_SLOP). The contract keeps only a prose "avoid stock filler phrases" line and does not list the allowed SSML elements. `time` has no unit.
- Fix: list the allowed elements (speak, break, mark, emphasis) and the time unit in the rules. Restore the filler-phrase rule as an explicit list of banned phrases so it is testable.

### M10 L5-913 structured-data values are described, not fixed
- Evidence: rule "Set @context and @type to the standard structured-data values for a video object." Two readers can write different values, so the result is untestable.
- Fix: state the values: "@context is https://schema.org and @type is VideoObject." Or make them enums in the schema.

### M11 L5-914 drops the cutdown count and length
- Evidence: the original spec asked for 3 to 5 cutdowns of 30 to 60 seconds. The contract keeps "Create only as many cutdowns as the input supports with distinct material", which has no bound, so the output can be one 5-second clip. Length is a design constraint, not an asserted fact, so keeping it is correct.
- Fix: "Create 1 to 5 cutdowns. When durations are known, each cutdown is 30 to 60 seconds; when any duration is null, duration_seconds is null."

### M12 L5-906 drops the variant count and has no placement mapping
- Evidence: the original spec asked for 5 or more variants; no rule sets a count. `placement` values are not mapped to `aspect_ratio` values. "Use no exaggerated framing" is not testable.
- Fix: "Write 3 to 5 variants." Add the mapping (16:9 to long_form_video_thumbnail, 1:1 to social_square, 4:5 to feed_card, 9:16 to social_vertical). Replace "exaggerated framing" with a listed prohibition.

### M13 L5-901 has an ambiguous negative rule, an over-read tone and a forced palette
- Evidence: "say avoid or exclude and include no text, no logos and no identifiable real people" can be read as "must contain the words no text" or as "must not contain text". The read of `L4-901.value` (the full Part 01 prose) is justified as "the opening tone of the page", but tone comes from `L1-905.brand_voice_and_persona`, which is already read; this is over-reading under rule 9. "Give each palette token a six-digit hex value" with "Derive every palette ... from the style seed" forces hex values even when the seed names no colour.
- Fix: rewrite the negative rule as "negative_prompt begins with Avoid and lists text, logos and identifiable real people." Remove the `L4-901.value` read. Add "if the style seed names no colour, derive the hex values from its wording and state the derivation in directive; never copy a brand colour."

### M14 Timing and count field names and units are inconsistent
- Evidence: `target_runtime_sec` (L5-907), `duration_seconds` (L5-908, L5-909, L5-914), `start_sec` and `end_sec` (L5-912), `start` and `end` (L5-913), `start_scene_id` (L5-914). Units are stated for some and not others.
- Fix: use `_seconds` for every time value, with the rule "number of seconds, or null when unknown". Apply in the same change as H1.

### M15 Accessibility gaps beyond captions
- Evidence: narration is captioned by L5-913, but no column writes an audio description for viewers who cannot see the picture, although L5-908 `visual` could serve. Sound cues have no text (M4). On-screen text from L5-908 is not in any caption. L5-914 `caption_text` is a single string not tied to L5-913 cues in its time range.
- Fix: write L5-908 `visual` as a full sentence usable as an audio description, and say so in its rule. Add the `sound_caption` from M4. In L5-914 read `L5-913.items` and copy the cues that fall in the cutdown's range instead of writing `caption_text` freehand.

## LOW

- L1. L5-901 to L5-906 have no rule for `summary` (L5-907 is in M3). L5-908, L5-909, L5-911, L5-912, L5-913 and L5-914 have one. Add "Write summary as one sentence ..." to each.
- L2. No L5 rule defines `confidence` (spec: "in [0, 1]"). Add "confidence is null unless a read field supports a number" or remove the field.
- L3. L5-911 pace "from the script's sentence length and rhythm" is untestable. Define the measure, for example average words per sentence with thresholds. `prosody_tags` and `tone` are free strings; list allowed tags or drop the field.
- L4. L5-902 `filename_slug` and L5-906 `variant_id` have no format. Add "lowercase letters, digits and hyphens only" to the rule text.
- L5. L5-901, L5-903 and L5-905 repeat `negative_prompt` at top level and per item. Keep one. L5-901 `palette_hex` duplicates the palette tokens with no check that they match; derive it from items or drop it.
- L6. L5-909 drops the 4, 8 and 12 second durations and the fps. These are model settings, not facts, so dropping them is acceptable; state the target duration once in the rule if needed.
- L7. L5-913 drops the thumbnail pairing from the spec. It needs a read of L5-906 and is optional; record the decision.
- L8. Correct drops, listed for the record: the platform names (YouTube, Discover), the provider and engine fields, the accent and locale, the "fear-reversal" and "2026 CRO" wording, and the -14 LUFS and dB amounts. These were asserted values with no input, so dropping them is right. Only the mapping gap in M4 needs fixing.

## Lost capability (spec to contract)

- Asset-size floor and target sizes (L5-901, L5-902): floor kept as a rule in M5; sizes dropped with it.
- Minimum counts: 5 or more thumbnails (L5-906), 5 or more scenes (L5-908), 5 or more illustrations (L5-903, now tied to parts). Only the thumbnail and scene counts need restoring (M12, M2).
- 3-second hook and SFX cue per scene (L5-907, L5-908): see M3 and M2.
- Cutdown count and 30 to 60 second length (L5-914): see M11.
- Pacing, pronunciation and filler hard-fail (L5-910): see M9.
- Loudness and ducking amounts (L5-912): see M4 for the mapping gap.
- Archetype gate for the gallery (L5-905): see H8.

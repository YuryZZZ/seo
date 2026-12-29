# Fixes for contracts/L5.json

Scope: fixes against docs/REVIEW_L5.md. Only contracts/L5.json was edited; this file is the only new file.

Checks after the edits:
- `python3 scripts/validate_contracts.py --spec spec/spec.json --contracts contracts --brief spec/BRIEF_FIELDS.md`: 60 passed, 0 failed (L5: 14 passed).
- `python3 -m unittest discover -s tests`: 190 tests, OK.
- Schema diff against the original: no output property removed, renamed or retyped. Only read changes: L5-901 drops `L4-901.value`; L5-912 reads `L5-911.items` in place of `L5-911.summary`.

Status: fixed = done as the review asks, or an equivalent that meets the same goal; partly = some of it done, the rest needs a spec change or was left on purpose; not fixed = no change.

## Review finding status

| Finding | Status | What changed |
|---|---|---|
| H1 | partly | Duration and timing fields stay null by rule (L5-907 target_runtime_sec, L5-908 duration_seconds, start_seconds, end_seconds); no column derives a time. A real input needs a spec change. |
| H2 | fixed | L5-910 writes a mark named by each scene_id, then the narration, with a break of strength medium between scenes and no time attribute. The review's 0.5s value was an invented duration, so it was not used. |
| H3 | fixed | L5-907 adds narration_text, quoted verbatim from L4-901.value only; L5-908 copies it; L5-910 speaks only narration_text. narration_ref is kept (not renamed) and now names the source field. |
| H4 | fixed | L5-912 reads L5-911.items as required. voiceover_ducking maps from the primary voice's pace: brisk gives strong, slow gives light, otherwise moderate. |
| H5 | partly | Caption scene_id comes from SSML marks; timings_available is false; srt is empty; start and end stay null. Storyboard-timed captions need an L5-908 read (spec change). |
| H6 | partly | aspect_ratio is an enum of 9:16, 1:1 and 4:5. The cutdown ratios reach L5-914 through a new L5-908 pass-through field, so no new read was needed. scene_ids added; social_cta is empty unless a call to action is quoted. A direct L5-907 read needs a spec change. |
| H7 | fixed | Chart types need at least two numeric values in the proof text; otherwise INSUFFICIENT_INPUT when no number exists. Each data point has source_quote and a verbatim value with unit. |
| H8 | partly | Durability shot only when a value anchor states durability; role renamed to offer gallery art director; linked_benefit copied verbatim. Archetype gate and the column name need a spec change. |
| M1 | fixed | L5-901 read is required in L5-909; start-frame alt_text added. |
| M2 | partly | scene_id rule (S plus order), source_beat_order, sfx_cue and alt_text added. The L5-901 tie-in needs a spec change. The five-scene minimum was not restored, since it would force beats the intro may not support. |
| M3 | partly | Summary rule and the 3-second hook rule added. cta_destination kept, always empty, needs a user input. |
| M4 | fixed | Cues carry scene_id and sound_caption; ducking levels are defined as relative only. |
| M5 | fixed | Image size floor rule; three hero items in fixed order; "none stated" setting; asset_id and filename_slug format. |
| M6 | fixed | caption is the heading verbatim; style_tokens lists token_name values. Kept as a string so its type is unchanged. |
| M7 | fixed | Values copied exactly with unit; source_quote per data point. |
| M8 | fixed | linked_benefit copied from buyer_benefit or empty; shot_number is an enum of 1 to 4. |
| M9 | partly | Allowed SSML elements listed; break uses strength; banned phrase list added. WPM and pronunciation guidance need an input. |
| M10 | fixed | @context is https://schema.org and @type is VideoObject. |
| M11 | fixed | 1 to 5 cutdowns, 3 to 5 preferred; 30 to 60 seconds when a duration is known. |
| M12 | fixed | At least five variants, each with a distinct hook_type (spec says 5 or more; the review's 3 to 5 was not used). Placement and aspect mapping added; prohibitions listed. |
| M13 | fixed | Negative rule rewritten; L4-901.value read removed. Hex left empty when the seed names no colour (review suggested deriving it; not done, to avoid inventing a colour). |
| M14 | partly | Units stated in the rules. Field names kept, since output properties cannot be renamed in this version. |
| M15 | partly | alt_text on video items (L5-908, L5-909 start frame, L5-914); visual doubles as audio description; sound_caption added. On-screen text is not in captions and L5-914 is not tied to L5-913 cues (spec change). |
| L1 | fixed | Summary rule on every column (L5-901 to L5-914). |
| L2 | fixed | Confidence rule on every column that has confidence. |
| L3 | partly | Pace defined by sentence length; prosody_tags are still free strings. |
| L4 | fixed | Format rules for asset_id, filename_slug and variant_id. |
| L5 | not fixed | Duplicate negative_prompt and palette_hex left as they are; no output error. |
| L6 | not fixed | Fps and duration model settings still dropped, as the review allows. |
| L7 | not fixed | Thumbnail pairing needs an L5-906 read that L5-913 does not have (spec change). |
| L8 | not fixed | No change needed; drops recorded in the review are correct. |

Counts: 31 findings (8 HIGH, 15 MEDIUM, 8 LOW). Fixed 17, partly 10, not fixed 4.

## Needs a spec change

1. Timing input (H1, M14): allow L5-907 to read a new user input (target runtime, optionally per beat) added to the L1-000 intake. user_input can be read only by L1-000 today. Until then all time values stay null.
2. L5-913 depends_on add L5-908 (H5): storyboard timing and scene windows for caption cues and chapter starts.
3. L5-914 depends_on add L5-913 (M15): cutdown captions tied to the cue windows in range.
4. L5-905 depends_on add L1-901 (H8): archetype gate. Also rename the column from pdp_narrative_gallery_prompts to offer_gallery_prompts in spec/columns_L5.json; no L6 or L7 read names it.
5. L5-908 depends_on add L5-901 (M2): storyboard visuals reuse the locked tokens.
6. L5-907 depends_on add L4-906 (optional): quote closing-part sentences for the final beat.
7. L5-907 cta_destination (M3): a user input for the destination, or remove the field from the spec.
8. L5-913 depends_on add L5-906 (L7), if thumbnail pairing is wanted.
9. Time-unit names (M14): rename target_runtime_sec, duration_seconds, start_sec, end_sec, start and end to _seconds names in the next contract version.
10. Pronunciation and pacing targets (M9): need an input before they can be restored.
11. Policy decision (M2): whether to require a minimum of five beats or scenes.

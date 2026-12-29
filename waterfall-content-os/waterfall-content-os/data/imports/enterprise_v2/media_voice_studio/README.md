# Enterprise Waterfall v2 — Media, Visual, Video & Voiceover Studio Spec (`L5-901`–`L5-914`)

Strict JSON Schema (Draft-07) production specifications and a copy-paste worked example governing **Pack C (Illustrations & Images, `L5-901`–`L5-906`)** and **Pack D (Video, Storyboard, Audio & Voiceover, `L5-907`–`L5-914`)** inside `waterfall-content-os`.

---

## 1. File Inventory

| File | Scope | Covered Fields |
|------|-------|----------------|
| [`image_and_illustration_prompt_schema.json`](./image_and_illustration_prompt_schema.json) | Strict Draft-07 JSON Schema for art direction, hero photography, editorial illustrations, data-viz/infographics, 4-shot CRO PDP narrative galleries, and Discover/YouTube/Meta Andromeda thumbnails. | `L5-901`–`L5-906` |
| [`video_storyboard_and_prompt_schema.json`](./video_storyboard_and_prompt_schema.json) | Strict Draft-07 JSON Schema for video creative brief, shot-by-shot storyboard, continuity-locked AI video motion prompts (`4/8/12s`), SRT captions, YouTube chapters, `VideoObject` JSON-LD, and `9:16` vertical cutdowns. | `L5-907`, `L5-908`, `L5-909`, `L5-913`, `L5-914` |
| [`voiceover_and_audio_studio_schema.json`](./voiceover_and_audio_studio_schema.json) | Strict Draft-07 JSON Schema for SSML voiceover scripts (`<break>`, emphasis, WPM, tone shifts), ElevenLabs/TTS voice casting + A/B variant, and music/SFX mixing (`-14 LUFS`, sidechain ducking). | `L5-910`, `L5-911`, `L5-912` |
| [`worked_example_full_media_voice_pack.json`](./worked_example_full_media_voice_pack.json) | Complete, schema-valid B2B commercial service page production pack (*Commercial Heat Pump HVAC Retrofit in Austin, TX*) populating all 14 fields (`L5-901`–`L5-914`). | `L5-901`–`L5-914` |

---

## 2. How `L5-901`–`L5-914` Chain Together

All 14 Studio fields execute inside **Stage 5 (`L5`)** after upstream Strategy (`L1`–`L3`) and Human Long-Form Prose (`L4-901`–`L4-906`) lock. `L5-901` (`visual_brand_art_direction`) acts as the single visual bible so stills, illustrations, infographics, thumbnails, and AI video shots share identical hex palettes, lens language, lighting temperature, and negative constraints.

```mermaid
flowchart TD
    UP1["L1-901 / L4-901..L4-906 / L3-902 / L3-905"] --> L5901["L5-901 visual_brand_art_direction"]

    L5901 --> L5902["L5-902 hero_image_prompt_pro"]
    L5901 --> L5903["L5-903 editorial_illustration_prompts"]
    L5901 --> L5904["L5-904 infographic_data_viz_spec"]
    L5901 --> L5905["L5-905 pdp_narrative_gallery_prompts"]
    L5901 --> L5906["L5-906 social_thumbnail_variants"]
    L5901 --> L5907["L5-907 video_creative_brief"]

    L5907 --> L5908["L5-908 video_scene_storyboard_json"]
    L5908 --> L5909["L5-909 video_ai_generation_prompts"]
    L5901 --> L5909

    L5908 --> L5910["L5-910 voiceover_full_script_ssml"]
    L5910 --> L5911["L5-911 voice_casting_and_prosody_profile"]
    L5908 --> L5912["L5-912 audio_sound_design_and_music_spec"]
    L5911 --> L5912

    L5910 --> L5913["L5-913 video_captions_srt_and_chapters"]
    L5908 --> L5914["L5-914 shortform_repurpose_cutdowns"]
    L5910 --> L5914
```

### Field-to-Schema & Model Routing Reference

| Field ID | Field Name | Upstream `depends_on` | Schema & Top-Level Section | Model Alias (`Primary` / `Fallback`) | Key Validation & Hard-Fail Rules |
|----------|------------|-----------------------|----------------------------|--------------------------------------|----------------------------------|
| `L5-901` | `visual_brand_art_direction` | `L1-901`, `L4-901` | `image_and_illustration_prompt_schema.json` → `art_direction` | `frontier_reasoning` (`deepseek-v4-pro` / `claude-opus-5-5`) | `VAL_JSON_VALID`, `HF_JSON_SCHEMA_STRICT`, `HF_IMAGE_NEGATIVE_PROMPT` |
| `L5-902` | `hero_image_prompt_pro` | `L5-901`, `L4-901` | `image_and_illustration_prompt_schema.json` → `hero_image` | `media_image_pro` (`wan2.7-image-pro` / `qwen-image-3.0-pro`) | `VAL_JSON_VALID`, `VAL_IMAGE_500_FLOOR`, `HF_IMAGE_NEGATIVE_PROMPT` |
| `L5-903` | `editorial_illustration_prompts` | `L5-901`, `L3-902` | `image_and_illustration_prompt_schema.json` → `editorial_illustrations` | `media_image_pro` (`wan2.7-image-pro` / `qwen-image-3.0-pro`) | `VAL_JSON_VALID`, `VAL_LIST_MIN_5`, `HF_IMAGE_NEGATIVE_PROMPT` |
| `L5-904` | `infographic_data_viz_spec` | `L5-901`, `L4-904` | `image_and_illustration_prompt_schema.json` → `infographics_and_data_viz` | `media_image_pro` (`wan2.7-image-pro` / `qwen-image-3.0-pro`) | `VAL_JSON_VALID`, `HF_IMAGE_NEGATIVE_PROMPT` |
| `L5-905` | `pdp_narrative_gallery_prompts` | `L5-901`, `L3-905` | `image_and_illustration_prompt_schema.json` → `pdp_narrative_gallery` | `media_image_pro` (`wan2.7-image-pro` / `qwen-image-3.0-pro`) | `VAL_JSON_VALID`, `VAL_IMAGE_500_FLOOR`, `HF_IMAGE_NEGATIVE_PROMPT` |
| `L5-906` | `social_thumbnail_variants` | `L5-901`, `L4-906` | `image_and_illustration_prompt_schema.json` → `social_and_discover_thumbnails` | `media_image_pro` (`wan2.7-image-pro` / `qwen-image-3.0-pro`) | `VAL_JSON_VALID`, `VAL_LIST_MIN_5`, `HF_IMAGE_NEGATIVE_PROMPT` |
| `L5-907` | `video_creative_brief` | `L5-901`, `L4-901` | `video_storyboard_and_prompt_schema.json` → `creative_brief` | `frontier_reasoning` (`deepseek-v4-pro` / `claude-opus-5-5`) | `VAL_JSON_VALID`, `HF_JSON_SCHEMA_STRICT` |
| `L5-908` | `video_scene_storyboard_json` | `L5-907`, `L4-906` | `video_storyboard_and_prompt_schema.json` → `scene_storyboard` | `frontier_reasoning` (`deepseek-v4-pro` / `claude-opus-5-5`) | `VAL_JSON_VALID`, `VAL_LIST_MIN_5`, `HF_JSON_SCHEMA_STRICT` |
| `L5-909` | `video_ai_generation_prompts` | `L5-908`, `L5-901` | `video_storyboard_and_prompt_schema.json` → `ai_video_generation_prompts` | `media_video_pro` (`wan3.0-video` / `happyhorse-1.1-t2v`) | `VAL_JSON_VALID`, `VAL_LIST_MIN_5`, `HF_IMAGE_NEGATIVE_PROMPT` |
| `L5-910` | `voiceover_full_script_ssml` | `L5-908` | `voiceover_and_audio_studio_schema.json` → `voiceover_script` | `frontier_writer` (`claude-sonnet-5-5` / `gpt-6-astra`) | `VAL_NON_EMPTY`, `VAL_SSML_VOICE_READY`, `HF_ANTI_AI_SLOP` |
| `L5-911` | `voice_casting_and_prosody_profile` | `L5-910` | `voiceover_and_audio_studio_schema.json` → `voice_casting_profile` | `voice_tts_pro` (`elevenlabs-multilingual-v2` / `qwen-audio-3.1-realtime-plus`) | `VAL_JSON_VALID`, `HF_JSON_SCHEMA_STRICT` |
| `L5-912` | `audio_sound_design_and_music_spec` | `L5-908`, `L5-911` | `voiceover_and_audio_studio_schema.json` → `music_and_sfx_mixing_spec` | `voice_tts_pro` (`elevenlabs-multilingual-v2` / `qwen-audio-3.1-realtime-plus`) | `VAL_JSON_VALID`, `HF_JSON_SCHEMA_STRICT` |
| `L5-913` | `video_captions_srt_and_chapters` | `L5-910` | `video_storyboard_and_prompt_schema.json` → `captions_srt_and_chapters` | `fast_extractor` (`deepseek-v4.1-flash` / `gpt-5.6-luna`) | `VAL_JSON_VALID`, `HF_JSON_SCHEMA_STRICT` |
| `L5-914` | `shortform_repurpose_cutdowns` | `L5-908`, `L5-910` | `video_storyboard_and_prompt_schema.json` → `vertical_cutdowns_9x16` | `frontier_writer` (`claude-sonnet-5-5` / `gpt-6-astra`) | `VAL_JSON_VALID`, `HF_JSON_SCHEMA_STRICT`, `HF_ANTI_AI_SLOP` |

> **Content-Type Note:** `L5-905` (`pdp_narrative_gallery_prompts`) applies to `landing_page_sales` and `main_service_page`; all other 13 fields apply across all 4 enterprise content types (`landing_page_sales`, `main_service_page`, `informational_blog`, `technical_deep_dive`).

---

## 3. Aspect-Ratio & Resolution Matrix

Every generated image MUST exceed the **`500×500px` hard compliance floor** (`VAL_IMAGE_500_FLOOR` / Google Merchant & rich-result eligibility) and target **`1024×1024px` or higher** (`media_image_pro` default).

| Surface / Asset | Aspect Ratio | Hard Floor | Target Production Size | Format | Safe-Zone & Framing Rules |
|-----------------|--------------|------------|------------------------|--------|---------------------------|
| Hero Banner / Google Discover (`L5-902`, `L5-906`) | `16:9` | `≥ 500×500` (Discover `≥ 1200px` wide) | `1920×1080` or `1600×900` | `webp` / `avif` | Reserve left 35% clean negative space for H1/CTA overlays; never bake text into raster. |
| Square PDP / Meta GEM Card (`L5-902`, `L5-905`, `L5-906`) | `1:1` | `≥ 500×500` | `1200×1200` (min `1024×1024`) | `webp` | Keep subject & focal proof inside 10% inset margin for rounded carousel masks. |
| Mobile Portrait Feed / Meta Andromeda (`L5-902`, `L5-905`, `L5-906`) | `4:5` | `≥ 500×500` | `1080×1350` | `webp` | Keep top 15% and bottom 15% clear of feed chrome; anchor primary hook in center 60%. |
| Editorial Illustrations & Data-Viz (`L5-903`, `L5-904`) | `16:9` / `1:1` (Mobile `4:5`) | `≥ 500×500` | `1600×900` / `1200×1200` | `inline_svg` / `webp` / `png` | Render data-viz labels as semantic inline SVG or pair high-DPI raster with WCAG `long_desc_accessible` HTML tables. |
| Primary Explainer / Service VSL (`L5-907`–`L5-909`) | `16:9` | `1280×720` | `1920×1080` (`1080p`) @ `24` or `30` fps | `mp4` (H.264/AV1) | Align scene shots to exact `4s`, `8s`, or `12s` AI video durations (`wan3.0-video` / `happyhorse-1.1-t2v`); lock `continuity_seed`. |
| Vertical Cutdowns — Shorts / Reels / TikTok (`L5-914`) | `9:16` | `720×1280` | `1080×1920` (`30–60s` runtime) | `mp4` | Keep captions between 58%–75% vertical height; avoid top 14%, bottom 24%, and right 96px icon rail. |

---

## 4. Audio, SSML & Loudness Standards (`L5-910`–`L5-912`)

### Mastering & Loudness Targets
- **Integrated Loudness:** **`-14.0 LUFS`** (`±0.5 LU`, strict schema bounds `-14.5` to `-13.5 LUFS`) — compliant with YouTube, Instagram Reels, TikTok, LinkedIn, and web HTML5 players without destructive platform normalization.
- **True Peak Ceiling:** **`≤ -1.0 dBTP`** (prevents inter-sample clipping during AAC/Opus transcoding).
- **Loudness Range (LRA):** **`≤ 6.0–9.0 LU`** so spoken narration remains intelligible on mobile phone speakers.
- **Voiceover Bus Target:** **`-15.0 LUFS`** with an `80–90 Hz` high-pass filter to clear low-end rumble.
- **Music Sidechain Ducking:** **`-18.0 dB` to `-12.0 dB`** (recommended `-15.0 dB` nominal ducking under active speech; `30–50 ms` attack, `220–300 ms` release).
- **Master Stems (`48 kHz / 24-bit WAV`):** Always archive `master_mix_wav`, `vo_dry_wav`, `music_bed_wav`, `sfx_stem_wav`, and `mix_minus_vo_wav` for rapid localization or A/B voiceover swaps.

### SSML & Pacing Guidelines (`VAL_SSML_VOICE_READY`)
- Wrap full script in `<speak>...</speak>` and inject intentional `<break time="200ms"/>`–`<break time="400ms"/>` pauses at clause pivots and visual cuts.
- **Target WPM by Narrative Beat:**
  - `Hook (0–3s)`: `145–155 WPM` (crisp momentum)
  - `Mechanism / Proof Data`: `132–142 WPM` (gives viewers time to absorb charts and kinetic text)
  - `CTA Close`: `130–138 WPM` (authoritative landing with `500–800 ms` tail room)
- Include a `pronunciation_lexicon` (IPA + phonetic respelling + `<sub alias="...">`) for every industry acronym, brand name, and technical unit (`ASHRAE`, `VRF`, `kWh`, `179D`).

### ElevenLabs / TTS Parameter Tuning (`elevenlabs-multilingual-v2`)
- **`stability` (`0.50–0.65`):** High enough to avoid erratic inflection drift on B2B explainers, low enough to preserve human micro-intonation.
- **`similarity_boost` (`0.75–0.85`):** Keeps voice timbre consistent across multi-scene edits and vertical cutdowns.
- **`style` (`0.18–0.35`):** Restrained expressiveness prevents artificial radio-announcer exaggeration.
- **`speaker_boost` (`true`):** Enhances vocal presence and consonant clarity against music beds.
- **A/B Voice Testing:** Always define `ab_voice_variant` with a single controlled variable (e.g., male baritone project engineer vs. female alto energy director) and an explicit primary KPI (`15s_thruplay_rate_and_audit_cta_ctr`).

---

## 5. Negative-Prompt & Anti-Slop Best Practices

Every visual field (`L5-901`–`L5-906`, `L5-909`) enforces **`HF_IMAGE_NEGATIVE_PROMPT`** — prompts MUST include explicit negative constraints (`negative`, `exclude`, `avoid`, or `no text`).

1. **Zero Baked-In Raster Text:** Always specify `no text, no logos, no watermarks, no gibberish digits` in both still and video negative prompts. Render all headlines, callout badges, charts, and lower-thirds in HTML/SVG or NLE motion layers for crisp accessibility and easy localization.
2. **Documentary Realism Over Stock Clichés:** Explicitly exclude `generic stock-photo smiling models staring at camera`, `neon sci-fi holograms`, `cartoony clipart`, and `glossy 3D plastic bevels`.
3. **Anatomy & Hardware Integrity:** Exclude `distorted hands, extra fingers, warped faces` and domain-specific geometry failures (`warped louvers`, `bent coils`, `melted screens`).
4. **AI Video Physics & Temporal Stability (`L5-909`):** Always block `frame flicker, exposure pumping, face drift from continuity seed, morphing blades, snapping cables, camera warp`.
5. **Anti-Clickbait & Anti-Slop (`L5-906`, `L5-910`, `L5-914`):**
   - For Google Discover & Meta Andromeda thumbnails (`L5-906`), set `anti_clickbait_verified: true` with a grounding note; ban fake arrows, red circles, shocked faces, or exaggerated fire/smoke.
   - Strip all banned AI-slop phrases enforced by `HF_ANTI_AI_SLOP` (`delve into`, `in today's fast-paced digital landscape`, `game-changer`, `unlock the power of`, `tapestry`, `nestled`).
   - In `L5-913` (`video_object_json_ld`), emit strictly valid Schema.org `VideoObject` + `Clip` (`hasPart`) markup — never emit retired `FAQPage` or `HowTo` schema (`HF_NO_RETIRED_SCHEMA`).

---

## 6. Automated Validation Quickstart

Verify JSON syntax and Draft-07 schema compliance across all 4 JSON files in one command:

```powershell
python -c "
import json, pathlib
from jsonschema import Draft7Validator

base = pathlib.Path('waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/media_voice_studio')
img_schema = json.loads((base / 'image_and_illustration_prompt_schema.json').read_text(encoding='utf-8'))
vid_schema = json.loads((base / 'video_storyboard_and_prompt_schema.json').read_text(encoding='utf-8'))
vo_schema  = json.loads((base / 'voiceover_and_audio_studio_schema.json').read_text(encoding='utf-8'))
example    = json.loads((base / 'worked_example_full_media_voice_pack.json').read_text(encoding='utf-8'))

for name, s in [('image', img_schema), ('video', vid_schema), ('voice', vo_schema)]:
    Draft7Validator.check_schema(s)
    print(f'{name} schema: VALID Draft-07')

Draft7Validator(img_schema).validate(example['image_and_illustration_pack'])
Draft7Validator(vid_schema).validate(example['video_storyboard_and_prompt_pack'])
Draft7Validator(vo_schema).validate(example['voiceover_and_audio_pack'])
print('worked_example_full_media_voice_pack.json: ALL 3 SECTIONS VALID')
"
```

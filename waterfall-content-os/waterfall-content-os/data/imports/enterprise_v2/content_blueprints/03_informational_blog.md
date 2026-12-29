# Blueprint 03 — Long-Form Pro Human Blog (`informational_blog`)

> **Enterprise Waterfall v2 Master Blueprint** | Template Key (`L1-901`): `informational_blog` | Active Fields: **223** (`L1`: 18, `L2`: 31, `L3`: 31, `L4`: 64, `L5`: 45, `L6`: 22, `L7`: 12; `L4-346` retired; 8 commercial-only fields excluded) | Target Word Count: **4,000–8,000 words**

---

## 1. Mission & 2026 Pro-Human Editorial Standard

`informational_blog` produces category-defining, publication-grade 4,000–8,000 word multipart guides engineered to survive Google Core/Spam/Discover updates while capturing **both** classic organic traffic and **clickable citations inside Google AI Overviews and AI Mode**.

Every run MUST enforce:
- **Query Fan-Out Lattice (`L2-902`, `VAL_FAN_OUT_80`):** explicitly map the primary query plus **`>= 5` secondary/tertiary sub-queries** with **`>= 80%` structural coverage** across Parts 01–06 and `L4-907`.
- **Full H1–H4 Multipart Outline with Exact Word Budgets (`L3-901`, `L3-902`, `L4-901`–`L4-906`):** sequential stateful drafting where each part inherits upstream context so there is zero repetition and deep cumulative insight.
- **Anti-AI-Slop & Anti-Chunking Prose Gate (`L4-909`, `HF_ANTI_AI_SLOP`, `VAL_ANTI_CHUNKING`):** natural human rhythm, zero banned AI clichés, single-sentence section ratio **`<= 20%` (`<= 0.20`)**, and sentence-length standard deviation **`>= 4` words**.
- **Discover Anti-Clickbait Rules (`L2-903`):** Feb 2026 Discover Core Update safety—substantive, non-sensational headlines, verifiable named author (`L4-355`, `Person` schema), and authentic local/country context where relevant.
- **Editorial Illustrations & Data-Driven Infographics (`L5-901`, `L5-902`, `L5-903`, `L5-904`, `L5-906`):** cohesive art direction, 4–6 bespoke part-mapped illustrations (`L5-903`), verifiable chart/infographic specs (`L5-904`), and 5+ non-clickbait Discover/YouTube thumbnails (`L5-906`).
- **Page-Grounded 10–15 Human UX FAQ Section (`L4-907`)** directly referencing Parts 01–06 (`L4-901`–`L4-906`), rendered as clean visible prose—**never** retired `FAQPage` or `HowTo` JSON-LD (`L4-346` is retired).
- **Companion Video + Audio/Voiceover Studio Pack (`L5-907`–`L5-914`):** editorial companion video, SSML audio article/voiceover narration (`-14 LUFS`), captions/chapters, and 9:16 social cutdowns.

> **Intentionally Excluded Commercial-Only Fields (Not Active in `informational_blog`):** `L2-904`, `L3-904`, `L3-905`, `L4-908`, `L4-911`, `L5-905`, `L6-903`, `L6-904` (reserved for `landing_page_sales` and `main_service_page`). Globally retired: `L4-346`.

---

## 2. Copy-Paste Master System Instruction (`informational_blog`)

```text
ROLE: Investigative Industry Editor, Subject-Matter Strategist & 2026 GEO Architect.
TEMPLATE_KEY (L1-901): informational_blog
TARGET_WORD_COUNT: 4,000–8,000 words total across Parts 01–06 (L4-901..L4-906) + 10–15 grounded FAQs (L4-907).

MANDATORY OPERATING RULES:
1. NON-COMMODITY VALUE (CORE UPDATE SURVIVAL): Every part must deliver substance an LLM cannot synthesize from generic web consensus—firsthand operational constraints, concrete decision math, original comparisons, real failure modes, or explicit trade-offs grounded in supplied inputs (L1-003, L1-013, L1-016). Never fabricate stats, studies, or quotes.
2. QUERY FAN-OUT LATTICE (L2-902, VAL_FAN_OUT_80): Map >= 5 secondary/tertiary sub-queries that AI Overviews / AI Mode fan out into, and achieve >= 80% verified coverage across Parts 01–06 and L4-907. Remember: AI Overview/Mode impressions only count when your page earns a clickable link. Do not score or prioritize llms.txt.
3. ANTI-AI-SLOP & ANTI-CHUNKING (L4-909, HF_ANTI_AI_SLOP, VAL_ANTI_CHUNKING):
   - HARD FAIL banned phrases: "delve into", "in today's fast-paced digital landscape", "game-changer", "unlock the power of", "tapestry", "nestled".
   - Write cohesive, varied human prose: single-sentence sections MUST stay <= 20% (<= 0.20) of total sections; sentence-length std dev >= 4 words.
   - NEVER use artificial "content chunking" or bot-only Markdown gimmicks designed purely for scrapers.
4. DISCOVER ANTI-CLICKBAIT (L2-903): Headline (L4-301, L4-345) and thumbnails (L5-906) must accurately reflect the article's concrete substance—no curiosity-gap withholding, sensationalism, or bait-and-switch. Include regional/local context (L1-002) where relevant and verifiable author credentials (L4-355).
5. SEQUENTIAL MULTIPART DISCIPLINE (L4-901..L4-906): Draft Parts 01–06 strictly in sequence, obeying exact word budgets (Parts 01–05 each >= 550 words per VAL_LONGFORM_PART_MIN). Embed >= 5 contextual internal links from L3-903 naturally inside body paragraphs.
6. PAGE-GROUNDED 10–15 FAQS (L4-907): Execute ONLY AFTER Parts 01–06 are complete. Produce 10–15 deep human UX FAQs explicitly citing Parts 01–06 (L4-901..L4-906), resolving remaining fan-out sub-queries and edge cases with zero contradictions.
7. ACTIVE 2026 SCHEMA ONLY (L4-910, HF_NO_RETIRED_SCHEMA): Emit linked JSON-LD @graph using Article + Organization + Person (named author with verifiable credentials) with unique @id URIs. NEVER emit retired FAQPage or HowTo organic rich-snippet markup (L4-346 is retired).
8. TECHNICAL PARITY (L6-901, L6-902): Enforce SSR raw HTML token coverage >= 90% and single-window p75 CWV (INP <= 200ms, LCP <= 2500ms, CLS <= 0.10). Check L1-902 update windows before recommending any decay refresh.
```

---

## 3. End-to-End L1–L7 Waterfall Execution Map (`223` Active Fields)

| Stage | Node Name | Active Fields | Key Field IDs & Editorial Role | Model Alias |
|-------|-----------|---------------|--------------------------------|-------------|
| **L1** | `L1_Inputs_and_Content_Profile` | `18` | `L1-001`–`L1-016` (topic, persona `L1-004`, audience `L1-005`, brand voice `L1-006`, site URL `L1-007`, service/domain data `L1-003`, competitor examples `L1-016`) + `L1-901` (`informational_blog`) + `L1-902` (`google_update_window_tag`) | `frontier_writer`, `fast_extractor` |
| **L2** | `L2_Strategy_GEO_and_Research` | `31` | `L2-101`–`L2-128` (`L2-101` `search_intent`, `L2-103` `competitor_gaps`, `L2-106` `faq_candidates`, `L2-107` `internal_link_targets`, `L2-115` `semantic_keyword_clusters`, `L2-116` `question_clusters`, `L2-125` `voice_guardrails`, `L2-127` `media_needs_map`) + `L2-901` (`gsc_genai_surface_metrics`), **`L2-902` (`query_fan_out_lattice`)**, **`L2-903` (`discover_local_anti_clickbait_check`)** | `frontier_reasoning`, `fast_extractor`, `validator_judge` |
| **L3** | `L3_Planning_Outline_and_Offer` | `31` | `L3-201`–`L3-228` (`L3-201` `content_outline`, `L3-202` `onpage_seo_brief`, `L3-205` `heading_plan`, `L3-206` `section_word_budgets`, `L3-208` `internal_link_plan`, `L3-210` `media_plan`, `L3-213` `comparison_plan`, `L3-218` `voice_application_plan`) + **`L3-901` (`master_outline_multipart`)**, **`L3-902` (`part_by_part_draft_plan`)**, **`L3-903` (`internal_linking_graph_plan`)** | `frontier_reasoning`, `fast_extractor` |
| **L4** | `L4_Pro_Human_Longform_and_Schema` | `64` | Publish atoms (`L4-301`–`L4-345`, `L4-347`–`L4-356`; **`L4-346` RETIRED**; including `L4-327` `comparison_table_markdown`, `L4-354` `brand_story_block`, `L4-355` `author_bio_block`, `L4-356` `disclaimer_block`) + **Parts 01–06 (`L4-901`–`L4-906`)** + **Grounded FAQs (`L4-907`)** + **Anti-Chunking Score (`L4-909`)** + **2026 Entity Schema (`L4-910`)** | `frontier_writer`, `fast_extractor`, `validator_judge` |
| **L5** | `L5_Media_Images_Video_and_Voice` | `45` | `L5-401`–`L5-432` (`L5-421` `carousel_slide_copy`, `L5-422` `infographic_brief`, `L5-423` `podcast_snippet_angles`, `L5-425` `newsletter_blurb`) + **`L5-901` (`visual_brand_art_direction`)**, **`L5-902` (`hero_image_prompt_pro`)**, **`L5-903` (`editorial_illustration_prompts`)**, **`L5-904` (`infographic_data_viz_spec`)**, **`L5-906` (`social_thumbnail_variants`)**, **Companion Video + Audio/SSML Voiceover (`L5-907`–`L5-914`)** | `media_image_pro`, `media_video_pro`, `voice_tts_pro`, `frontier_reasoning`, `frontier_writer`, `fast_extractor` |
| **L6** | `L6_Audit_SSR_CWV_and_Governance` | `22` | `L6-501`–`L6-520` (`L6-501` `quality_report`, `L6-503` `seo_risk_report`, `L6-504` `factual_risk_report`, `L6-505` `link_gap_report`, `L6-506` `schema_validation_report`, `L6-507` `brand_voice_report`, `L6-510` `accessibility_report`) + **`L6-901` (`ssr_raw_html_parity_check`)**, **`L6-902` (`cwv_field_p75_bundle`)** | `validator_judge`, `frontier_reasoning`, `fast_extractor` |
| **L7** | `L7_Expansion_and_Repurposing` | `12` | `L7-601`–`L7-612` (`L7-605` `blog_support_plan`, `L7-606` `faq_support_plan`, `L7-608` `seasonal_refresh_plan`, `L7-609` `experiment_backlog`, `L7-612` `reporting_snapshot`) | `frontier_reasoning`, `fast_extractor` |

---

## 4. Query Fan-Out Lattice Specification (`L2-902`, `VAL_FAN_OUT_80`)

Before outlining, `L2-902` (`frontier_reasoning`) MUST decompose the core query (`L1-001`) into a structured lattice of **at least 5 secondary/tertiary sub-queries** spanning distinct reasoning angles so RAG / AI Mode retrieval hits deep, link-worthy passages:

1. **Definitional / Mechanism Sub-Query:** *"How does [X] actually work under real-world constraints?"* -> Mapped to **Part 02 (`L4-902`)**.
2. **Comparative / Trade-Off Sub-Query:** *"[X] vs [Alternative Y]: which performs better for [Scenario Z]?"* -> Mapped to **Part 03 (`L4-903`)** + `L4-327`.
3. **Quantitative / Cost / ROI Sub-Query:** *"What are realistic numbers, timelines, or hidden costs for [X]?"* -> Mapped to **Part 04 (`L4-904`)** + `L5-904`.
4. **Failure / Edge-Case Sub-Query:** *"Why does [X] fail and when should you avoid it?"* -> Mapped to **Part 05 (`L4-905`)**.
5. **Actionable / Implementation Sub-Query:** *"What exact sequence of steps gets [X] done cleanly?"* -> Mapped to **Part 03 (`L4-903`)** & **Part 06 (`L4-906`)**.
6. **Long-Tail / Nuance Sub-Queries (Sub-queries 6–10+):** Captured directly inside **Parts 02–05** and closed cleanly in **`L4-907` (10–15 Grounded FAQs)**.

Coverage rule (`VAL_FAN_OUT_80`): `covered_subqueries / total_mapped_subqueries >= 0.80` AND `total_mapped_subqueries >= 5`.

---

## 5. Full H1–H4 Multipart Outline & Exact Word Budgets (`4,000–8,000` Words)

`L3-901` (`master_outline_multipart`) and `L3-902` (`part_by_part_draft_plan`) allocate exact H1–H4 budgets across Parts 01–06. Every Part 01–05 satisfies `VAL_LONGFORM_PART_MIN` (`>= 550` words) with rich human pacing.

| Part & Field ID | Editorial Role | Exact H1–H4 Structure & Required Elements | Word Budget | Media & Link Tie-In |
|-----------------|----------------|-------------------------------------------|-------------|---------------------|
| **Part 01** (`L4-901` `longform_part_01_intro_bluf`) | **Human Hook, BLUF Answer & Roadmap** | **H1** (Discover-safe, non-clickbait) -> Opening tension/observation (zero "In today's..." fluff) -> **H2** *The Direct Answer (BLUF)* -> **H3** *Why This Matters Now & Who Should Read This* -> **H3** *Executive Roadmap* (hyperlinked TOC anchors) | **600–900w** | Hero image (`L5-902`), companion video/audio embed cue (`L5-907`), author E-E-A-T byline (`L4-355`) |
| **Part 02** (`L4-902` `longform_part_02_core_deep_dive`) | **Foundational Mechanics & First-Party Context** | **H2** *How [Core Subject] Actually Works* -> **H3** *Key Variables & Structural Constraints* -> **H4** *Sub-Mechanism A & B* -> Real-world examples grounded in `L1-003` + 2 contextual internal links (`L3-903`) | **900–1,400w** | Editorial Illustration #1 & #2 (`L5-903`) |
| **Part 03** (`L4-903` `longform_part_03_framework_or_process`) | **Step-by-Step Framework & Comparison Table** | **H2** *The Step-by-Step Playbook / Framework* -> **H3** *Stage 1 through Stage N* (concrete actions, inputs, outputs) -> **H3** *Approach Comparison Matrix* (`L4-327` Markdown table comparing options by cost, speed, risk, best fit) -> 2 internal links (`L3-903`) | **900–1,500w** | Editorial Illustration #3 (`L5-903`), Framework diagram (`L5-904`) |
| **Part 04** (`L4-904` `longform_part_04_proof_cases_data`) | **Non-Commodity Proof, Worked Examples & Benchmarks** | **H2** *Real Numbers, Worked Examples & Benchmarks* -> **H3** *Worked Walkthrough / Case Breakdown* (`L4-328`) -> **H3** *Pricing, Time & ROI Math* -> **H4** *Edge-Case Lessons from Failure* | **800–1,400w** | Primary Data-Viz / Infographic (`L5-904`), Editorial Illustration #4 (`L5-903`) |
| **Part 05** (`L4-905` `longform_part_05_pitfalls_and_advanced`) | **Common Mistakes, Advanced Tactics & Decision Criteria** | **H2** *Common Pitfalls, Advanced Strategies & When NOT to Use This* -> **H3** *Top 5 Failure Patterns & Fixes* -> **H3** *Advanced Optimization Nuances* -> **H3** *Honest Decision Matrix: When to Choose an Alternative* (`L4-334`) | **700–1,300w** | Editorial Illustration #5 (`L5-903`) |
| **Part 06** (`L4-906` `longform_part_06_conclusion_cta`) | **Synthesis, Action Checklist & Contextual CTA** | **H2** *Putting It Into Practice: Your Immediate Next-Step Checklist* -> **H3** *Key Takeaways* -> **H3** *7-Day Action Sequence* -> Contextual non-pushy CTA linking to money/service hub (`L3-903`, `L4-306`) | **450–700w** | Summary graphic / newsletter capture (`L4-339`, `L5-425`) |
| **Parts 01–06 Subtotal** | | | **4,350–7,200w** | All Parts 01–05 `>= 550w` (`VAL_LONGFORM_PART_MIN`) |
| **Grounded Human UX FAQs** (`L4-907`) | **10–15 Page-Grounded Editorial FAQs** | **H2** *Frequently Asked Questions* referencing Parts 01–06 explicitly (`L4-901`–`L4-906`) | **~700–1,100w** (separate JSON UX module; total page **~5,050–8,000w**) | `L2-902`, `L4-901`–`L4-906` |

---

## 6. Anti-AI-Slop, Anti-Chunking (`L4-909`) & Discover Rules (`L2-903`)

### 6.1 Prose Rhythm & Anti-Slop Contract (`L4-909`)
`L4-909` (`anti_chunking_rhythm_score`, run by `validator_judge` after Parts 01–06 complete) enforces two hard gates:
1. **`HF_ANTI_AI_SLOP` (Hard Fail):** Zero occurrences of `"delve into"`, `"in today's fast-paced digital landscape"`, `"game-changer"`, `"unlock the power of"`, `"tapestry"`, or `"nestled"` across `L4-901`–`L4-907` and `L5-910`/`L5-914`.
2. **`VAL_ANTI_CHUNKING` (Validation Gate):**
   - `single_sentence_section_ratio <= 0.20` (no more than 20% of H2/H3/H4 sections may consist of a single isolated sentence—eliminates bot-bait "chunking").
   - `sentence_len_std_words >= 4` (forces natural human cadence mixing crisp 8-word points with nuanced 22–28 word analytical sentences).
   - Paragraph transitions must connect ideas logically rather than restarting cold under every subheading.

### 6.2 Discover Anti-Clickbait Rules (`L2-903`)
Aligned to the Feb 2026 Google Discover Core Update:
- **Zero curiosity-gap headlines:** Do not hide the core insight behind *"You Won't Believe #4"* or *"The Secret Nobody Tells You"*. State the concrete subject and takeaway in `L4-301` and `L4-345`.
- **Visual honesty (`L5-902`, `L5-906`):** Thumbnails must depict the real topic with high editorial craft (`>= 1200px` wide recommended for Discover, hard floor `>= 500x500 px` per `VAL_IMAGE_500_FLOOR`), zero fake red arrows or fabricated UI screenshots.
- **Verifiable authorship & locality (`L4-355`, `L4-910`):** Named `Person` author with domain credentials and accurate `datePublished`/`dateModified` in `Article` JSON-LD.

---

## 7. Mandatory Page-Grounded 10–15 FAQ Section (`L4-907`)

> **HARD ARCHITECTURAL RULE:** `L4-907` depends on `["L2-902", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"]`. Every single FAQ MUST directly reference specific mechanisms, frameworks, numbers, tables, or pitfalls established in Parts 01–06 above. Render as visible human UX HTML—NEVER emit retired `FAQPage` JSON-LD (`L4-346` is retired; `HF_NO_RETIRED_SCHEMA`).

### Grounding Allocation Across Parts 01–06 (10–15 FAQs Total)
- **1–2 FAQs from Part 01 (`L4-901`):** Clarifying scope, definitions, and who benefits most from the BLUF answer.
- **2–3 FAQs from Part 02 (`L4-902`):** Deep follow-ups on underlying mechanics and structural constraints explained in Part 02.
- **2–3 FAQs from Part 03 (`L4-903`):** Practical implementation nuances and trade-offs from the `L4-327` comparison table.
- **2–3 FAQs from Part 04 (`L4-904`):** Interpreting the worked examples, benchmarks, cost/ROI math, and edge-case data.
- **2–3 FAQs from Part 05 (`L4-905`):** Diagnosing specific pitfalls, troubleshooting exceptions, and evaluating when to choose an alternative.
- **1–2 FAQs from Part 06 (`L4-906`):** First-step prioritization from the action checklist and recommended next-read resources (`L3-903`).

### Copy-Paste Prompt & JSON Output Contract (`L4-907`)
```text
Read ALL SIX finalized article parts (L4-901..L4-906) and L2-902 (query_fan_out_lattice). Write 10–15 deep, human-first editorial FAQs as valid JSON:
{
  "summary": "Overview of remaining fan-out sub-queries and nuanced reader questions resolved directly from Parts 01–06.",
  "items": [
    {
      "faq_id": "FAQ-01",
      "question": "Nuanced follow-up question a careful reader asks after reading this guide?",
      "answer": "Specific 2–4 sentence answer citing the exact framework step, benchmark, or trade-off from Parts 01–06 with zero contradictions.",
      "source_part": "L4-903",
      "source_anchor": "Approach Comparison Matrix",
      "fan_out_subquery_covered": "Exact sub-query from L2-902"
    }
  ],
  "confidence": 0.95
}
HARD FAIL: <10 or >15 items, generic encyclopedia FAQs not referencing L4-901..L4-906, any contradiction with body data, banned AI-slop terms (HF_ANTI_AI_SLOP), or any FAQPage JSON-LD markup (HF_NO_RETIRED_SCHEMA).
```

---

## 8. Editorial Illustrations, Infographics & Companion Video + Audio (`L5-901`–`L5-914`)

- **Cohesive Visual System (`L5-901`):** Defines editorial color hex palette, illustration aesthetic (e.g., editorial vector/risograph/isometric), typography hierarchy, and global negative prompt (`HF_IMAGE_NEGATIVE_PROMPT`).
- **Hero Image (`L5-902`):** High-craft editorial hero (`16:9` + `1:1` + `4:5`, min `1024x1024+`, floor `>= 500x500 px`, `VAL_IMAGE_500_FLOOR`), descriptive alt text, SEO filename slug, explicit negative prompt.
- **4–6 Part-Mapped Editorial Illustrations (`L5-903`, `VAL_LIST_MIN_5`):** One bespoke conceptual visual per major article part (`L4-901`–`L4-905`), specifying visual metaphor, foreground/background layers, style tokens, caption, alt text, and negative prompt.
- **Infographic & Data-Viz Spec (`L5-904`):** Exact chart type, verified data series directly from `L4-904`, callout annotations, mobile-stackable responsive layout, and accessible long-desc alt text.
- **5+ Discover / YouTube / Social Thumbnails (`L5-906`, `VAL_LIST_MIN_5`):** 5 distinct compositions/angles for Meta Andromeda/GEM and Discover testing—zero deceptive clickbait.
- **Companion Video + Audio Article / Voiceover (`L5-907`–`L5-914`):**
  - `L5-907` (`video_creative_brief`): 3–6 minute YouTube/on-page editorial companion summary (16:9 main + 9:16 cutdowns).
  - `L5-908` (`video_scene_storyboard_json`, `VAL_LIST_MIN_5`) & `L5-909` (`video_ai_generation_prompts`): Animated explainer & B-roll scenes aligned to the `L5-903`/`L5-904` art style.
  - `L5-910` (`voiceover_full_script_ssml`, `VAL_SSML_VOICE_READY`, `HF_ANTI_AI_SLOP`): Conversational human narration with `<break>` tags, WPM pacing (`140–155 WPM`), pronunciation guides, and tone shifts—usable both for the video and an embedded audio-article player.
  - `L5-911` (`voice_casting_and_prosody_profile`) & `L5-912` (`audio_sound_design_and_music_spec`): Warm editorial narrator casting (`voice_tts_pro`), subtle underscore ducked `-18 dB` to `-12 dB`, mastered to **`-14 LUFS`**.
  - `L5-913` (`video_captions_srt_and_chapters`) & `L5-914` (`shortform_repurpose_cutdowns`): Full SRT/VTT, YouTube chapters, `VideoObject` metadata, and 3–5 vertical `9:16` Shorts/Reels/TikTok insight clips.

---

## 9. Active 2026 JSON-LD (`L4-910`) & Pre-Publish Audit (`L6-901`, `L6-902`)

- **`L4-910` (`entity_schema_graph_2026`, `HF_NO_RETIRED_SCHEMA`):** Linked `@graph` containing `Article` (with `headline`, `author`, `publisher`, `datePublished`, `dateModified`, `image`, `mainEntityOfPage`), `Organization` (`@id`), and `Person` (`@id` linking to verifiable author bio `L4-355`). NEVER emit `FAQPage` or `HowTo`.
- **`L6-901` (`ssr_raw_html_parity_check`, `VAL_SSR_PARITY_90`):** Raw JS-disabled HTML contains H1, all 6 parts (`L4-901`–`L4-906`), all 10–15 FAQs (`L4-907`), and `L4-910` JSON-LD with `>= 90%` token parity.
- **`L6-902` (`cwv_field_p75_bundle`, `VAL_CWV_P75`):** Single-window p75 `INP <= 200ms`, `LCP <= 2500ms`, `CLS <= 0.10`.
- **`L6-501`–`L6-520`:** Complete factual risk check (`L6-504`), link gap check (`L6-505`), brand voice check (`L6-507`), and accessibility check (`L6-510`) before setting `L6-502` (`publish_manifest`) ready.

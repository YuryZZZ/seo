# Enterprise Waterfall v2 — Content-Type Master Blueprints (`L1`–`L7`)

Production-grade prompt engineering and execution blueprints for the 4 canonical Enterprise Waterfall v2 archetypes defined in [content_type_templates_v2.json](../content_type_templates_v2.json), wired strictly to verified field IDs from [field_library_v2.json](../field_library_v2.json) (`232` total / `231` active / `1` retired `L4-346`), validation rules from [validation_rules_registry_v2.json](../validation_rules_registry_v2.json) (`27` rules: `18` Enterprise v2 + `9` legacy v1), and centralized role routing from [model_routing_config_v2.json](../model_routing_config_v2.json).

---

## 1. Blueprint Directory Index

| # | Blueprint File | Template Key (`L1-901`) | Target Word Count | Active Fields (`L1`..`L7`) | Primary Focus |
|---|----------------|-------------------------|-------------------|----------------------------|---------------|
| **01** | [01_landing_page_sales.md](01_landing_page_sales.md) | `landing_page_sales` | `2,500–4,500` | **231** (`18 / 32 / 33 / 66 / 46 / 24 / 12`) | 3-second hero (`L3-904`), offer stack (`L3-905`), CTA microcopy (`L4-908`), 4-shot gallery (`L5-905`), VSL + voice (`L5-907`–`L5-914`), agentic feed (`L4-911`), device CRO (`L2-904`), Web Pixel (`L6-903`), PMax (`L6-904`), 10–15 grounded FAQs (`L4-907`) |
| **02** | [02_main_service_page.md](02_main_service_page.md) | `main_service_page` | `3,000–5,500` | **231** (`18 / 32 / 33 / 66 / 46 / 24 / 12`) | Local/entity SEO (`L1-002`, `L3-222`, `L4-314`), E-E-A-T proof (`L4-311`, `L4-328`, `L4-355`), hub-and-spoke linking (`L3-903`), process + pricing transparency (`L4-310`, `L4-312`, `L4-335`), explainer video + voice (`L5-907`–`L5-914`), `LocalBusiness`/`Organization`/`Person` JSON-LD (`L4-910`), 10–15 grounded FAQs (`L4-907`) |
| **03** | [03_informational_blog.md](03_informational_blog.md) | `informational_blog` | `4,000–8,000` | **223** (`18 / 31 / 31 / 64 / 45 / 22 / 12`) | Query fan-out `>= 5` sub-queries (`L2-902`), H1–H4 multipart Parts 01–06 (`L3-901`, `L3-902`, `L4-901`–`L4-906`), anti-AI-slop & anti-chunking `<= 20%` (`L4-909`), Discover anti-clickbait (`L2-903`), editorial illustrations & infographics (`L5-903`, `L5-904`), companion video + audio (`L5-907`–`L5-914`), 10–15 grounded FAQs (`L4-907`) |
| **04** | [04_technical_deep_dive.md](04_technical_deep_dive.md) | `technical_deep_dive` | `3,500–7,000` | **223** (`18 / 31 / 31 / 64 / 45 / 22 / 12`) | Architecture diagrams (`L5-903`, `L5-904`), verified code/config blocks (`L4-332`, `L4-903`), SSR raw-HTML parity `>= 90%` (`L6-901`), CWV p75 `INP <= 200ms` (`L6-902`), troubleshooting matrix (`L4-905`), walkthrough video + voice (`L5-907`–`L5-914`), 10–15 grounded FAQs (`L4-907`) |

> **Retired Field Notice:** `L4-346` (`faq_schema_source`, `is_active: false`) is permanently retired across ALL 4 templates because Google retired organic `FAQPage` rich results. It is replaced by `L4-907` (`faq_human_ux_section`, visible human UX FAQs) + `L4-910` (`entity_schema_graph_2026`, active 2026 JSON-LD types only).

---

## 2. Complete `L1`–`L7` Field Matrix Across All 4 Blueprints

### 2.1 Shared Core & Enterprise v2 Fields (`223` Fields Active in ALL 4 Blueprints)

| Level | Stage Node (`thin_7stage_orchestrator_spec.json`) | Shared Field ID Ranges (`223` Active) | Key Enterprise v2 Fields (Shared) |
|-------|---------------------------------------------------|---------------------------------------|-----------------------------------|
| **L1** | `L1_Inputs_and_Content_Profile` | `L1-001`–`L1-016`, `L1-901`, `L1-902` (`18`) | `L1-901` (`content_type_profile`), `L1-902` (`google_update_window_tag`) |
| **L2** | `L2_Strategy_GEO_and_Research` | `L2-101`–`L2-128`, `L2-901`–`L2-903` (`31`) | `L2-901` (`gsc_genai_surface_metrics`), `L2-902` (`query_fan_out_lattice`), `L2-903` (`discover_local_anti_clickbait_check`) |
| **L3** | `L3_Planning_Outline_and_Offer` | `L3-201`–`L3-228`, `L3-901`–`L3-903` (`31`) | `L3-901` (`master_outline_multipart`), `L3-902` (`part_by_part_draft_plan`), `L3-903` (`internal_linking_graph_plan`) |
| **L4** | `L4_Pro_Human_Longform_and_Schema` | `L4-301`–`L4-345`, `L4-347`–`L4-356`, `L4-901`–`L4-907`, `L4-909`, `L4-910` (`64`; `L4-346` retired) | `L4-901`–`L4-906` (`longform_part_01`..`06`), **`L4-907` (`faq_human_ux_section`)**, `L4-909` (`anti_chunking_rhythm_score`), `L4-910` (`entity_schema_graph_2026`) |
| **L5** | `L5_Media_Images_Video_and_Voice` | `L5-401`–`L5-432`, `L5-901`–`L5-904`, `L5-906`–`L5-914` (`45`) | `L5-901` (`visual_brand_art_direction`), `L5-902` (`hero_image_prompt_pro`), `L5-903` (`editorial_illustration_prompts`), `L5-904` (`infographic_data_viz_spec`), `L5-906` (`social_thumbnail_variants`), `L5-907`–`L5-914` (Video + SSML Voiceover + Audio + Captions + Cutdowns) |
| **L6** | `L6_Audit_SSR_CWV_and_Governance` | `L6-501`–`L6-520`, `L6-901`, `L6-902` (`22`) | `L6-901` (`ssr_raw_html_parity_check`), `L6-902` (`cwv_field_p75_bundle`) |
| **L7** | `L7_Expansion_and_Repurposing` | `L7-601`–`L7-612` (`12`) | `L7-601`–`L7-612` (variant packs, cluster/support plans, `L7-608` refresh plan, `L7-609` experiment backlog, `L7-612` reporting) |

### 2.2 Commercial-Only Extension Fields (`+8` Fields Active ONLY in `01_landing_page_sales` & `02_main_service_page`)

| Field ID | Field Name | Level | Role in Commercial Blueprints (`01` & `02`) | Model Alias |
|----------|------------|-------|--------------------------------------------|-------------|
| `L2-904` | `device_segmented_cro_baseline` | L2 | Separate Mobile (`2.0%–2.5%`), Desktop (`4.5%–5.0%`), and Shopify top-20% (`2.9%–4.1%+`) CVR benchmarks | `fast_extractor` |
| `L3-904` | `three_second_confidence_hero` | L3 | Above-the-fold clarity, trust proof, primary CTA, and objection-removing sub-label | `frontier_writer` |
| `L3-905` | `conversion_offer_stack` | L3 | Core deliverable, value anchors, risk-reversal guarantee, timeline promise, pricing framing, CTA ladder | `frontier_writer` |
| `L4-908` | `objection_snapping_microcopy` | L4 | 8–18 word risk-reversal/fit/shipping/guarantee microcopy placed immediately next to every primary CTA | `frontier_writer` |
| `L4-911` | `agentic_commerce_feed_attrs` | L4 | Merchant Center / UCP / Shopify Catalog / Stripe ACP conversational attributes, `handling_cutoff_time`, loyalty labels, `500x500+` image floor | `fast_extractor` |
| `L5-905` | `pdp_narrative_gallery_prompts` | L5 | 4-shot narrative CRO gallery: (1) core utility, (2) scale/context, (3) durability/fear proof, (4) close-up craftsmanship/specs | `media_image_pro` |
| `L6-903` | `shopify_web_pixel_audit` | L6 | Single-fire Web Pixel / Checkout extensibility purchase tracking audit (`< 2%` variance, `HF_TRACKING_VARIANCE`) | `validator_judge` |
| `L6-904` | `pmax_governance_config` | L6 | PMax `GENERATE_IMAGE_EXTRACTION` (`OPTED_OUT` audit), 1P customer exclusions, `High`/`Low` priority, AI Max negatives | `fast_extractor` |

---

## 3. Universal Invariant: Page-Grounded 10–15 FAQ Section (`L4-907`)

**Every page across ALL 4 content types MUST include 10–15 deep, human-first FAQs (`L4-907` `faq_human_ux_section`) directly grounded in Parts 01–06 (`L4-901`–`L4-906`) above:**
- **DAG Lock:** `L4-907.depends_on = ["L2-902", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"]`.
- **Zero Generic Filler:** Every FAQ item must cite the exact `source_part` (`L4-901`..`L4-906`) and `source_anchor` from the body copy written above, with zero contradictions in prices, metrics, timelines, configs, or policies.
- **Validation & Hard-Fail Rules:** `VAL_JSON_VALID`, `VAL_LIST_MIN_5`, `VAL_FACT_JUDGE` (`min_score >= 0.85`), `HF_JSON_SCHEMA_STRICT`, `HF_ANTI_AI_SLOP`.
- **Schema Boundary:** Render as visible UX HTML/Markdown only. NEVER emit retired `"@type": "FAQPage"` or `"@type": "HowTo"` JSON-LD (`HF_NO_RETIRED_SCHEMA`; `L4-346` retired).

---

## 4. Model Routing Alias & Execution Telemetry Quick Reference (`model_routing_config_v2.json`)

Every active node (`231/231`) in `field_library_v2.json` carries its own explicit `system_instruction`, `dynamic_prompt`, `execution_config.thinking` (`enabled`, `budget_tokens`, `reasoning_effort`), and `execution_config.langfuse` (`enabled`, `trace_name`, `observation_type`, `tags`, `score_on_validation`).

| Alias | Primary Model | Fallback Model | Thinking Default | Purpose |
|-------|---------------|----------------|------------------|---------|
| `frontier_reasoning` | `deepseek-v4-pro` | `claude-opus-5-5` | `high` (`8192` tok) | Strategy, dependency planning, query fan-out (`L2-902`), outlines (`L3-901`), storyboards (`L5-908`), QA audits |
| `frontier_writer` | `claude-sonnet-5-5` | `gpt-6-astra` | `medium` (`4096` tok) | Long-form pro human prose (`L4-901`–`L4-906`), FAQs (`L4-907`), hero/offer/microcopy (`L3-904`, `L3-905`, `L4-908`), SSML scripts (`L5-910`) |
| `fast_extractor` | `deepseek-v4.1-flash` | `gpt-5.6-luna` | `off` (`low`, `0`) | Inputs (`L1-901`, `L1-902`), internal links (`L3-903`), 2026 JSON-LD (`L4-910`), feed attrs (`L4-911`), captions (`L5-913`), PMax config (`L6-904`) |
| `media_image_pro` | `wan2.7-image-pro` | `qwen-image-3.0-pro` | `off` (`none`, `0`) | Hero images (`L5-902`), illustrations (`L5-903`), infographics (`L5-904`), PDP galleries (`L5-905`), thumbnails (`L5-906`); floor `500x500`, target `1024x1024+` |
| `media_video_pro` | `wan3.0-video` | `happyhorse-1.1-t2v` | `off` (`none`, `0`) | Per-scene AI video generation prompts (`L5-909`, `1080p` default) |
| `voice_tts_pro` | `elevenlabs-multilingual-v2` | `qwen-audio-3.1-realtime-plus` | `off` (`none`, `0`) | Voice casting (`L5-911`) & audio/music mix (`L5-912`, `-14 LUFS` target) |
| `validator_judge` | `deepseek-v4.1-flash` | `claude-sonnet-5-5` | `medium` (`2048` tok) | Discover check (`L2-903`), rhythm/anti-chunking (`L4-909`), SSR parity (`L6-901`), CWV p75 (`L6-902`), Web Pixel audit (`L6-903`) |

---

## 5. Copy-Paste Universal 2026 System Instruction Block (All 4 Archetypes)

Prepend this universal guardrail block before any blueprint-specific prompt (aligned to `docs/industry_updates_2025_2026/08_ready_to_use_checklists_and_prompts.md` and `validation_rules_registry_v2.json`):

```text
ENTERPRISE WATERFALL v2 — MANDATORY 2026 OPERATING RULES:
1. GEO = CORE SEO + QUERY FAN-OUT (L2-902, VAL_FAN_OUT_80): AI Overviews & AI Mode retrieve from Google's core index via RAG + query fan-out. Cover >= 5 sub-queries with >= 80% verified coverage. Impressions require a clickable link. Never prioritize or score llms.txt.
2. ANTI-SLOP & PROSE RHYTHM (L4-909, HF_ANTI_AI_SLOP, VAL_ANTI_CHUNKING): Deliver non-commodity firsthand value. Zero banned AI clichés ("delve into", "in today's fast-paced digital landscape", "game-changer", "unlock the power of", "tapestry", "nestled"). Keep single-sentence sections <= 20% and sentence-length std dev >= 4 words. No bot-only chunking gimmicks.
3. DISCOVER & UPDATE SAFETY (L1-902, L2-903): Zero clickbait headlines; verifiable named author (Person schema); always tag Dec 2025–Dec 2026 Google Core/Spam/Discover rollout windows before diagnosing drops or triggering rewrites.
4. PAGE-GROUNDED 10–15 FAQS ON EVERY PAGE (L4-907): Always generate 10–15 human UX FAQs AFTER Parts 01–06 (L4-901..L4-906) are complete, citing exact parts/details with zero contradictions.
5. ACTIVE 2026 JSON-LD ONLY (L4-910, HF_NO_RETIRED_SCHEMA): Emit linked @graph using ONLY Organization, Person, Product, Article, LocalBusiness, or Event with unique @id values. NEVER emit retired FAQPage or HowTo organic rich-snippet markup (L4-346 is retired).
6. TECHNICAL & MEDIA FLOORS (L5-901..L5-914, L6-901, L6-902): Enforce SSR raw-HTML token parity >= 90% (VAL_SSR_PARITY_90), single-window p75 INP <= 200ms / LCP <= 2500ms / CLS <= 0.10 (VAL_CWV_P75), image floor >= 500x500 px (VAL_IMAGE_500_FLOOR) with explicit negative prompts (HF_IMAGE_NEGATIVE_PROMPT), SSML voice markers (VAL_SSML_VOICE_READY), and -14 LUFS loudness.
7. COMMERCIAL PAGES ONLY (01 & 02 — L2-904, L3-904, L3-905, L4-908, L4-911, L5-905, L6-903, L6-904): Enforce 3-second confidence hero, offer stack, objection-snapping microcopy next to every CTA, 4-shot narrative gallery, agentic commerce feed attributes, separate mobile/desktop CRO benchmarks, Shopify Web Pixel variance < 2% (HF_TRACKING_VARIANCE), and PMax GENERATE_IMAGE_EXTRACTION OPTED_OUT governance.
```

---

## 6. Validation & Hard-Fail Rules Reference (`27` Rules in `validation_rules_registry_v2.json`)

- **Enterprise v2 Hard-Fail Rules (`severity: "hard_fail"`, 6):** `HF_NO_EMPTY_OUTPUT`, `HF_JSON_SCHEMA_STRICT`, `HF_ANTI_AI_SLOP`, `HF_NO_RETIRED_SCHEMA`, `HF_IMAGE_NEGATIVE_PROMPT`, `HF_TRACKING_VARIANCE`.
- **Enterprise v2 Error Validation Rules (`severity: "error"`, 12):** `VAL_NON_EMPTY`, `VAL_JSON_VALID`, `VAL_LIST_MIN_1`, `VAL_LIST_MIN_5`, `VAL_LONGFORM_PART_MIN`, `VAL_ANTI_CHUNKING`, `VAL_FAN_OUT_80`, `VAL_IMAGE_500_FLOOR`, `VAL_SSML_VOICE_READY`, `VAL_SSR_PARITY_90`, `VAL_CWV_P75`, `VAL_FACT_JUDGE`.
- **Legacy v1 Compatibility Rules (9):** `val_json`, `val_list_min_3`, `val_non_empty`, `val_html_valid`, `val_intent_enum`, `val_max_chars_60`, `val_max_chars_160`, `val_min_3000`, `val_slug_pattern`.

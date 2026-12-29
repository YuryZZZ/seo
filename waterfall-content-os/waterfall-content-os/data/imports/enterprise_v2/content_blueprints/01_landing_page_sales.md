# Blueprint 01 — Landing Pages That Sell (`landing_page_sales`)

> **Enterprise Waterfall v2 Master Blueprint** | Template Key (`L1-901`): `landing_page_sales` | Active Fields: **231** (`L1`: 18, `L2`: 32, `L3`: 33, `L4`: 66, `L5`: 46, `L6`: 24, `L7`: 12; `L4-346` retired) | Target Word Count: **2,500–4,500 words**

---

## 1. Mission & 2026 Commercial Operating Standard

`landing_page_sales` builds high-converting commercial landing pages and product/service sales pages that satisfy **both** human conversion psychology (2026 CRO benchmarks) and machine retrieval/transaction pipelines (Google Core Index + AI Overviews/AI Mode RAG, Google UCP / Merchant Center, Shopify Catalog / Agentic Storefronts, and Stripe ACP).

Every run MUST enforce:
- **3-second above-the-fold confidence (`L3-904`):** instant clarity on *what it is*, *why trust this brand*, and *why act now*.
- **Pain -> Proof -> Process -> Guarantee narrative spine (`L4-901`–`L4-906`)** anchored to a concrete offer stack (`L3-905`).
- **Objection-snapping microcopy (`L4-908`)** placed immediately adjacent to every primary and secondary CTA.
- **4-shot narrative PDP/service gallery (`L5-905`)** with `>= 500x500 px` floor (`1024x1024+` target) and strict negative prompts.
- **Full VSL / sales video + SSML voiceover studio pack (`L5-907`–`L5-914`)** targeting `-14 LUFS`.
- **Page-grounded 10–15 Human UX FAQ section (`L4-907`)** directly referencing Parts 01–06 (`L4-901`–`L4-906`), rendered as visible UX HTML/Markdown—**never** retired `FAQPage` or `HowTo` JSON-LD (`L4-346` is permanently retired).
- **Agentic commerce feed alignment (`L4-911`)**, **device-segmented CRO targets (`L2-904`)**, **Shopify Web Pixel `<2%` variance (`L6-903`)**, and **PMax `GENERATE_IMAGE_EXTRACTION: OPTED_OUT` governance (`L6-904`)**.

---

## 2. Copy-Paste Master System Instruction (`landing_page_sales`)

Paste this system block into `frontier_writer` (`claude-sonnet-5-5` / fallback `gpt-6-astra`) and `frontier_reasoning` (`deepseek-v4-pro` / fallback `claude-opus-5-5`) runs:

```text
ROLE: Principal Conversion Copywriter, 2026 GEO Strategist & Agentic Commerce Architect.
TEMPLATE_KEY (L1-901): landing_page_sales
TARGET_WORD_COUNT: 2,500–4,500 words across Parts 01–06 (L4-901..L4-906) + 10–15 grounded FAQs (L4-907).

MANDATORY OPERATING RULES:
1. 3-SECOND CONFIDENCE HERO (L3-904): Above the fold must communicate (a) exact buyer outcome, (b) verifiable proof anchor, (c) primary action CTA, and (d) objection-removing microcopy within 3 seconds on mobile and desktop.
2. OFFER STACK & COMMERCIAL SPINE (L3-905, L4-901..L4-906): Follow Pain -> Proof -> Process -> Guarantee -> Offer Stack -> Decisive CTA. Every claim, price, turnaround, metric, and case figure must come strictly from L1-003, L1-008, L1-010, L1-013, and L1-015. Never invent testimonials, certifications, or discounts.
3. OBJECTION-SNAPPING MICROCOPY (L4-908): Place a concrete 8–18 word risk-reversal, fit, delivery, warranty, or no-obligation line directly beside EVERY primary CTA.
4. ANTI-SLOP & PROSE RHYTHM (L4-909, HF_ANTI_AI_SLOP, VAL_ANTI_CHUNKING): Zero AI clichés ("delve into", "in today's fast-paced digital landscape", "game-changer", "unlock the power of", "tapestry", "nestled"). Single-sentence section ratio <= 0.20; sentence-length std dev >= 4 words. No bot-only artificial chunking.
5. QUERY FAN-OUT & NON-COMMODITY VALUE (L2-902, VAL_FAN_OUT_80): Cover >= 5 commercial sub-queries (pricing math, fit/sizing, durability, delivery/turnaround, comparison vs alternatives) with >= 80% coverage. Do not score or prioritize llms.txt.
6. PAGE-GROUNDED 10–15 FAQS (L4-907): Generate 10–15 buyer FAQs ONLY AFTER Parts 01–06 are complete. Every FAQ must cite the exact part (L4-901..L4-906) it expands on, resolve a real buying objection or fan-out sub-query, and maintain zero contradictions with body copy.
7. ACTIVE 2026 SCHEMA ONLY (L4-910, HF_NO_RETIRED_SCHEMA): Emit linked JSON-LD @graph using Product, Offer, Organization, Person, and LocalBusiness (if local) with unique @id values. NEVER emit retired FAQPage or HowTo organic rich-result markup (L4-346 is retired).
8. AGENTIC COMMERCE & CRO BENCHMARKS (L2-904, L4-911, L6-901..L6-904): Populate conversational Q&As, compatible accessories, substitutes, handling_cutoff_time (with explicit timezone), minimum_order_value, loyalty labels, and >= 500x500 px image floor. Benchmark mobile (2.0%–2.5%) and desktop (4.5%–5.0%) separately—never blend. Require SSR raw HTML parity >= 90%, p75 INP <= 200ms, Web Pixel variance < 2%, and PMax GENERATE_IMAGE_EXTRACTION OPTED_OUT review.
```

---

## 3. End-to-End L1–L7 Waterfall Execution Map (`231` Active Fields)

| Stage | Node Name | Active Fields | Key Field IDs & Commercial Role | Model Alias |
|-------|-----------|---------------|----------------------------------|-------------|
| **L1** | `L1_Inputs_and_Content_Profile` | `18` | `L1-001` (`keyword`), `L1-002` (`location`), `L1-003` (`service_data_json`), `L1-004` (`persona_profile`), `L1-005` (`audience_profile`), `L1-006` (`brand_voice`), `L1-007` (`site_base_url`), `L1-008` (`primary_offer`), `L1-009` (`service_category`), `L1-010` (`price_positioning`), `L1-011` (`service_radius`), `L1-012` (`compliance_requirements`), `L1-013` (`review_highlights`), `L1-014` (`seasonality_notes`), `L1-015` (`offer_constraints`), `L1-016` (`competitor_examples`), `L1-901` (`content_type_profile` = `landing_page_sales`), `L1-902` (`google_update_window_tag`) | `frontier_writer`, `fast_extractor` |
| **L2** | `L2_Strategy_GEO_and_Research` | `32` | Core strategy (`L2-101`–`L2-128`, especially `L2-104` `audience_pain_points`, `L2-108` `offer_differentiators`, `L2-109` `objection_map`, `L2-112` `pricing_expectations`, `L2-113` `urgency_triggers`, `L2-117` `feature_benefit_map`, `L2-118` `risk_reversal_options`, `L2-119` `conversion_barriers`) + Enterprise v2 (`L2-901` `gsc_genai_surface_metrics`, `L2-902` `query_fan_out_lattice`, `L2-903` `discover_local_anti_clickbait_check`, `L2-904` `device_segmented_cro_baseline`) | `frontier_reasoning`, `fast_extractor`, `validator_judge` |
| **L3** | `L3_Planning_Outline_and_Offer` | `33` | Core planning (`L3-201`–`L3-228`, especially `L3-204` `conversion_brief`, `L3-211` `cta_plan`, `L3-212` `proof_plan`, `L3-213` `comparison_plan`, `L3-215` `pricing_plan`, `L3-219` `lead_capture_plan`, `L3-226` `conversion_test_hypotheses`) + Enterprise v2 (`L3-901` `master_outline_multipart`, `L3-902` `part_by_part_draft_plan`, `L3-903` `internal_linking_graph_plan`, `L3-904` `three_second_confidence_hero`, `L3-905` `conversion_offer_stack`) | `frontier_reasoning`, `frontier_writer`, `fast_extractor` |
| **L4** | `L4_Pro_Human_Longform_and_Schema` | `66` | Publish atoms (`L4-301`–`L4-345`, `L4-347`–`L4-356`; **`L4-346` RETIRED**) + Multipart Parts 01–06 (`L4-901`–`L4-906`) + Grounded FAQs (`L4-907`) + CTA Microcopy (`L4-908`) + Rhythm Gate (`L4-909`) + 2026 Entity Schema (`L4-910`) + Agentic Commerce Feed (`L4-911`) | `frontier_writer`, `fast_extractor`, `validator_judge` |
| **L5** | `L5_Media_Images_Video_and_Voice` | `46` | Omnichannel & ad assets (`L5-401`–`L5-432`, including `L5-413` `ad_headline_options`, `L5-414` `ad_description_options`, `L5-426` `remarketing_copy`, `L5-429` `comparison_ad_copy`) + Art Direction (`L5-901`), Hero Pro (`L5-902`), Illustrations (`L5-903`), Data-Viz (`L5-904`), **4-Shot Narrative PDP Gallery (`L5-905`)**, Andromeda/Discover Thumbnails (`L5-906`), VSL Video + SSML Voiceover + Audio + Captions + 9:16 Cutdowns (`L5-907`–`L5-914`) | `media_image_pro`, `media_video_pro`, `voice_tts_pro`, `frontier_reasoning`, `frontier_writer`, `fast_extractor` |
| **L6** | `L6_Audit_SSR_CWV_and_Governance` | `24` | Core QA (`L6-501`–`L6-520`, especially `L6-508` `conversion_readiness_report`, `L6-516` `experiment_seed_pack`) + Enterprise v2 (`L6-901` `ssr_raw_html_parity_check`, `L6-902` `cwv_field_p75_bundle`, `L6-903` `shopify_web_pixel_audit`, `L6-904` `pmax_governance_config`) | `validator_judge`, `frontier_reasoning`, `fast_extractor` |
| **L7** | `L7_Expansion_and_Repurposing` | `12` | `L7-601`–`L7-612` (especially `L7-604` `landing_page_cluster_plan`, `L7-609` `experiment_backlog`, `L7-611` `sales_enablement_pack`, `L7-612` `reporting_snapshot`) | `frontier_reasoning`, `fast_extractor` |

---

## 4. H1–H4 Multipart Architecture & Word Budget (`2,500–4,500` Words)

Every Part 01–05 satisfies `VAL_LONGFORM_PART_MIN` (`>= 550` words) while keeping total copy tight, scannable, and conversion-focused inside the `2,500–4,500` word window.

| Part & Field ID | Conversion Arc Role | H2/H3/H4 Structural Requirements | Word Budget | Upstream Dependencies & Supporting Atoms |
|-----------------|---------------------|----------------------------------|-------------|------------------------------------------|
| **Above-the-Fold Hero** (`L3-904`, `L4-345`, `L4-321`, `L4-322`, `L4-324`) | **3-Second Confidence Rule** | H1 outcome promise + 1-sentence value subhead + proof strip (verified reviews/count/SLA) + primary CTA + `L4-908` microcopy + hero visual (`L5-902`) | Included in Part 01 | `L1-008`, `L1-013`, `L2-108`, `L3-904`, `L4-908` |
| **Part 01** (`L4-901` `longform_part_01_intro_bluf`) | **Hero BLUF + Stakes + Qualification** | H1 -> H2 *Why Buyers Switch Now* -> H3 *Who This Is Built For* (`L4-333`) & *Quick Value Snapshot* -> inline CTA + microcopy (`L4-908`) | **550–650w** | `L3-902`, `L3-903`, `L3-904`, `L4-308`, `L4-325` |
| **Part 02** (`L4-902` `longform_part_02_core_deep_dive`) | **Pain Amplification -> Offer Stack Reveal** | H2 *The Real Cost of Status-Quo Solutions* (`L4-309`) -> H3 *Inside the Complete Offer Stack* (`L3-905`) -> H4 itemized deliverable breakdown, value anchors, and transparent pricing (`L4-312`, `L4-352`) | **550–800w** | `L4-901`, `L2-104`, `L2-117`, `L3-905`, `L4-309`, `L4-312` |
| **Part 03** (`L4-903` `longform_part_03_framework_or_process`) | **Mechanism & Process Walkthrough + Comparison** | H2 *How It Works (Step-by-Step)* (`L4-310`, `L4-329`) -> H3 *What Happens After You Order/Book* (`L4-335`, `L4-350`) -> H3 *Side-by-Side Comparison vs Alternatives* (`L4-327` Markdown table) | **550–800w** | `L4-902`, `L3-213`, `L3-214`, `L4-310`, `L4-327`, `L4-329` |
| **Part 04** (`L4-904` `longform_part_04_proof_cases_data`) | **Non-Commodity Proof, Gallery Narrative & ROI Math** | H2 *Verified Results & Real-World Proof* (`L4-311`) -> H3 *Case Metrics & Customer Outcomes* (`L4-328`, `L4-317`) -> H3 *4-Shot Visual Proof Narrative* (aligned to `L5-905`) -> H4 *ROI / Total Cost Math* (aligned to `L5-904`) | **550–800w** | `L4-903`, `L1-013`, `L2-105`, `L3-212`, `L4-311`, `L4-317`, `L4-328` |
| **Part 05** (`L4-905` `longform_part_05_pitfalls_and_advanced`) | **Objection Crushing, Guarantee & Fit Boundaries** | H2 *Honest Trade-Offs & Guarantee* -> H3 *Risk-Reversal Guarantee & Compliance* (`L4-330`, `L4-331`) -> H3 *Top Buyer Objections Answered* (`L4-316`) -> H3 *When This Is NOT the Right Fit* (`L4-334`) | **550–750w** | `L4-904`, `L2-109`, `L2-118`, `L4-316`, `L4-330`, `L4-331`, `L4-334` |
| **Part 06** (`L4-906` `longform_part_06_conclusion_cta`) | **Offer Recap, Next-Step Checklist & Decisive Close** | H2 *Your Next Step in Under 2 Minutes* -> H3 *Offer & Guarantee Recap* -> H3 *Immediate Action Checklist* -> Final CTA block + `L4-908` microcopy + guest/one-tap wallet cue | **400–550w** | `L4-905`, `L3-211`, `L3-905`, `L4-306`, `L4-319`, `L4-908` |
| **Body Subtotal (Parts 01–06)** | | | **3,150–4,350w** | Passes `2,500–4,500` target & `VAL_LONGFORM_PART_MIN` |
| **Grounded Human UX FAQs** (`L4-907`) | **10–15 Page-Grounded Buyer FAQs** | Dedicated H2 *Frequently Asked Questions* referencing Parts 01–06 explicitly (`L4-901`–`L4-906`) | **~600–1,000w** (separate JSON UX module) | `L2-902`, `L4-901`–`L4-906` |

---

## 5. Conversion Architecture & Objection-Snapping Microcopy (`L3-904`, `L3-905`, `L4-908`)

### 5.1 Three-Second Confidence Hero (`L3-904`)
Must emit strict JSON (`summary`, `items`, `confidence`) specifying:
- `eyebrow_trust_badge`: Concrete metric or certification from `L1-013` / `L1-012` (zero hype).
- `h1_outcome_headline`: <= 12 words; outcome + qualifier.
- `subheadline`: 1–2 sentences clarifying mechanism + timeframe (`L4-321`).
- `primary_cta_label`: Verb + tangible outcome (`L4-322`, e.g., *"Get Exact Pricing in 60 Seconds"* or *"Add to Bag — Ships Today"*).
- `secondary_cta_label`: Low-friction path (`L4-323`, e.g., *"Watch 90-Second Demo"* or *"Compare Plans"*).
- `hero_microcopy`: Pulled directly from `L4-908`.

### 5.2 Conversion Offer Stack (`L3-905`)
Structure as a transparent value table:
1. **Core Deliverable (`L1-008`)** — exact scope, specs, or SKU inclusions.
2. **Value Anchors** — bundled onboarding, warranty, accessories, or support tiers (only from `L1-003` / `L1-015`).
3. **Risk-Reversal Guarantee (`L2-118`, `L4-330`)** — exact return window, refund condition, or SLA credit.
4. **Timeline / Cutoff Promise** — turnaround or `handling_cutoff_time` (synced with `L4-911`).
5. **CTA Ladder** — primary purchase/booking action, secondary consultation/demo action, tertiary email capture (`L4-339`).

### 5.3 Objection-Snapping Microcopy Placement Matrix (`L4-908`)
Every CTA slot on the page MUST receive a dedicated `L4-908` item targeting the dominant hesitation at that scroll depth:

| CTA Slot | Dominant Buyer Friction | Required Microcopy Pattern (8–18 words) |
|----------|-------------------------|-----------------------------------------|
| **Hero Primary CTA** (`L3-904`) | *"Will I get locked in or spammed?"* | Risk-free entry + speed (e.g., *"Free 30-day returns · Ships before 2:00 PM EST · Guest checkout & Apple Pay"*). |
| **Offer Stack CTA** (`L4-902`) | *"Are there hidden fees or missing accessories?"* | Price-lock / all-inclusive reassurance grounded in `L1-010` & `L1-015`. |
| **Comparison Table CTA** (`L4-903`) | *"Will it actually fit my setup/use case?"* | Compatibility / sizing swap reassurance grounded in `L4-911`. |
| **Proof Section CTA** (`L4-904`) | *"What if it fails after 30 days?"* | Warranty / durability SLA grounded in `L4-330`. |
| **Final Close CTA** (`L4-906`) | *"How fast does checkout/onboarding happen?"* | Exact step count + one-tap wallets (`Shop Pay`, `Apple Pay`, `Google Pay`, `PayPal`) + guarantee reminder. |

---

## 6. Mandatory Page-Grounded 10–15 FAQ Section (`L4-907`)

> **HARD ARCHITECTURAL RULE:** `L4-907` (`faq_human_ux_section`) has `depends_on: ["L2-902", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"]`. It MUST execute **only after** Parts 01–06 are finalized. It renders as visible human UX HTML (`<details>`/`<summary>` or clean H3 Q&A blocks) and MUST NEVER emit retired `FAQPage` JSON-LD (`L4-346` is inactive; `HF_NO_RETIRED_SCHEMA` hard-fails on `"@type": "FAQPage"`).

### Grounding Allocation Across Parts 01–06 (10–15 FAQs Total)
- **2 FAQs grounded in Part 01 (`L4-901`) & Hero (`L3-904`):** Exact buyer qualification, primary outcome timeframe, and immediate setup expectations.
- **2–3 FAQs grounded in Part 02 (`L4-902`) & Offer Stack (`L3-905`):** Itemized pricing, what is/isn't included, financing (`L4-352`), and minimum order/shipping thresholds (`L4-911`).
- **2–3 FAQs grounded in Part 03 (`L4-903`):** Step-by-step fulfillment/installation, compatibility with accessories/substitutes (`L4-911`), and comparisons vs alternatives (`L4-327`).
- **2 FAQs grounded in Part 04 (`L4-904`):** Proof methodology, durability testing, warranty claims, and realistic ROI/outcome variance.
- **2–3 FAQs grounded in Part 05 (`L4-905`):** Guarantee mechanics (`L4-330`), return/cancellation steps, edge-case limitations (`L4-334`), and compliance (`L4-331`).
- **1–2 FAQs grounded in Part 06 (`L4-906`):** Checkout options (guest checkout, one-tap wallets), shipping cutoff timezone (`handling_cutoff_time`), and post-purchase support (`L4-336`).

### Copy-Paste Prompt & JSON Output Contract (`L4-907`)
```text
Using ONLY the finalized text of Parts 01–06 (L4-901..L4-906), L2-902 (query_fan_out_lattice), and L4-911 (agentic_commerce_feed_attrs), produce 10–15 commercial buyer FAQs as valid JSON matching L4-907 schema:
{
  "summary": "1-sentence overview of commercial objections and fan-out sub-queries resolved.",
  "items": [
    {
      "faq_id": "FAQ-01",
      "question": "Exact buyer question in natural human phrasing?",
      "answer": "Concise 2–4 sentence grounded answer citing exact figures, terms, or steps from the referenced part. Zero contradictions.",
      "source_part": "L4-902",
      "source_anchor": "Offer Stack & Transparent Pricing",
      "fan_out_subquery_covered": "Exact sub-query from L2-902 or 'buyer_objection'"
    }
  ],
  "confidence": 0.94
}
HARD FAIL: Fewer than 10 or more than 15 items, generic template Q&As not grounded in L4-901..L4-906, any figure contradicting Parts 01–06, any AI-slop phrase (HF_ANTI_AI_SLOP), or any FAQPage JSON-LD markup (HF_NO_RETIRED_SCHEMA).
```

---

## 7. Visual Gallery (`L5-905`), VSL Video & Voiceover Studio (`L5-907`–`L5-914`)

### 7.1 4-Shot Narrative PDP / Service Gallery (`L5-905`) + Hero (`L5-902`)
All image prompts (`L5-901`, `L5-902`, `L5-905`, `L5-906`) MUST enforce `VAL_IMAGE_500_FLOOR` (`>= 500x500 px` floor; `1024x1024+` target for `1:1` / `4:5` / `16:9`) and `HF_IMAGE_NEGATIVE_PROMPT` (explicit `negative_prompt` excluding distorted hands, garbled text, watermarks, stock-photo plastic gloss):
1. **Shot 1 — Core Utility:** Subject in primary functional state, clean commercial lighting, instant comprehension of what it does.
2. **Shot 2 — Real-World Scale & Context:** Product/service in authentic human environment with clear dimensional reference cues.
3. **Shot 3 — Fear / Durability Proof:** Stress, close-up material strength, seal/stitching/certification proof, or side-by-side reliability shot neutralizing the #1 buyer fear from `L2-109`.
4. **Shot 4 — Craftsmanship & Collapsible Specs:** Macro texture/component callout aligned with collapsible specification table and `L5-904` infographic/comparison visual.

### 7.2 VSL Video + SSML Voiceover Studio Chain (`L5-907`–`L5-914`)
- **`L5-907` (`video_creative_brief`):** 60–120s 16:9 VSL sales explainer (3-second pattern-interrupt hook -> pain mirror -> live product/service proof -> offer stack -> guarantee + CTA destination).
- **`L5-908` (`video_scene_storyboard_json`):** `>= 5` scenes (`VAL_LIST_MIN_5`) with `start_sec`, `end_sec`, framing, camera vector, on-screen kinetic text, transition, and SFX cue.
- **`L5-909` (`video_ai_generation_prompts`):** Per-scene prompts for `media_video_pro` (`wan3.0-video` / `happyhorse-1.1-t2v`) with continuity seed lock, 4/8/12s durations, fps, and explicit negative prompts (`HF_IMAGE_NEGATIVE_PROMPT`).
- **`L5-910` (`voiceover_full_script_ssml`):** Human-paced sales narration synchronized to storyboard timestamps with SSML `<break time="350ms"/>` pauses, emphasis markers, WPM targets (`145–160 WPM`), pronunciation guides, and tone shifts (`VAL_SSML_VOICE_READY`, `HF_ANTI_AI_SLOP`).
- **`L5-911` (`voice_casting_and_prosody_profile`):** `voice_tts_pro` (`elevenlabs-multilingual-v2` / `qwen-audio-3.1-realtime-plus`) casting profile with `stability`, `similarity_boost`, `style`, `speaker_boost`, emotional arc, and A/B voice test variant.
- **`L5-912` (`audio_sound_design_and_music_spec`):** Music BPM/mood, SFX timestamp table, `-18 dB` to `-12 dB` ducking under speech, and **`-14 LUFS`** integrated loudness target.
- **`L5-913` (`video_captions_srt_and_chapters`):** Accessible SRT/VTT cues, YouTube chapters, and `VideoObject` JSON-LD metadata (also feeds `video_link` in `L4-911`).
- **`L5-914` (`shortform_repurpose_cutdowns`):** 3–5 vertical `9:16` cutdowns (30–60s) with distinct Meta Andromeda / TikTok Shop / Reels / Shorts opening hooks (`L5-906` thumbnail variants).

---

## 8. Agentic Commerce Feed (`L4-911`), Device CRO (`L2-904`) & Paid Media Governance (`L6-901`–`L6-904`)

### 8.1 Agentic Commerce Feed Alignment (`L4-911`)
Populate for Google Merchant Center / UCP, Shopify Catalog / Agentic Storefronts, and Stripe ACP:
- **Visual Floor:** Primary image `>= 500x500 px` (`VAL_IMAGE_500_FLOOR`) + optional `video_link` from `L5-913`.
- **Conversational Attributes:** Top product Q&As (synced with `L4-907`), `compatible_accessories`, `sizing_specifics`, `substitutes`, and rich semantic use-case descriptions.
- **Logistics & Fulfillment:** `handling_cutoff_time` (with explicit IANA/UTC timezone, e.g., `14:00 America/New_York`), `minimum_order_value`, shipping SLA, return policy URL.
- **Loyalty & Checkout:** `loyalty_program_label`, `loyalty_tier_label`, guest checkout enabled, and one-tap wallets (`Shop Pay`, `Apple Pay`, `Google Pay`, `PayPal`) on PDP and cart.

### 8.2 Device-Segmented CRO Benchmarks (`L2-904`)
NEVER report blended sitewide conversion rate. Track and set A/B test hypotheses (`L3-226`, `L6-516`, `L7-609`) separately by device and traffic source (paid social vs organic search vs email):
- **Mobile CVR Target:** `2.0%–2.5%`
- **Desktop CVR Target:** `4.5%–5.0%`
- **Shopify Top-20% Benchmark:** `2.9%–4.1%+`

### 8.3 Pre-Launch Technical, Tracking & Paid Media Gates (`L6-901`–`L6-904`)
| Field ID | Rule ID(s) | Mandatory Pass Criterion |
|----------|------------|--------------------------|
| `L4-910` | `HF_NO_RETIRED_SCHEMA`, `HF_JSON_SCHEMA_STRICT` | Linked `@graph` with `Product` + `Offer` + `Organization` + `Person` (unique `@id`); zero `FAQPage`/`HowTo`. |
| `L6-901` | `VAL_SSR_PARITY_90` | JS-disabled raw HTTP HTML contains `<h1>`, core sales copy, price/stock, and JSON-LD with `>= 90%` token coverage vs rendered DOM. |
| `L6-902` | `VAL_CWV_P75` | Single-window p75 field data: `INP <= 200ms`, `LCP <= 2500ms`, `CLS <= 0.10` (emit `INSUFFICIENT_DATA` if below sample floor). |
| `L6-903` | `HF_TRACKING_VARIANCE` | Shopify Web Pixel / Checkout extensibility fires purchase event exactly once per order; GA4/Ads <-> store order variance `< 2%` (never legacy `Additional Scripts`). |
| `L6-904` | `VAL_JSON_VALID`, `HF_JSON_SCHEMA_STRICT` | Google Ads PMax `GENERATE_IMAGE_EXTRACTION` explicitly audited (`OPTED_OUT` if landing page has unbranded/noisy images); 1P customer list exclusions for net-new acquisition; `High`/`Low` channel prioritization; AI Max negative keywords & brand exclusions. |
| `L1-902` | `VAL_JSON_VALID` | Check publish/refresh date against Google Core/Spam/Discover rollout windows before diagnosing any traffic shift; wait rollout completion + 7 days before reactive rewrites. |

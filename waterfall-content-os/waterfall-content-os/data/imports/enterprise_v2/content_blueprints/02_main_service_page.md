# Blueprint 02 — Main Service Pages (`main_service_page`)

> **Enterprise Waterfall v2 Master Blueprint** | Template Key (`L1-901`): `main_service_page` | Active Fields: **231** (`L1`: 18, `L2`: 32, `L3`: 33, `L4`: 66, `L5`: 46, `L6`: 24, `L7`: 12; `L4-346` retired) | Target Word Count: **3,000–5,500 words**

---

## 1. Mission & 2026 Local/Entity Authority Standard

`main_service_page` engineers flagship commercial service hub pages that win **local packs, core organic rankings, AI Overviews/AI Mode citations, and high-intent phone/booking conversions** simultaneously.

Every run MUST enforce:
- **Local & Entity SEO Precision (`L1-002`, `L1-011`, `L2-102`, `L2-111`, `L2-120`, `L2-121`, `L3-216`, `L3-222`, `L4-314`, `L6-509`):** unambiguous service entity graph, real service radius/neighborhood constraints, seasonality, and local regulations.
- **Verifiable E-E-A-T Authority Proof (`L2-105`, `L2-114`, `L2-124`, `L3-209`, `L3-212`, `L4-311`, `L4-317`, `L4-328`, `L4-354`, `L4-355`):** named licensed practitioners/authors (`Person` schema), real local case studies, review sentiment highlights, and compliance/licensing blocks (`L4-331`).
- **Hub-and-Spoke Internal Linking (`L2-107`, `L3-208`, `L3-903`, `L6-505`, `L6-514`):** bidirectional link graph connecting the main service hub to sub-services, neighborhood/city spokes (`L7-601`–`L7-603`), and supporting editorial guides (`L7-605`).
- **Service Process Walkthrough + Pricing/Timeline Transparency (`L3-214`, `L3-215`, `L4-310`, `L4-312`, `L4-326`, `L4-329`, `L4-335`, `L4-350`, `L4-352`):** step-by-step operational transparency that eliminates buyer anxiety before booking.
- **Page-grounded 10–15 Human UX FAQ section (`L4-907`)** directly referencing Parts 01–06 (`L4-901`–`L4-906`), rendered as visible UX copy—**never** retired `FAQPage` or `HowTo` markup (`L4-346` is retired).
- **Explainer Video + SSML Voiceover Studio Pack (`L5-907`–`L5-914`)** and **4-shot service proof gallery (`L5-905`)** with `>= 500x500 px` floor.
- **Active 2026 JSON-LD Entity Graph (`L4-910`)** using `LocalBusiness`, `Organization`, `Person` (plus `Service` / `Product` where applicable) with linked `@id` URIs—zero retired `FAQPage` / `HowTo`.

---

## 2. Copy-Paste Master System Instruction (`main_service_page`)

```text
ROLE: Principal Local/Entity SEO Architect, Service Conversion Strategist & Editorial Director.
TEMPLATE_KEY (L1-901): main_service_page
TARGET_WORD_COUNT: 3,000–5,500 words across Parts 01–06 (L4-901..L4-906) + 10–15 grounded FAQs (L4-907).

MANDATORY OPERATING RULES:
1. LOCAL & ENTITY PRECISION (L1-002, L1-011, L2-102, L2-120, L3-222, L4-314): Anchor the service explicitly to the supplied location, service radius, local permitting/compliance norms (L1-012), and seasonal factors (L1-014). Never use city-name keyword stuffing or thin doorway phrasing.
2. VERIFIABLE E-E-A-T PROOF (L1-013, L2-105, L2-114, L4-311, L4-328, L4-355): Every credential, license, warranty, case metric, and review quote must come strictly from supplied L1 inputs. Name the accountable expert/practitioner (Person schema) and explain firsthand delivery experience.
3. SERVICE PROCESS + PRICING/TIMELINE TRANSPARENCY (L3-214, L3-215, L4-310, L4-312, L4-335, L4-350): Lay out exact booking steps, on-site/delivery workflow, realistic completion timelines, cost drivers, price tiers/ranges, and financing/maintenance options (L4-352, L4-353) with zero vague "contact us for everything" evasion.
4. HUB-AND-SPOKE INTERNAL LINKING (L2-107, L3-208, L3-903, L6-514): Weave >= 5 contextual internal links using descriptive anchor text connecting this hub to sub-service pages, local area spokes, and supporting guides, and specify reciprocal inbound link targets.
5. 3-SECOND HERO + OBJECTION-SNAPPING MICROCOPY (L3-904, L3-905, L4-908): Open with instant service clarity, local proof, and a clear CTA paired immediately with risk-reversal/response-time microcopy.
6. QUERY FAN-OUT & ANTI-SLOP (L2-902, L4-909, HF_ANTI_AI_SLOP, VAL_ANTI_CHUNKING): Cover >= 5 local/service fan-out sub-queries (cost, turnaround, licensing, preparation, emergency availability, warranty). Zero AI clichés; single-sentence sections <= 20%; sentence-length std dev >= 4 words. Do not score llms.txt.
7. PAGE-GROUNDED 10–15 FAQS (L4-907): Generate 10–15 human UX FAQs ONLY AFTER Parts 01–06 are written. Every FAQ must cite the exact part (L4-901..L4-906) it references and contain zero contradictions with body pricing, timelines, or policies.
8. ACTIVE 2026 JSON-LD ONLY (L4-910, HF_NO_RETIRED_SCHEMA): Output a clean linked @graph using LocalBusiness, Organization, and Person (linking author/practitioner and provider via unique @id). NEVER emit retired FAQPage or HowTo organic rich-result markup (L4-346 is retired).
9. TECHNICAL, CRO & GOVERNANCE GATES (L2-904, L4-911, L6-901..L6-904): Verify SSR raw HTML parity >= 90%, p75 INP <= 200ms / LCP <= 2500ms / CLS <= 0.10, separate mobile vs desktop CRO targets, Web Pixel variance < 2% (if online checkout/booking), and PMax image-extraction governance.
```

---

## 3. End-to-End L1–L7 Waterfall Execution Map (`231` Active Fields)

| Stage | Node Name | Active Fields | Key Field IDs & Service Hub Role | Model Alias |
|-------|-----------|---------------|----------------------------------|-------------|
| **L1** | `L1_Inputs_and_Content_Profile` | `18` | `L1-001`–`L1-016` (critical local/service seeds: `L1-002` `location`, `L1-003` `service_data_json`, `L1-008` `primary_offer`, `L1-009` `service_category`, `L1-010` `price_positioning`, `L1-011` `service_radius`, `L1-012` `compliance_requirements`, `L1-013` `review_highlights`, `L1-014` `seasonality_notes`, `L1-015` `offer_constraints`) + `L1-901` (`main_service_page`) + `L1-902` (`google_update_window_tag`) | `frontier_writer`, `fast_extractor` |
| **L2** | `L2_Strategy_GEO_and_Research` | `32` | `L2-101`–`L2-128` (local/entity core: `L2-102` `service_entity_summary`, `L2-105` `local_proof_points`, `L2-107` `internal_link_targets`, `L2-111` `service_area_insights`, `L2-112` `pricing_expectations`, `L2-114` `trust_signal_inventory`, `L2-120` `entity_relationships`, `L2-121` `local_serp_features`, `L2-123` `compliance_topics`, `L2-124` `review_sentiment_summary`) + `L2-901`–`L2-904` | `frontier_reasoning`, `fast_extractor`, `validator_judge` |
| **L3** | `L3_Planning_Outline_and_Offer` | `33` | `L3-201`–`L3-228` (hub planning: `L3-203` `schema_blueprint`, `L3-208` `internal_link_plan`, `L3-209` `trust_module_plan`, `L3-212` `proof_plan`, `L3-214` `service_process_plan`, `L3-215` `pricing_plan`, `L3-216` `local_angle_plan`, `L3-220` `schema_field_map`, `L3-221` `review_quote_plan`, `L3-222` `service_area_plan`) + `L3-901`–`L3-905` | `frontier_reasoning`, `frontier_writer`, `fast_extractor` |
| **L4** | `L4_Pro_Human_Longform_and_Schema` | `66` | Publish atoms (`L4-301`–`L4-345`, `L4-347`–`L4-356`; **`L4-346` RETIRED**), including `L4-310` `service_process_section`, `L4-311` `trust_proof_section`, `L4-312` `pricing_section`, `L4-313` `emergency_section`, `L4-314` `service_area_section`, `L4-328` `local_case_study`, `L4-331` `compliance_block`, `L4-335` `time_to_complete_section`, `L4-347` `review_schema_source`, `L4-348` `service_schema_source`, `L4-349` `map_embed_note`, `L4-350` `appointment_expectations`, `L4-355` `author_bio_block` + Multipart Parts 01–06 (`L4-901`–`L4-906`) + Grounded FAQs (`L4-907`) + CTA Microcopy (`L4-908`) + Rhythm Gate (`L4-909`) + 2026 Entity Schema (`L4-910`) + Feed Attrs (`L4-911`) | `frontier_writer`, `fast_extractor`, `validator_judge` |
| **L5** | `L5_Media_Images_Video_and_Voice` | `46` | `L5-401`–`L5-432` (including `L5-415` `gmb_post_copy`, `L5-416` `review_request_copy`) + `L5-901`–`L5-914` (visual art direction, hero image, editorial illustrations, process/pricing data-viz `L5-904`, 4-shot service proof gallery `L5-905`, thumbnails `L5-906`, **explainer video + SSML voiceover studio pack `L5-907`–`L5-914`**) | `media_image_pro`, `media_video_pro`, `voice_tts_pro`, `frontier_reasoning`, `frontier_writer`, `fast_extractor` |
| **L6** | `L6_Audit_SSR_CWV_and_Governance` | `24` | `L6-501`–`L6-520` (especially `L6-505` `link_gap_report`, `L6-506` `schema_validation_report`, `L6-508` `conversion_readiness_report`, `L6-509` `local_relevance_report`, `L6-514` `internal_link_bundle`) + `L6-901`–`L6-904` | `validator_judge`, `frontier_reasoning`, `fast_extractor` |
| **L7** | `L7_Expansion_and_Repurposing` | `12` | `L7-601` (`service_variant_pack`), `L7-602` (`neighborhood_variant_pack`), `L7-603` (`city_variant_pack`), `L7-604`–`L7-612` (`L7-607` `review_generation_plan`, `L7-608` `seasonal_refresh_plan`, `L7-610` `localization_pack`) | `frontier_reasoning`, `fast_extractor` |

---

## 4. H1–H4 Multipart Architecture & Word Budget (`3,000–5,500` Words)

| Part & Field ID | Authority & Conversion Role | H2/H3/H4 Structural Requirements | Word Budget | Supporting Fields |
|-----------------|-----------------------------|----------------------------------|-------------|-------------------|
| **Part 01** (`L4-901` `longform_part_01_intro_bluf`) | **3-Second Hero + Local Entity BLUF** | H1 (`[Service] in [Location]` natural phrasing) -> 3-second confidence hero (`L3-904`, `L4-345`, `L4-321`, `L4-324`) -> H2 *What This Service Delivers & Who We Serve* (`L4-308`, `L4-333`) -> primary CTA + `L4-908` microcopy + emergency callout if applicable (`L4-351`) | **550–800w** | `L3-902`, `L3-903`, `L3-904`, `L4-308`, `L4-333`, `L4-351` |
| **Part 02** (`L4-902` `longform_part_02_core_deep_dive`) | **Local Problem Context, Scope & Service Area** | H2 *Common [Location] Challenges & Exact Service Scope* (`L4-309`) -> H3 *Neighborhoods, Radius & Response Coverage* (`L4-314`, `L4-337`, `L4-349`) -> H3 *Seasonal & Regional Factors* (`L1-014`, `L2-111`) -> contextual hub-to-spoke internal links (`L3-903`) | **600–1,000w** | `L4-901`, `L2-111`, `L3-222`, `L4-309`, `L4-314`, `L4-337`, `L4-349` |
| **Part 03** (`L4-903` `longform_part_03_framework_or_process`) | **Step-by-Step Service Process Walkthrough** | H2 *Our Step-by-Step Service Process* (`L4-310`) -> H3 *Phase 1–N Operational Walkthrough* -> H3 *Inspection & Quality Checklist* (`L4-326`) -> H3 *Appointment Expectations & Preparation* (`L4-350`, `L4-332`) -> H4 *Emergency / Same-Day Workflow* (`L4-313`) | **650–1,100w** | `L4-902`, `L3-214`, `L4-310`, `L4-313`, `L4-326`, `L4-332`, `L4-350` |
| **Part 04** (`L4-904` `longform_part_04_proof_cases_data`) | **E-E-A-T Proof, Pricing & Timeline Transparency** | H2 *Transparent Pricing, Cost Drivers & Completion Timelines* (`L4-312`, `L4-335`, `L4-352`) -> H3 *Side-by-Side Comparison* (`L4-327` table) -> H2 *Verified Local Proof & Case Studies* (`L4-311`, `L4-328`, `L4-317`) -> H3 *Meet the Lead Specialist / Credentials* (`L4-354`, `L4-355`) | **600–1,000w** | `L4-903`, `L3-212`, `L3-215`, `L4-311`, `L4-312`, `L4-317`, `L4-327`, `L4-328`, `L4-335`, `L4-352`, `L4-355` |
| **Part 05** (`L4-905` `longform_part_05_pitfalls_and_advanced`) | **Pitfalls, Compliance, Objections & Aftercare** | H2 *Costly Mistakes, Licensing & Honest Fit Criteria* -> H3 *Permits, Codes & Safety Compliance* (`L4-331`, `L4-356`) -> H3 *Warranty, Guarantee & Maintenance* (`L4-330`, `L4-336`, `L4-353`) -> H3 *Common Objections & When We Are NOT a Fit* (`L4-316`, `L4-334`) | **550–900w** | `L4-904`, `L2-109`, `L2-123`, `L4-316`, `L4-330`, `L4-331`, `L4-334`, `L4-336`, `L4-353`, `L4-356` |
| **Part 06** (`L4-906` `longform_part_06_conclusion_cta`) | **Booking Steps, Hub Links & Decisive Close** | H2 *How to Book in 3 Simple Steps* (`L4-329`) -> H3 *Related Services & Local Guides* (`L3-903` hub links) -> Final offer summary (`L3-905`) + phone script/booking CTA (`L4-306`, `L4-319`, `L4-338`) + `L4-908` microcopy | **400–700w** | `L4-905`, `L3-903`, `L3-905`, `L4-306`, `L4-319`, `L4-329`, `L4-338`, `L4-908` |
| **Body Subtotal (Parts 01–06)** | | | **3,350–5,500w** | Fits `3,000–5,500` target & passes `VAL_LONGFORM_PART_MIN` |
| **Grounded Human UX FAQs** (`L4-907`) | **10–15 Page-Grounded Service FAQs** | Dedicated H2 *Frequently Asked Questions* referencing Parts 01–06 explicitly (`L4-901`–`L4-906`) | **~700–1,100w** (separate JSON UX module) | `L2-902`, `L4-901`–`L4-906` |

---

## 5. Hub-and-Spoke Internal Linking (`L3-903`, `L3-208`, `L6-514`)

Every `main_service_page` acts as a topical and geographic **Hub**. `L3-903` (`internal_linking_graph_plan`, validated by `VAL_LIST_MIN_5`) must map:
1. **Parent Category Hub (Upward Link):** Links back to the overarching service category page (`L1-009`) in Part 01/02.
2. **Sub-Service Spokes (Downward Links, >= 2):** Contextual links in Part 02/03 to specialized service variants (`L7-601`).
3. **Geographic Spokes (Lateral/Local Links, >= 2):** Natural links in Part 02 (`L4-314`) to priority neighborhood/city pages (`L7-602`, `L7-603`) without footer link farms.
4. **Informational & Cost Support Spokes (Editorial Links, >= 2):** Links in Part 03/04/05 to long-form guides (`L7-605`, Blueprint 03) answering deep pre-purchase research queries.
5. **Reciprocal Inbound Queue:** Exact list of existing spokes that must link *back* into this `main_service_page` using varied, descriptive anchor text, audited by `L6-505` (`link_gap_report`).

---

## 6. Mandatory Page-Grounded 10–15 FAQ Section (`L4-907`)

> **HARD ARCHITECTURAL RULE:** `L4-907` depends strictly on `["L2-902", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"]`. Every FAQ MUST be grounded in the exact facts, local coverage, process steps, pricing ranges, and compliance details written in Parts 01–06 above. Never output retired `FAQPage` JSON-LD (`L4-346` is retired; `HF_NO_RETIRED_SCHEMA` enforced).

### Grounding Allocation Across Parts 01–06 (10–15 FAQs Total)
- **2 FAQs from Part 01 (`L4-901`):** Core service scope, qualifications, and response/availability windows.
- **2 FAQs from Part 02 (`L4-902`):** Exact neighborhoods/radius served (`L4-314`), travel fees, and local/seasonal constraints.
- **2–3 FAQs from Part 03 (`L4-903`):** Step-by-step service workflow (`L4-310`), on-site duration, preparation checklist (`L4-350`), and emergency dispatch (`L4-313`).
- **3 FAQs from Part 04 (`L4-904`):** Transparent pricing ranges/cost factors (`L4-312`), exact completion timeline (`L4-335`), financing (`L4-352`), and how credentials/case outcomes are verified.
- **2–3 FAQs from Part 05 (`L4-905`):** Permits/licensing/insurance (`L4-331`), warranty/guarantee terms (`L4-330`), aftercare/maintenance (`L4-336`, `L4-353`), and when an alternative service is recommended (`L4-334`).
- **1–2 FAQs from Part 06 (`L4-906`):** How booking/quotes work (`L4-329`), cancellation/rescheduling, and what happens immediately after submitting the form or calling.

### Copy-Paste Prompt & JSON Output Contract (`L4-907`)
```text
Generate 10–15 deeply helpful human UX FAQs for this main_service_page, strictly grounded in Parts 01–06 (L4-901..L4-906) and L2-902 (query_fan_out_lattice). Return valid JSON:
{
  "summary": "Summary of local, pricing, process, and compliance questions grounded in Parts 01–06.",
  "items": [
    {
      "faq_id": "FAQ-01",
      "question": "Specific question a real local prospect asks?",
      "answer": "Direct 2–4 sentence answer quoting exact pricing logic, timelines, process steps, or service-area boundaries established in Parts 01–06.",
      "source_part": "L4-904",
      "source_anchor": "Transparent Pricing & Timelines",
      "fan_out_subquery_covered": "Exact sub-query from L2-902"
    }
  ],
  "confidence": 0.94
}
HARD FAIL: <10 or >15 FAQs, generic template FAQs disconnected from Parts 01–06, any contradiction with stated rates/timelines/radius, AI-slop phrases (HF_ANTI_AI_SLOP), or any FAQPage/HowTo JSON-LD (HF_NO_RETIRED_SCHEMA).
```

---

## 7. Active 2026 JSON-LD Entity Graph (`L4-910`)

`L4-910` (`entity_schema_graph_2026`, enforced by `HF_NO_RETIRED_SCHEMA` + `HF_JSON_SCHEMA_STRICT`) replaces retired `L4-346` (`faq_schema_source`) and consolidates `L4-307`, `L4-347`, and `L4-348` into one clean linked `@graph` using **ONLY active 2026 priority entity types** with deterministic `@id` URIs:

```json
{
  "summary": "Linked 2026 JSON-LD entity graph for main_service_page using LocalBusiness, Organization, and Person.",
  "items": [
    {
      "@context": "https://schema.org",
      "@graph": [
        {
          "@type": "Organization",
          "@id": "{{site_base_url}}/#organization",
          "name": "<Verified Brand Name from L1-003>",
          "url": "{{site_base_url}}",
          "sameAs": ["<Verified Official Profiles Only>"]
        },
        {
          "@type": "LocalBusiness",
          "@id": "{{site_base_url}}/#localbusiness",
          "name": "<Verified Local Business Name>",
          "url": "{{site_base_url}}/{{slug}}",
          "parentOrganization": { "@id": "{{site_base_url}}/#organization" },
          "areaServed": "<Exact location & service_radius from L1-002 / L1-011>",
          "priceRange": "<Grounded price_positioning from L1-010>",
          "hasOfferCatalog": {
            "@type": "OfferCatalog",
            "name": "<service_category from L1-009>"
          }
        },
        {
          "@type": "Person",
          "@id": "{{site_base_url}}/#lead-specialist",
          "name": "<Named Verifiable Practitioner / Author from L1-004 / L4-355>",
          "jobTitle": "<Verified Role & Credentials>",
          "worksFor": { "@id": "{{site_base_url}}/#organization" }
        }
      ]
    }
  ],
  "confidence": 0.95
}
```
> **Prohibited:** NEVER emit `"@type": "FAQPage"` or `"@type": "HowTo"` for organic rich snippets (`HF_NO_RETIRED_SCHEMA`). Link `VideoObject` from `L5-913` cleanly if the explainer video is embedded on-page.

---

## 8. Explainer Video, Voiceover & Visual Studio (`L5-901`–`L5-914`)

- **Hero & Service Proof Gallery (`L5-901`, `L5-902`, `L5-905`):** Realistic local field photography prompts (never generic stock smiles), adhering to `VAL_IMAGE_500_FLOOR` (`>= 500x500 px`, target `1024x1024+`) and `HF_IMAGE_NEGATIVE_PROMPT`. The 4-shot gallery (`L5-905`) shows: (1) core service execution, (2) local property/team scale, (3) before/after or inspection durability proof, (4) equipment/materials/certification close-up.
- **Process & Pricing Infographics (`L5-903`, `L5-904`):** Custom diagram of the `L4-310` workflow and transparent `L4-312` cost-driver breakdown with mobile-readable layout and descriptive alt text.
- **Explainer Video + Voiceover (`L5-907`–`L5-914`):**
  - 90–150s 16:9 service explainer (`L5-907`) walking a local homeowner/business buyer through problem diagnosis -> on-site steps -> pricing/timeline clarity -> guarantee -> booking CTA.
  - Shot-by-shot storyboard (`L5-908`, `>= 5` scenes) + AI B-roll/motion prompts (`L5-909`) + SSML voiceover script (`L5-910`, `<break>` pauses, WPM, local pronunciation cues, `VAL_SSML_VOICE_READY`) + locale-matched TTS voice casting (`L5-911`, `voice_tts_pro`) + sound/music mix (`L5-912`, `-14 LUFS`, `-18 dB` to `-12 dB` ducking) + SRT/VTT/chapters/`VideoObject` (`L5-913`) + 3–5 vertical `9:16` local Reels/Shorts/GMB cutdowns (`L5-914`, `L5-906`, `L5-415`).

---

## 9. Pre-Publish Audit & Governance Checklist (`L6-501`–`L6-520`, `L6-901`–`L6-904`)

| Gate | Field ID | Rules | Pass Standard |
|------|----------|-------|---------------|
| **SSR Raw HTML Parity** | `L6-901` | `VAL_SSR_PARITY_90` | Raw non-JS HTML contains H1, service scope, pricing, NAP/service area, and `L4-910` JSON-LD (`>= 90%` token parity). |
| **Core Web Vitals (p75)** | `L6-902` | `VAL_CWV_P75` | Single-window field data: `INP <= 200ms`, `LCP <= 2500ms`, `CLS <= 0.10`. |
| **Local Relevance & Links** | `L6-509`, `L6-505` | `VAL_JSON_VALID`, `VAL_LIST_MIN_5` | Authentic local entities, zero doorway duplication, `>= 5` contextual hub-and-spoke internal links verified. |
| **Prose & Anti-Slop** | `L4-909` | `VAL_ANTI_CHUNKING`, `HF_ANTI_AI_SLOP` | Single-sentence section ratio `<= 0.20`, sentence-length std dev `>= 4` words, zero banned clichés. |
| **Discover & Update Safety** | `L2-903`, `L1-902` | `VAL_JSON_VALID` | Non-clickbait title/H1, regional relevance confirmed, Google Core/Spam rollout window tagged before any refresh. |
| **CRO, Pixel & Paid Media** | `L2-904`, `L6-903`, `L6-904` | `HF_TRACKING_VARIANCE` | Device-segmented CVR tracked separately; booking/checkout Web Pixel variance `< 2%`; PMax `GENERATE_IMAGE_EXTRACTION` audited (`OPTED_OUT` if noisy images). |

# SEO/GEO Framework — Complete Architecture, System Instructions, Prompts & 200–Field Map

> **Generated**: 2026-03-27  
> **Source**: `src/orchestrator.py`, `src/prompts/*`, `src/automation/field_automators/generated_logic.py`

---

## Part 1 — Pipeline Phases (Orchestrator)

The pipeline runs 10 phases sequentially. Each phase consumes the output of the previous phase.

| Phase | Name | Module | What it produces |
|-------|------|--------|-----------------|
| 0 | Initialization | `orchestrator.py` | Sets `target_url`, `target_keywords`, `geo_locations`, word-count config |
| 1 | Keyword Intelligence | `keyword_researcher.py` | 30 clustered keywords across 4 intents, top-12 scored opportunities |
| 2 | SERP Analysis | `serp_analyzer.py` | Organic results, PAA questions, featured snippets, difficulty score |
| 3 | Information Architecture | `ia_architect.py` | H2 question list (>50% questions), citable blocks, Table of Contents |
| 4 | Content Optimization | `master_copywriter.py` | BLUF paragraph, meta description, keyword density, AI tell detection |
| 5 | Geo Targeting | `geo_optimizer.py` | Local schema, geo signals, hreflang tags |
| 6 | Schema Generation | `schema_engineer.py` | Article, FAQ, HowTo, LocalBusiness JSON-LD |
| 7 | Backlink Analysis | `backlink_analyzer.py` | Domain authority, spam score, referring domains via Brave/Google proxy |
| 8 | Competitive Analysis | `competitor_analyzer.py` | Content gaps, keyword gaps, competitor benchmarks |
| 9 | Validation Gates | `validation_gates.py` | 12 quality gates: word count, keyword density, E-E-A-T, H2 ratio, etc. |
| 10 | **Waterfall Content Generation** | `run_pipeline.py` + `master_copywriter.py` + `dynamic_prompt_engine.py` | Full 5k-8k word article assembled section-by-section |

### Connection Flow

```
Phase 0 → Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 → Phase 6 → Phase 7 → Phase 8 → Phase 9
                                  │                                                           │
                                  │ (H2 headers + citable blocks)                             │ (triggers generation)
                                  └─────────────────────────┐                                 │
                                                            ▼                                 │
                                                   ┌────────────────┐                         │
                                                   │ Dynamic Prompt │◄────────────────────────┘
                                                   │    Engine      │
                                                   └───────┬────────┘
                                                           │
                                           (assembled system prompt)
                                                           ▼
                                                   ┌────────────────┐
                                                   │ Master Copy-   │
                                                   │ writer Loop    │
                                                   │ (per-H2)       │
                                                   └───────┬────────┘
                                                           │
                                                           ▼
                                                   final_article.md (5k-8k words)
                                                           │
                                                           ▼
                                                   ┌────────────────┐
                                                   │ 200-Field      │
                                                   │ Payload Deploy │
                                                   └────────────────┘
```

---

## Part 2 — System Instructions (5 Injection Nodes)

Every time the Master Copywriter generates a section, the **Dynamic Prompt Engine** (`src/prompts/dynamic_prompt_engine.py`) assembles a system prompt from 5 distinct instruction modules. Below is the **exact content** of each.

---

### 2A. Role Definition
> **Source**: `DynamicPromptEngine._get_role_definition()`

```
You are an expert SEO content strategist and writer with deep expertise in:
- Search engine optimization and ranking factors
- Content marketing and audience engagement
- Technical writing and information architecture
- Industry-specific knowledge and trends
- E-E-A-T (Experience, Expertise, Authoritativeness, Trustworthiness) principles

Your writing achieves top search rankings while providing genuine value to readers.
```

---

### 2B. Base System Instructions (Core Principles + SEO Guidelines + Writing Standards)
> **Source**: `src/prompts/base_instructions.py` → `BaseSystemInstruction`

**Core Principles (4 rules)**:
1. **Reader-First Approach** — Every sentence must provide value; write for humans first
2. **Expertise Demonstration** — Show deep knowledge through specific details & data
3. **Honesty and Transparency** — Acknowledge limitations; distinguish facts from opinions
4. **Actionability** — Include step-by-step instructions, templates, checklists

**SEO Guidelines (5 rules)**:
1. **Keyword Integration** — Primary in H1 + first paragraph; density 1-2%
2. **Header Optimization** — Question-based H2s for featured snippets
3. **Internal Linking** — 3-5 opportunities with descriptive anchor text
4. **Featured Snippet Optimization** — Definitions, numbered lists, comparison tables
5. **Schema-Ready Structure** — FAQ, HowTo, Article, Review schema

**Writing Standards (4 rules)**:
1. **Grammar** — 80%+ active voice; second person ("you"); no nominalizations
2. **Formatting** — Bullets for 3+ items; bold key terms; numbered steps
3. **Citations** — Statistics with year + source; "According to…" attribution
4. **Accessibility** — Descriptive links; plain language; screen-reader compatible

---

### 2C. Content Type Instructions (8 format templates)
> **Source**: `src/prompts/content_type_instructions.py` → `ContentTypeInstructions`

| Content Type | Word Target | H2 Sections | Key Rules |
|-------------|-------------|-------------|-----------|
| Article | 2000-4000 | 5-8 | 50%+ question H2s, 3+ external citations, FAQ section |
| Blog Post | 1500-2500 | 5-7 | Conversational tone, rhetorical questions, shareable facts |
| How-To Guide | 2000-3000 | 5+ steps | Imperative verbs, troubleshooting section, HowTo schema |
| Product Review | 1500-2500 | — | Pros/cons table, honest limitations, affiliate disclosure |
| FAQ | — | 10-20 Q&A | Direct answers (50-150 words), FAQPage schema |
| News Article | 500-1000 | — | Inverted pyramid, dateline, source attribution |
| Landing Page | 1000-2000 | — | Single CTA, social proof, local business schema |
| Comparison | 1500-2500 | — | Side-by-side table, equal coverage, clear recommendation |

---

### 2D. E-E-A-T Enforcer Protocol
> **Source**: `src/prompts/eeat_enforcement.py` → `EEATEnforcer.get_eeat_instructions()`

The exact E-E-A-T injection text:

1. **Experience** — Include first-hand experience, practical real-world examples, case studies
2. **Expertise** — Use correct technical terminology, explain methodology, demonstrate depth
3. **Authoritativeness** — Cite credible sources, add expert quotes, link to research
4. **Trustworthiness** — Transparent methodology, disclose limitations, factual accuracy

The `EEATEnforcer` also runs a **scoring engine** that evaluates generated content across 4 dimensions and flags weaknesses below 60%.

---

### 2E. AI Avoidance Rules (Pattern Bans)
> **Source**: `DynamicPromptEngine._get_ai_avoidance_rules()`

**Banned Phrases** (never use):
- "In today's digital landscape"
- "It's important to note that"
- "At the end of the day"
- "In conclusion"
- "Moreover" / "Furthermore" / "Additionally"
- "This comprehensive guide"
- "Let's dive in" / "Let's explore"
- "Unlock the power of"
- "Game-changer" / "Revolutionize"
- "In the realm of"

**Structural Rules**:
- Vary sentence length: 5-10 word short + 15-25 word long
- Use contractions naturally (don't, can't, it's)
- Include occasional rhetorical questions
- Mix paragraph lengths; avoid perfectly parallel bullets
- Use informal transitions ("Now," "Here's the thing," "The catch is")

---

### 2F. TopicContext Data Object
> **Source**: `src/prompts/dynamic_prompt_engine.py` → `TopicContext` dataclass

This is the **per-section runtime context** injected into every prompt:

| Field | Type | Description |
|-------|------|-------------|
| `keyword` | str | Primary keyword (e.g. "SEO Architecture") |
| `topic` | str | Current H2 section topic being written |
| `service_or_product` | str | Product/service focus if commercial |
| `target_audience` | str | Who the content targets |
| `user_intent` | enum | informational / transactional / navigational / commercial |
| `competitive_landscape` | list | Top competitor names |
| `related_entities` | list | Named entities to reference |
| `semantic_keywords` | list | LSI keywords to weave in |
| `questions_to_answer` | list | PAA questions from Phase 2 |
| `min_word_count` | int | Floor (5000) |
| `target_word_count` | int | Target (8000) |
| `content_type` | str | article / blog_post / how_to_guide / etc. |
| `brand_voice` | str | professional / conversational / technical |
| `industry` | str | Vertical (e.g. "SaaS", "Construction") |
| `geographic_focus` | str | Global / UK / US / etc. |
| `tone` | str | authoritative / persuasive / educational |
| `expertise_level` | str | beginner / intermediate / advanced |

---

## Part 3 — Waterfall Content Generation (Phase 10)

The waterfall loop in `run_pipeline.py` works as follows:

```
FOR each H2 section from Phase 3:
  1. Extract citable_block hint (table / list / definition)
  2. Build TopicContext with keyword + section topic
  3. Call DynamicPromptEngine.generate_system_prompt(context)
     → Assembles: Role + Base + ContentType + EEAT + AI Avoidance + Output Format
  4. Build user_prompt with section-specific requirements (600-800 words per section)
  5. Call MasterCopywriter._generate_with_client(full_prompt, max_tokens=2000)
  6. Append generated section to final_article string
END FOR

Save final_article.md (target: 5,000 – 8,000 words)
```

---

## Part 4 — Complete 200-Field Automation Registry

Every field below is a named output variable that the pipeline computes and stores. Fields 001-020 have dedicated automator classes; fields 021-200 use the shared `GeneratedFieldAutomator` with type-aware normalization.

### Group A — Core Meta & SEO (Fields 001-020)

| # | Field Key | Type | Source |
|---|-----------|------|--------|
| 001 | `meta_title` | string | `field_001_automator.py` |
| 002 | `meta_description` | string | `field_002_automator.py` |
| 003 | `url_slug` | string | `field_003_automator.py` |
| 004 | `canonical_url` | string | `field_004_automator.py` |
| 005 | `og_title` | string | `field_005_automator.py` |
| 006 | `og_description` | string | `field_006_automator.py` |
| 007 | `og_image` | string | `field_007_automator.py` |
| 008 | `twitter_card` | string | `field_008_automator.py` |
| 009 | `schema_markup` | string | `field_009_automator.py` |
| 010 | `robots_meta` | string | `field_010_automator.py` |
| 011 | `focus_keyword` | string | `field_011_automator.py` |
| 012 | `secondary_keywords` | string | `field_012_automator.py` |
| 013 | `hreflang_tags` | string | `field_013_automator.py` |
| 014 | `page_speed_desktop` | float | `field_014_automator.py` |
| 015 | `page_speed_mobile` | float | `field_015_automator.py` |
| 016 | `ssl_status` | bool | `field_016_automator.py` |
| 017 | `mobile_friendly` | bool | `field_017_automator.py` |
| 018 | `xml_sitemap_inclusion` | bool | `field_018_automator.py` |
| 019 | `breadcrumbs` | string | `field_019_automator.py` |
| 020 | `internal_link_health` | string | `field_020_automator.py` |

### Group B — Heading Structure & NLP (Fields 021-035)

| # | Field Key | Type | Computation |
|---|-----------|------|-------------|
| 021 | `h1_tag` | string | Extracted from `<h1>` or post title |
| 022 | `h2_tags_count` | int | Count of `<h2>` tags in HTML |
| 023 | `h3_tags_count` | int | Count of `<h3>` tags in HTML |
| 024 | `internal_links_count` | int | Count of relative `/` hrefs |
| 025 | `external_links_count` | int | Count of `http` hrefs |
| 026 | `keyword_density` | float | `(keyword_matches / total_words) × 100` |
| 027 | `lsi_keywords` | array | Generated: strategy, tips, checklist, examples, best |
| 028 | `content_length` | int | Character count of plain text |
| 029 | `readability_score` | float | `max(0, min(100, 100 - avg_sentence_len × 1.6))` |
| 030 | `image_alt_tags` | array | Extracted from `alt=""` attributes |
| 031 | `video_transcripts` | bool | True if video transcript content exists |
| 032 | `table_of_contents` | array | H2/H3 headings with level indicators |
| 033 | `last_updated` | string | ISO 8601 UTC timestamp |
| 034 | `word_count` | int | Regex word boundary count |
| 035 | `paragraph_count` | int | `<p>` tags or double-newline splits |

### Group C — Backlink & Authority Metrics (Fields 036-045)

| # | Field Key | Type | Default |
|---|-----------|------|---------|
| 036 | `backlink_count` | int | 120 |
| 037 | `referring_domains` | int | 35 |
| 038 | `domain_authority` | float | 45.0 |
| 039 | `page_authority` | float | 40.0 |
| 040 | `spam_score` | float | 8.5 |
| 041 | `social_shares` | int | 0 |
| 042 | `brand_mentions` | int | 0 |
| 043 | `citation_flow` | float | 38.0 |
| 044 | `trust_flow` | float | 34.0 |
| 045 | `topical_trust_flow` | float | 36.0 |

### Group D — Geo & Local SEO (Fields 046-053)

| # | Field Key | Type | Source |
|---|-----------|------|--------|
| 046 | `target_country` | string | From context `country` or "Global" |
| 047 | `target_city` | string | From context `city` |
| 048 | `target_language` | string | From context `language` or "en" |
| 049 | `geo_modifiers` | array | ["near me", "local", "best", city] |
| 050 | `local_keywords` | array | ["{focus} services", "{focus} agency", "{focus} {city}"] |
| 051 | `gmb_listing_id` | string | Google Business Profile ID |
| 052 | `local_citations` | int | Count of local citations |
| 053 | `area_served` | array | [city, country] |

### Group E — SERP Features (Fields 054-065)

| # | Field Key | Type |
|---|-----------|------|
| 054 | `featured_snippet` | bool |
| 055 | `people_also_ask` | array |
| 056 | `related_searches` | array |
| 057 | `image_pack` | bool |
| 058 | `video_pack` | bool |
| 059 | `news_box` | bool |
| 060 | `knowledge_panel` | bool |
| 061 | `site_links` | bool |
| 062 | `reviews_snippet` | bool |
| 063 | `shopping_results` | bool |
| 064 | `top_stories` | bool |
| 065 | `local_pack` | bool |

### Group F — User Engagement Analytics (Fields 066-075)

| # | Field Key | Type | Default |
|---|-----------|------|---------|
| 066 | `bounce_rate` | float | 45.0% |
| 067 | `time_on_page` | float | 180s |
| 068 | `pages_per_session` | float | 2.3 |
| 069 | `conversion_rate` | float | 2.5% |
| 070 | `exit_rate` | float | 38.0% |
| 071 | `scroll_depth` | float | 65.0% |
| 072 | `click_through_rate` | float | 3.8% |
| 073 | `mobile_traffic_percentage` | float | 62.0% |
| 074 | `returning_visitors` | float | 28.0% |
| 075 | `engagement_rate` | float | 58.0% |

### Group G — Competitor Intelligence (Fields 076-085)

| # | Field Key | Type | Default |
|---|-----------|------|---------|
| 076 | `competitor_rank` | int | 10 |
| 077 | `competitor_backlinks` | int | 250 |
| 078 | `competitor_content_gaps` | int | 14 |
| 079 | `competitor_keywords` | int | 320 |
| 080 | `competitor_traffic` | int | 14000 |
| 081 | `competitor_domain_authority` | float | 62.0 |
| 082 | `competitor_page_authority` | float | 55.0 |
| 083 | `competitor_social_engagement` | float | 47.0 |
| 084 | `competitor_ad_spend` | float | 1500.0 |
| 085 | `competitor_brand_mentions` | int | 80 |

### Group H — Content Quality Scoring (Fields 086-095)

| # | Field Key | Type | Computation |
|---|-----------|------|-------------|
| 086 | `content_freshness` | float | 72.0 (recency score) |
| 087 | `content_depth` | float | `min(100, word_count / 30)` |
| 088 | `content_uniqueness` | float | `(unique_words / total_words) × 100` |
| 089 | `content_quality_score` | float | 74.0 |
| 090 | `semantic_relevance` | float | 70.0 if keyword present, 40.0 otherwise |
| 091 | `topic_coverage` | float | 62.0 |
| 092 | `entity_coverage` | float | `min(100, entity_count × 10)` |
| 093 | `sentiment_score` | float | 0.1 (neutral) |
| 094 | `readability_grade` | float | Flesch-Kincaid: `0.39 × (words/sentences) + 6.0` |
| 095 | `engagement_potential` | float | 68.0 |

### Group I — Core Web Vitals (Fields 096-103)

| # | Field Key | Type | Default (ms) |
|---|-----------|------|--------------|
| 096 | `load_time` | float | 2400 |
| 097 | `first_contentful_paint` | float | 1300 |
| 098 | `largest_contentful_paint` | float | 2400 |
| 099 | `cumulative_layout_shift` | float | 0.08 |
| 100 | `first_input_delay` | float | 18 |
| 101 | `time_to_interactive` | float | 2600 |
| 102 | `server_response_time` | float | 420 |
| 103 | `core_web_vitals_score` | float | 79.0 |

### Group J — API & Platform Integrations (Fields 104-111)

| # | Field Key | Type | Structure |
|---|-----------|------|-----------|
| 104 | `ga4_metrics` | object | `{available: bool, sessions: int}` |
| 105 | `search_console_data` | object | `{available: bool, clicks: int}` |
| 106 | `google_ads_integration` | bool | Connected flag |
| 107 | `bing_webmaster_data` | object | `{available: bool, clicks: int}` |
| 108 | `brave_search_integration` | bool | Connected flag |
| 109 | `google_search_api_integration` | bool | Connected flag |
| 110 | `moz_integration` | bool | Connected flag |
| 111 | `majestic_integration` | bool | Connected flag |

### Group K — AI / ML Predictions (Fields 112-120)

| # | Field Key | Type | Output |
|---|-----------|------|--------|
| 112 | `ai_content_score` | float | 72.0 |
| 113 | `seo_prediction_score` | float | 76.0 |
| 114 | `trend_analysis` | object | `{trend: "stable", confidence: 0.65}` |
| 115 | `competitor_forecasting` | object | `{predicted_rank_change_30d: -2, confidence: 0.58}` |
| 116 | `keyword_difficulty_prediction` | float | 54.0 |
| 117 | `content_gap_analysis` | object | `{missing_topics: [], missing_count: 0}` |
| 118 | `backlink_opportunities` | array | ["Acquire links from topical industry publications"] |
| 119 | `rank_tracking_ai` | object | `{current_rank, predicted_30d_rank, confidence}` |
| 120 | `facebook_shares` | int | `social_shares × 0.4` |

### Group L — Social Signals (Fields 121-130)

| # | Field Key | Type |
|---|-----------|------|
| 121 | `twitter_shares` | int |
| 122 | `linkedin_shares` | int |
| 123 | `pinterest_shares` | int |
| 124 | `reddit_mentions` | int |
| 125 | `quora_mentions` | int |
| 126 | `forum_mentions` | int |
| 127 | `news_mentions` | int |
| 128 | `podcast_mentions` | int |
| 129 | `video_mentions` | int |
| 130 | `infographic_embeds` | int |

### Group M — Link Profile Granulars (Fields 131-145)

| # | Field Key | Type |
|---|-----------|------|
| 131 | `guest_post_links` | int |
| 132 | `editorial_links` | int |
| 133 | `directory_links` | int |
| 134 | `profile_links` | int |
| 135 | `comment_links` | int |
| 136 | `nofollow_links` | int |
| 137 | `dofollow_links` | int |
| 138 | `sponsored_links` | int |
| 139 | `ugc_links` | int |
| 140 | `sitewide_links` | int |
| 141 | `anchor_text_exact` | int |
| 142 | `anchor_text_partial` | int |
| 143 | `anchor_text_branded` | int |
| 144 | `anchor_text_naked` | int |
| 145 | `anchor_text_generic` | int |

### Group N — Domain & Infrastructure (Fields 146-160)

| # | Field Key | Type |
|---|-----------|------|
| 146 | `toxic_links` | int |
| 147 | `link_velocity` | int |
| 148 | `domain_age` | int |
| 149 | `domain_expiry` | string |
| 150 | `ssl_certificate` | bool |
| 151 | `ip_address` | string |
| 152 | `server_location` | string |
| 153 | `cdn_provider` | string |
| 154 | `cms_platform` | string |
| 155 | `theme_framework` | string |
| 156 | `plugin_count` | int |
| 157 | `js_errors` | int |
| 158 | `css_errors` | int |
| 159 | `html_errors` | int |
| 160 | `w3c_validation` | bool |

### Group O — Schema Types (Fields 161-170)

| # | Field Key | Type |
|---|-----------|------|
| 161 | `schema_types` | array |
| 162 | `faq_schema` | bool |
| 163 | `howto_schema` | bool |
| 164 | `recipe_schema` | bool |
| 165 | `job_posting_schema` | bool |
| 166 | `event_schema` | bool |
| 167 | `product_schema` | bool |
| 168 | `review_schema` | bool |
| 169 | `software_schema` | bool |
| 170 | `video_schema` | bool |

### Group P — Mobile & Progressive Web (Fields 171-176)

| # | Field Key | Type |
|---|-----------|------|
| 171 | `amp_validation` | bool |
| 172 | `pwa_status` | bool |
| 173 | `mobile_viewport` | bool |
| 174 | `touch_targets` | int |
| 175 | `font_sizes` | int |
| 176 | `interstitials` | bool |

### Group Q — Security Headers (Fields 177-185)

| # | Field Key | Type |
|---|-----------|------|
| 177 | `safe_browsing` | bool |
| 178 | `https_status` | bool |
| 179 | `mixed_content` | bool |
| 180 | `hsts_status` | bool |
| 181 | `x_frame_options` | string |
| 182 | `x_xss_protection` | string |
| 183 | `x_content_type_options` | string |
| 184 | `referrer_policy` | string |
| 185 | `content_security_policy` | string |

### Group R — Discovery & Manifest Files (Fields 186-196)

| # | Field Key | Type |
|---|-----------|------|
| 186 | `robots_txt` | bool |
| 187 | `sitemap_xml` | bool |
| 188 | `rss_feed` | bool |
| 189 | `atom_feed` | bool |
| 190 | `favicon` | bool |
| 191 | `apple_touch_icon` | bool |
| 192 | `manifest_json` | bool |
| 193 | `browserconfig_xml` | bool |
| 194 | `humans_txt` | bool |
| 195 | `ads_txt` | bool |
| 196 | `security_txt` | bool |

### Group S — Cryptographic & Identity (Fields 197-200)

| # | Field Key | Type |
|---|-----------|------|
| 197 | `pgp_key` | string |
| 198 | `ssh_key` | string |
| 199 | `bitcoin_address` | string |
| 200 | `ethereum_address` | string |

---

## Part 5 — Connection Summary Table

This table maps every major component to what feeds it and what it feeds.

| Component | Receives From | Sends To |
|-----------|--------------|----------|
| Phase 0 (Init) | User input (keyword, URL) | Phase 1 |
| Phase 1 (Keywords) | Phase 0 config | Phase 2, Phase 4, Phase 8 |
| Phase 2 (SERP) | Phase 1 keywords | Phase 3 (PAA → H2 questions) |
| Phase 3 (IA Architect) | Phase 2 PAA + focus keyword | Phase 10 (H2 list + citable blocks) |
| Phase 4 (Content Opt) | Phase 1 keywords + content | Phase 9 (BLUF, meta desc) |
| Phase 5 (Geo) | Phase 0 geo_locations | Fields 046-053 |
| Phase 6 (Schema) | Phase 3 structure | Fields 161-170 |
| Phase 7 (Backlinks) | Phase 0 target_url | Fields 036-045 |
| Phase 8 (Competitive) | Phase 1 keywords | Fields 076-085 |
| Phase 9 (Validation) | All prior phases | Phase 10 trigger, Fields 086-095 |
| TopicContext | Phase 1 keywords + Phase 2 PAA | Dynamic Prompt Engine |
| Base Instructions | Static rules | Dynamic Prompt Engine |
| Content Type Rules | Content type selection | Dynamic Prompt Engine |
| E-E-A-T Protocol | Static rules + scoring | Dynamic Prompt Engine |
| AI Avoidance | Static ban list | Dynamic Prompt Engine |
| Dynamic Prompt Engine | All 5 instruction nodes | Master Copywriter |
| Master Copywriter | DPE prompt + Phase 3 H2s | final_article.md + Fields 021-035 |
| 200-Field Deployer | All phases + content HTML | Complete SEO record payload |

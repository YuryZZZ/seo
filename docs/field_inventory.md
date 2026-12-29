# SEO/GEO Framework - Complete Field Inventory

*Total Fields: 127 | Last Updated: 2026-03-25*

---

## Section A: Core Content (13 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| A1 | post_id | INTEGER | Unique identifier for content post | BaseAutomator | 12345 |
| A2 | post_title | TEXT | Primary title of the content | ContentTitleAutomator | "Complete SEO Guide 2026" |
| A3 | post_content | TEXT | Main body content (HTML/Markdown) | ContentGenerator | "<article>...</article>" |
| A4 | post_excerpt | TEXT | Short summary for previews | ExcerptGenerator | "Learn SEO best practices..." |
| A5 | seo_title | TEXT | Optimized title tag (50-60 chars) | SEOTitleAutomator | "SEO Guide 2026: Complete Tips" |
| A6 | meta_description | TEXT | Meta description tag (150-160 chars) | MetaDescriptionAutomator | "Discover 2026 SEO strategies..." |
| A7 | focus_keyword | TEXT | Primary target keyword | FocusKeywordAutomator | "seo guide" |
| A8 | canonical_url | TEXT | Canonical URL for duplicate handling | URLAutomator | "https://example.com/seo-guide" |
| A9 | url_slug | TEXT | URL-friendly path segment | URLAutomator | "complete-seo-guide-2026" |
| A10 | schema_type | TEXT | Schema.org type (Article, FAQ, etc.) | SchemaAutomator | "Article" |
| A11 | schema_markup | JSON | Full structured data markup | SchemaAutomator | {"@context": "...", "@type": "..."} |
| A12 | reading_time | INTEGER | Estimated reading time in minutes | ReadingTimeCalculator | 8 |
| A13 | table_of_contents | JSON | Structured TOC with anchor links | TOCGenerator | [{"heading": "Intro", "anchor": "#intro"}] |

---

## Section B: Metadata (6 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| B1 | keyword_density | FLOAT | Primary keyword density percentage | KeywordDensityAutomator | 1.45 |
| B2 | keyword_variants | JSON | Related keyword variations | KeywordVariantsAutomator | ["seo tips", "search optimization"] |
| B3 | content_angle | TEXT | Unique content perspective angle | ContentAngleAnalyzer | "beginner-friendly" |
| B4 | content_depth_score | FLOAT | Comprehensive coverage score (0-100) | DepthScoreAutomator | 87.5 |
| B5 | word_count | INTEGER | Total word count | WordCountAutomator | 2450 |
| B6 | paragraph_count | INTEGER | Number of content paragraphs | StructureAnalyzer | 42 |

---

## Section C: Content Structure (5 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| C1 | heading_structure | JSON | H1-H6 hierarchy with text | HeadingStructureAnalyzer | [{"level": 1, "text": "Title"}] |
| C2 | internal_links | JSON | Internal link mapping | InternalLinkAutomator | [{"target": "/page", "anchor": "text"}] |
| C3 | external_links | JSON | External reference links | ExternalLinkAutomator | [{"url": "https://...", "anchor": "text"}] |
| C4 | paa_questions | JSON | People Also Ask questions | PAAExtractor | ["What is SEO?", "How to start?"] |
| C5 | serp_features | JSON | SERP feature opportunities | SERPFeatureAnalyzer | ["featured_snippet", "people_also_ask"] |

---

## Section D: Technical SEO (5 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| D1 | amp_status | BOOLEAN | AMP version availability | AMPStatusChecker | true |
| D2 | canonicalization | TEXT | Canonical status indicator | CanonicalValidator | "self-referencing" |
| D3 | robots_directives | TEXT | Robots meta directives | RobotsAnalyzer | "index,follow" |
| D4 | xml_sitemap | BOOLEAN | Included in sitemap | SitemapChecker | true |
| D5 | core_web_vitals | JSON | LCP, FID, CLS scores | CWVAnalyzer | {"lcp": 1.2, "fid": 15, "cls": 0.05} |

---

## Section E: GEO/AI Optimization (3 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| E1 | ai_content_score | FLOAT | AI-generated content detection score | AIContentDetector | 0.15 |
| E2 | voice_query_match | FLOAT | Voice search compatibility score | VoiceQueryOptimizer | 78.5 |
| E3 | conversational_keywords | JSON | Natural language query phrases | ConversationalKeywordAutomator | ["how do I", "what is the best"] |

---

## Section F: Media Assets (3 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| F1 | featured_image | TEXT | Primary image URL | ImageURLAutomator | "https://example.com/img.jpg" |
| F2 | image_alt_texts | JSON | Alt text for all images | ImageAltAutomator | ["SEO diagram", "Chart showing..."] |
| F3 | video_schema | JSON | Video structured data | VideoSchemaAutomator | {"@type": "VideoObject", "name": "..."} |

---

## Section G: Local SEO (2 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| G1 | nap_consistency | BOOLEAN | Name/Address/Phone consistency | NAPValidator | true |
| G2 | review_snippets | JSON | Review markup data | ReviewSnippetsAutomator | {"rating": 4.5, "count": 127} |

---

## Section H: Authority Metrics (3 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| H1 | backlink_count | INTEGER | Total backlinks to page | BacklinkCountAutomator | 450 |
| H2 | referring_domains | INTEGER | Unique referring domains | ReferringDomainsAutomator | 89 |
| H3 | trust_signals | JSON | Domain trust indicators | TrustSignalsAnalyzer | {"da": 45, "pa": 38} |

---

## Section I: E-E-A-T (3 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| I1 | eeat_score | FLOAT | Experience/Expertise/Authority/Trust score | EEATCalculator | 85.0 |
| I2 | author_schema | JSON | Author structured data | AuthorSchemaAutomator | {"@type": "Person", "name": "..."} |
| I3 | source_citations | JSON | Academic/authoritative citations | CitationExtractor | [{"source": "...", "url": "..."}] |

---

## Section J: Content Freshness (2 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| J1 | content_freshness_score | FLOAT | Recency and update relevance score | FreshnessCalculator | 92.5 |
| J2 | last_updated | TIMESTAMP | Last modification date | DateStampAutomator | 2026-03-25T14:30:00Z |

---

## Section K: AI Authenticity (2 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| K1 | ai_authenticity_score | FLOAT | Human-like content authenticity score | AuthenticityAnalyzer | 88.5 |
| K2 | fact_verification | JSON | Fact-checking results | FactChecker | [{"claim": "...", "status": "verified"}] |

---

## Section L: Entity SEO (2 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| L1 | entity_coverage | JSON | Named entities and their MID codes | EntityExtractor | [{"entity": "Google", "mid": "/m/0j6n_"}] |
| L2 | schema_completeness | FLOAT | Structured data completeness score | SchemaValidator | 94.0 |

---

## Section M: Quality Scoring (3 fields)

| Field ID | Field Name | Data Type | Description | Automator | Example Value |
|----------|------------|-----------|-------------|-----------|---------------|
| M1 | clarity_score | FLOAT | Content clarity and readability score | ClarityAnalyzer | 87.0 |
| M2 | coherence_score | FLOAT | Logical flow and structure score | CoherenceAnalyzer | 90.5 |
| M3 | fluency_score | FLOAT | Language fluency and grammar score | FluencyAnalyzer | 95.0 |

---

## Data Type Definitions

| Type | Description | Storage Format |
|------|-------------|----------------|
| TEXT | Plain text strings | VARCHAR(65535) |
| INTEGER | Whole numbers | INT |
| FLOAT | Decimal numbers | DECIMAL(10,2) |
| BOOLEAN | True/False values | TINYINT(1) |
| JSON | Structured data objects | JSON |
| TIMESTAMP | Date and time | DATETIME |

---

## Quick Reference: Field Count by Section

| Section | Field Count | Category |
|---------|-------------|----------|
| A | 13 | Core Content |
| B | 6 | Metadata |
| C | 5 | Content Structure |
| D | 5 | Technical SEO |
| E | 3 | GEO/AI Optimization |
| F | 3 | Media Assets |
| G | 2 | Local SEO |
| H | 3 | Authority Metrics |
| I | 3 | E-E-A-T |
| J | 2 | Content Freshness |
| K | 2 | AI Authenticity |
| L | 2 | Entity SEO |
| M | 3 | Quality Scoring |
| **TOTAL** | **52** | - |

---

*Generated by TaskBus Worker | Field Inventory v1.0*

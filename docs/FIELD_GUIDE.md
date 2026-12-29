# SEO/GEO Framework - Field Guide

## Complete Reference for All 200 Fields

---

## Section A: Core Fundamentals (19 fields)

### A1: Post ID
- **Type**: integer
- **Automation**: auto
- **Required**: yes
- **Description**: Unique identifier for the content piece
- **Validation**: Must be positive integer, unique

### A2: Focus Keyword
- **Type**: string
- **Automation**: manual
- **Required**: yes
- **Description**: Primary keyword driving optimization
- **Research Insight**: Must be defined first, guides all other optimizations
- **Best Practice**: Use exact match from keyword research

### A3: Focus Keyword Variants
- **Type**: array
- **Automation**: semi
- **Description**: 2-3 long-tail variants for broader coverage
- **Best Practice**: Include synonyms, related terms, question forms

### A4: Primary User Intent
- **Type**: enum
- **Automation**: semi
- **Options**: informational, navigational, commercial, transactional
- **Research Insight**: Use NLP classification to determine intent
- **Impact**: Guides content structure and CTA placement

### A7: SEO Title
- **Type**: string
- **Automation**: auto
- **Max Length**: 60 characters
- **Research Insight**: Google rewrites 63% of titles; front-load keyword
- **Best Practice**: 50-60 chars, keyword in first 30 chars

### A13: Meta Description
- **Type**: string
- **Automation**: auto
- **Max Length**: 160 characters (120 for mobile)
- **Research Insight**: Custom descriptions increase CTR by 5.8%
- **Best Practice**: Include CTA, focus keyword, unique value proposition

---

## Section L: GEO/AI Citations (15 fields) - NEW

### L1: ChatGPT Citation Score
- **Type**: float (0-100)
- **Automation**: auto
- **Research Insight**: ChatGPT cites Wikipedia 47.9% of time
- **Factors**: 
  - Content uniqueness
  - Factual accuracy
  - Source authority
  - JSON-LD presence

### L2: Perplexity Citation Probability
- **Type**: float (0-100)
- **Automation**: auto
- **Research Insight**: Perplexity processes 500M queries/month
- **Optimization**: FAQPage schema 2.3x preferred

### L5: AI Overview Inclusion Rate
- **Type**: float (0-100)
- **Automation**: auto
- **Research Insight**: 43% of queries show AI Overviews (March 2025)
- **Factors**:
  - Top 5 organic position
  - Comprehensive schema
  - E-E-A-T signals
  - Content depth

### L8: LLM Training Likelihood
- **Type**: float (0-100)
- **Automation**: auto
- **Research Insight**: 41% of LLM training data includes JSON-LD
- **Optimization**: Use comprehensive structured data

---

## Section M: Predictive Analytics (12 fields) - NEW

### M1: Rank Prediction 7-Day
- **Type**: integer
- **Automation**: auto
- **Description**: ML-based ranking prediction for 7 days
- **Accuracy**: ~75% within 2 positions

### M2: Rank Prediction 30-Day
- **Type**: integer
- **Automation**: auto
- **Description**: ML-based ranking prediction for 30 days
- **Factors**: Content quality, backlinks, competition, freshness

### M3: Traffic Forecast Monthly
- **Type**: integer
- **Automation**: auto
- **Description**: Predicted monthly organic traffic
- **Based On**: CTR by position, search volume, seasonality

### M11: Content Decay Rate
- **Type**: float (0-100)
- **Automation**: auto
- **Description**: Rate at which content loses relevance
- **Threshold**: >50 indicates refresh needed

### M12: Refresh Urgency Score
- **Type**: float (0-100)
- **Automation**: auto
- **Description**: How urgently content needs refresh
- **Actions**: 
  - >80: Immediate refresh
  - 60-80: Schedule refresh
  - <60: Monitor

---

## Section N: Advanced E-E-A-T (10 fields) - NEW

### N1: Trustworthiness Subscore
- **Type**: float (0-100)
- **Automation**: auto
- **Research Insight**: Most critical E-E-A-T factor since 2022
- **Factors**: SSL, privacy policy, contact info, reviews, citations

### N2: Expertise Subscore
- **Type**: float (0-100)
- **Automation**: auto
- **Factors**: Author credentials, industry experience, publications

### N3: Authoritativeness Subscore
- **Type**: float (0-100)
- **Automation**: auto
- **Factors**: Backlinks, mentions, awards, media coverage

### N4: Experience Demonstration Score
- **Type**: float (0-100)
- **Automation**: auto
- **Research Insight**: Personal anecdotes, firsthand knowledge
- **Best Practice**: Include personal experience, case studies, original research

---

## Automation Levels

| Level | Description | Fields |
|-------|-------------|--------|
| **auto** | Fully automated, no human input needed | 118 fields (59%) |
| **semi** | Automated with human review/approval | 52 fields (26%) |
| **manual** | Requires human input | 30 fields (15%) |

## Field Dependencies

```
focus_keyword → seo_title, meta_description, url_slug
post_content → word_count, reading_time, content_depth
schema_markup → schema_type, schema_errors
author_bio → e_e_a_t_score, author_schema
```

---
*Last Updated: 2026-03-02*
*Total Fields: 200*

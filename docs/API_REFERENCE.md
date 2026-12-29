# SEO/GEO Framework API Reference

## Overview

The SEO/GEO Framework provides a comprehensive API for optimizing content for search engines and AI-powered search (GEO - Generative Engine Optimization).

## Core Modules

### Orchestrator (`src/orchestrator.py`)

```python
from src.orchestrator import SEOGEOOrchestrator

orchestrator = SEOGEOOrchestrator()
result = orchestrator.process_content(content_data)
```

### Field Automators (`src/automation/field_automators/`)

Each of the 200 fields has a dedicated automator:

```python
from src.automation.field_automators.field_001_post_id import PostIDAutomator

automator = PostIDAutomator()
value = automator.automate(content)
is_valid = automator.validate(value)
score = automator.score(value)
```

### Validators (`src/validation/`)

```python
from src.validation.field_validator import FieldValidator

validator = FieldValidator()
overall_score, results = validator.validate_all(content)
```

### Scorers (`src/scoring/`)

```python
from src.scoring.seo_scorer import SEOScorer

scorer = SEOScorer()
breakdown = scorer.calculate_score(content)
print(f"Overall: {breakdown.overall_score}")
print(f"Technical: {breakdown.technical_score}")
```

### Predictors (`src/prediction/`)

```python
from src.prediction.rank_predictor import RankPredictor

predictor = RankPredictor()
prediction = predictor.predict(content, historical_data)
print(f"7-day prediction: {prediction.predicted_7day}")
```

## Field Reference

### Section A - Core Fundamentals (19 fields)

| ID | Field | Type | Automation |
|----|-------|------|------------|
| A1 | post_id | integer | auto |
| A2 | focus_keyword | string | manual |
| A3 | focus_keyword_variants | array | semi |
| A4 | primary_user_intent | enum | semi |
| A5 | secondary_user_intent | array | manual |
| A6 | content_cluster_mapping | object | semi |
| A7 | seo_title | string | auto |
| A8 | post_title_h1 | string | auto |
| A9 | url_slug | string | auto |
| A10 | canonical_url | url | auto |
| A11 | permalink | url | auto |
| A12 | post_status_format | object | auto |
| A13 | publication_date | datetime | auto |
| A14 | language_hreflang | string | semi |
| A15 | content_history_note | text | manual |
| A16 | keyword_difficulty_score | float | auto |
| A17 | topical_authority_score | float | auto |
| A18 | ctr_prediction_score | float | auto |
| A19 | content_freshness_score | float | auto |

### Section L - GEO/AI Citations (15 fields) - NEW

| ID | Field | Type | Research Insight |
|----|-------|------|------------------|
| L1 | chatgpt_citation_score | float | ChatGPT cites Wikipedia 47.9% |
| L2 | perplexity_citation_probability | float | 500M queries/month |
| L3 | claude_citation_score | float | Anthropic's Claude |
| L4 | gemini_citation_score | float | Google Gemini |
| L5 | ai_overview_inclusion_rate | float | 43% of queries show AI Overviews |
| L6 | citation_source_diversity | float | Multiple sources increase citations |
| L7 | ai_snippet_capture_rate | float | Featured snippet → AI citation |
| L8 | llm_training_likelihood | float | 41% of training includes JSON-LD |
| L9 | knowledge_panel_trigger_score | float | Entity disambiguation |
| L10 | entity_recognition_confidence | float | NER accuracy |
| L11 | semantic_coherence_score | float | Topic consistency |
| L12 | factual_accuracy_score | float | Fact verification |
| L13 | source_credibility_weight | float | Authority signals |
| L14 | citation_velocity | float | Citation growth rate |
| L15 | ai_answer_coverage | float | Coverage in AI responses |

## Validation Gates

### Gate 1: Helpful Content
- **Check**: Self-assessment against Google guidelines
- **Passing**: Score >= 7/10

### Gate 2: Schema Fidelity
- **Check**: JSON-LD matches visible DOM content
- **Passing**: 1:1 correspondence, no hidden schema

### Gate 3: E-E-A-T Signals
- **Check**: Experience, Expertise, Authoritativeness, Trustworthiness
- **Passing**: Score >= 70/100

### Gate 4: Core Web Vitals
- **Check**: LCP, INP, CLS metrics
- **Passing**: LCP < 2.5s, INP < 200ms, CLS < 0.1

## Error Codes

| Code | Description |
|------|-------------|
| E001 | Required field missing |
| E002 | Type validation failed |
| E003 | Value out of range |
| E004 | Schema validation error |
| E005 | E-E-A-T score below threshold |

## Rate Limits

| API | Limit |
|-----|-------|
| Google Custom Search | 100 queries/day |
| Brave Search | Based on plan |
| Tavily | Based on plan |
| Perplexity | Based on plan |
| GLM Search | Based on plan |

## Service Contracts and Cost Model

The framework now tracks service integration structure in three artifacts:

- `contracts.yaml`: semantic request/response/retry/auth contracts per service
- `services.yaml`: service inventory (owner, tier, dependencies, required env)
- `cost_model.yaml`: billing units, budget guardrails, and budget-status thresholds

Code-level access is available via:

```python
from src.apis.service_registry import (
    get_service_contract,
    estimate_service_cost,
    enforce_service_budget,
)

contract = get_service_contract("perplexity_search")
estimated = estimate_service_cost("perplexity_search", 100)
event = enforce_service_budget("perplexity_search", 1)
```

Budget status values: `ok`, `warning`, `critical`, `hard_stop`.
At `hard_stop`, tier-2 services are blocked by guardrail policy.

For shared HTTP clients (`src/api_client.py`), pass `cost_units` per request:

```python
result = client.get("/search", params={"q": "seo"}, cost_units=1)
```

### Costs/Contracts Framework Command

```bash
python cli.py framework-costs-contracts --base-url https://example.com
```

Outputs:
- `output/costs_contracts_framework.json`
- `docs/COSTS_CONTRACTS_SITE_STRUCTURE.md`

### Costs/Contracts Drafts Command

```bash
python cli.py framework-costs-contracts-drafts --base-url https://example.com
```

Outputs:
- `output/site/**/index.md` page drafts
- `output/site/_manifest.json`

---
*Last Updated: 2026-03-03*

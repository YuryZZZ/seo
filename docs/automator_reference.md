# SEO/GEO Automator Reference

## Overview
The SEO/GEO Framework provides 200+ field automators across 13 sections for comprehensive content optimization.

## Base Classes

### BaseAutomator
Abstract base class for all automators.

```python
from src.automators.base_automator import BaseAutomator, AutomationResult

class MyAutomator(BaseAutomator):
    def run(self, content: str, **kwargs) -> AutomationResult:
        # Implementation
        return AutomationResult(
            success=True,
            field_name="my_field",
            value="generated_value",
            confidence=0.95,
            metadata={},
            errors=[]
        )
```

### AutomationResult
```python
@dataclass
class AutomationResult:
    success: bool
    field_name: str
    value: Any
    confidence: float
    metadata: Dict[str, Any]
    errors: List[str]
```

## Section A: Core Content (8 automators)

### KeywordDensityAutomator
- **Field**: `keyword_density`
- **Input**: `post_content`, `focus_keyword`
- **Output**: `float` (0.0-1.0)
- **Description**: Calculates keyword density in content

### SlugAutomator
- **Field**: `url_slug`
- **Input**: `post_title`
- **Output**: `str` (URL-safe slug)
- **Description**: Generates SEO-friendly URL slug

### SEOTitleAutomator
- **Field**: `seo_title`
- **Input**: `post_title`, `focus_keyword`
- **Output**: `str` (optimized title)
- **Description**: Optimizes title for SEO

### MetaDescriptionAutomator
- **Field**: `meta_description`
- **Input**: `post_excerpt`, `focus_keyword`
- **Output**: `str` (155 chars max)
- **Description**: Generates meta description

## Section B: Content Strategy (2 automators)

### ContentGapAutomator
- **Field**: `content_gaps`
- **Input**: `post_content`, `focus_keyword`
- **Output**: `List[str]`
- **Description**: Identifies content gaps vs competitors

### TopicClusterAutomator
- **Field**: `topic_cluster`
- **Input**: `post_content`, `focus_keyword`
- **Output**: `Dict[str, List[str]]`
- **Description**: Groups related topics

## Section C: Content Structure (14 automators)

### HeadingAutomator
- **Field**: `heading_structure`
- **Input**: `post_content`
- **Output**: `Dict[int, List[str]]`
- **Description**: Analyzes H1-H6 heading hierarchy

### InternalLinkingAutomator
- **Field**: `internal_links`
- **Input**: `post_content`
- **Output**: `List[Dict]`
- **Description**: Suggests internal link opportunities

### TableOfContentsAutomator
- **Field**: `table_of_contents`
- **Input**: `post_content`
- **Output**: `str` (HTML TOC)
- **Description**: Generates table of contents

### PA Automator
- **Field**: `paa_questions`
- **Input**: `focus_keyword`
- **Output**: `List[str]`
- **Description**: People Also Ask questions

## Section D: Technical SEO (7 automators)

### CanonicalURLAutomator
- **Field**: `canonical_url`
- **Input**: `post_url`
- **Output**: `str`
- **Description**: Sets canonical URL

### RobotsDirectivesAutomator
- **Field**: `robots_directives`
- **Input**: `post_meta`
- **Output**: `str` (robots directive)
- **Description**: Generates robots meta

### SchemaMarkupAutomator
- **Field**: `schema_markup`
- **Input**: `post_content`, `schema_type`
- **Output**: `str` (JSON-LD)
- **Description**: Generates structured data

### XMLSitemapAutomator
- **Field**: `sitemap_entry`
- **Input**: `post_url`, `lastmod`
- **Output**: `str` (XML)
- **Description**: Generates sitemap entry

## Section E: GEO/AI Optimization (4 automators)

### VoiceSearchAutomator
- **Field**: `voice_query_match`
- **Input**: `post_content`
- **Output**: `float` (0.0-1.0)
- **Description**: Scores voice search compatibility

### AIContentDetectorAutomator
- **Field**: `ai_content_score`
- **Input**: `post_content`
- **Output**: `float` (0.0-1.0)
- **Description**: Detects AI-generated content

### AIOverviewEligibilityAutomator
- **Field**: `ai_overview_eligible`
- **Input**: `post_content`
- **Output**: `bool`
- **Description**: Checks AI Overview eligibility

### ConversationalKeywordAutomator
- **Field**: `conversational_keywords`
- **Input**: `post_content`
- **Output**: `List[str]`
- **Description**: Extracts conversational phrases

## Section F: Media (5 automators)

### AltTextAutomator
- **Field**: `image_alt_texts`
- **Input**: `images`, `post_content`
- **Output**: `Dict[str, str]`
- **Description**: Generates alt text for images

### FeaturedImageAutomator
- **Field**: `featured_image_seo`
- **Input**: `featured_image`
- **Output**: `Dict`
- **Description**: Optimizes featured image

### VideoAutomator
- **Field**: `video_schema`
- **Input**: `video_url`
- **Output**: `str` (JSON-LD)
- **Description**: Generates video schema

## Section G: Local SEO (2 automators)

### NAPValidatorAutomator
- **Field**: `nap_consistency`
- **Input**: `business_info`
- **Output**: `ValidationResult`
- **Description**: Validates Name-Address-Phone

### ReviewSnippetAutomator
- **Field**: `review_snippets`
- **Input**: `business_info`
- **Output**: `str` (JSON-LD)
- **Description**: Generates review schema

## Section H: Authority (4 automators)

### BacklinkAutomator
- **Field**: `backlink_count`
- **Input**: `post_url`
- **Output**: `int`
- **Description**: Counts backlinks

### TrustAutomator
- **Field**: `trust_signals`
- **Input**: `post_content`
- **Output**: `List[str]`
- **Description**: Identifies trust signals

### AuthorityAutomator
- **Field**: `authority_score`
- **Input**: `post_url`
- **Output**: `float`
- **Description**: Calculates authority score

## Section I: E-E-A-T (3 automators)

### SourceCitationAutomator
- **Field**: `source_citations`
- **Input**: `post_content`
- **Output**: `List[str]`
- **Description**: Extracts and validates citations

### TrustSignalAutomator
- **Field**: `trust_signals`
- **Input**: `post_content`
- **Output**: `List[str]`
- **Description**: Identifies E-E-A-T signals

### EEATAutomator
- **Field**: `eeat_score`
- **Input**: `post_content`, `author_info`
- **Output**: `float`
- **Description**: Calculates E-E-A-T score

## Section J: Freshness (1 automator)

### FreshnessCheckerAutomator
- **Field**: `content_freshness_score`
- **Input**: `post_date`, `post_content`
- **Output**: `float`
- **Description**: Scores content freshness

## Section K: AI Authenticity (3 automators)

### A IAuthenticityScoreAutomator
- **Field**: `ai_authenticity_score`
- **Input**: `post_content`
- **Output**: `float`
- **Description**: Scores human-like authenticity

### FactVerificationAutomator
- **Field**: `fact_verification`
- **Input**: `post_content`
- **Output**: `List[Dict]`
- **Description**: Verifies factual claims

### AuthorPersonaAutomator
- **Field**: `author_persona_consistency`
- **Input**: `post_content`, `author_profile`
- **Output**: `float`
- **Description**: Checks persona consistency

## Section L: Entity SEO (3 automators)

### EntitySchemaAutomator
- **Field**: `entity_coverage`
- **Input**: `post_content`
- **Output**: `Dict`
- **Description**: Extracts named entities

### LocalBusinessAutomator
- **Field**: `local_business_schema`
- **Input**: `business_info`
- **Output**: `str` (JSON-LD)
- **Description**: Generates local business schema

### OrganizationSchemaAutomator
- **Field**: `organization_schema`
- **Input**: `org_info`
- **Output**: `str` (JSON-LD)
- **Description**: Generates organization schema

## Section M: Quality Scoring (5 automators)

### ClarityScorerAutomator
- **Field**: `clarity_score`
- **Input**: `post_content`
- **Output**: `float`
- **Description**: Scores content clarity

### CoherenceScorerAutomator
- **Field**: `coherence_score`
- **Input**: `post_content`
- **Output**: `float`
- **Description**: Scores content coherence

### FluencyScorerAutomator
- **Field**: `fluency_score`
- **Input**: `post_content`
- **Output**: `float`
- **Description**: Scores content fluency

### RelevanceScorerAutomator
- **Field**: `relevance_score`
- **Input**: `post_content`, `focus_keyword`
- **Output**: `float`
- **Description**: Scores keyword relevance

### FactualAccuracyScorerAutomator
- **Field**: `factual_accuracy_score`
- **Input**: `post_content`
- **Output**: `float`
- **Description**: Scores factual accuracy

## Usage Examples

### Using Master Registry
```python
from src.automation.master_registry import master_registry

# Get stats
stats = master_registry.get_automation_stats()
print(f"Coverage: {stats['coverage_percentage']}%")

# Automate single field
result = master_registry.automate_field("A7", {"post_title": "My Title"})
print(f"Generated: {result.value}")

# Automate multiple fields
results = master_registry.automate_all({
    "post_title": "Test",
    "post_content": "Content..."
}, field_ids=["A7", "A9", "B1"])
```

### Using Workflow Engine
```python
from src.automation.workflow_engine import WorkflowEngine, PipelineStep

engine = WorkflowEngine()

# Register pipeline
steps = [
    PipelineStep("seo_title", SEOTitleAutomator()),
    PipelineStep("slug", SlugAutomator(), depends_on=["seo_title"]),
    PipelineStep("meta", MetaDescriptionAutomator(), depends_on=["seo_title"])
]
engine.register_pipeline("basic_seo", steps)

# Execute
state = engine.execute("basic_seo", {"post_title": "My Post"})
```

## Error Handling
All automators return `AutomationResult` with:
- `success: bool` - Whether automation succeeded
- `errors: List[str]` - Any errors encountered
- `confidence: float` - Confidence in generated value (0.0-1.0)

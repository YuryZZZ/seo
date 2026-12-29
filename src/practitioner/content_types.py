"""
SEO/GEO Practitioner OS - Content Type Templates

Implements content type-specific structure requirements and validation.
Based on json_file.txt specification.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from enum import Enum


class ContentType(str, Enum):
    """Supported content types."""
    ARTICLE = "article"
    BLOG_POST = "blog_post"
    HOW_TO_GUIDE = "how_to_guide"
    PRODUCT_REVIEW = "product_review"
    FAQ = "faq"
    COMPARISON = "comparison"
    PILLAR_CONTENT = "pillar_content"
    NEWS = "news"
    LANDING_PAGE = "landing_page"


class Intent(str, Enum):
    """User intent types."""
    INFORMATIONAL = "informational"
    NAVIGATIONAL = "navigational"
    TRANSACTIONAL = "transactional"
    COMMERCIAL_INVESTIGATION = "commercial_investigation"


@dataclass
class StructureRequirements:
    """Structure requirements for a content type."""
    bluf_required: bool = True
    bluf_word_count_min: int = 75
    bluf_word_count_max: int = 150
    h2_min: int = 4
    h2_max: int = 8
    h3_depth: str = "optional"  # required, optional, none
    conclusion_required: bool = True
    cta_recommended: bool = False
    # How-to specific
    prerequisites_required: bool = False
    steps_format: str = "paragraph"  # numbered, paragraph
    steps_min: int = 0
    steps_max: int = 0
    troubleshooting_required: bool = False
    # Review specific
    methodology_required: bool = False
    pros_cons_format: str = "paragraph"  # table, paragraph
    # FAQ specific
    categories_min: int = 0
    qa_pairs_min: int = 0
    qa_pairs_max: int = 0
    # Comparison specific
    comparison_table_required: bool = False
    verdict_required: bool = False
    # Pillar specific
    table_of_contents_required: bool = False
    cluster_links_min: int = 0
    # News specific
    dateline_required: bool = False
    lead_5w_required: bool = False  # who, what, when, where, why
    # Landing page specific
    hero_section_required: bool = False
    value_proposition_required: bool = False
    cta_count: str = "single"  # single, multiple


@dataclass
class WordCountLimits:
    """Word count limits for a content type."""
    min: int = 1500
    max: int = 3000
    optimal: int = 2000


@dataclass
class ContentTypeTemplate:
    """Template for a specific content type."""
    content_type: ContentType
    applicable_intents: List[Intent]
    structure_requirements: StructureRequirements
    word_count_limits: WordCountLimits
    schema_allowed: List[str]
    rich_result_eligibility: List[str]
    required_elements: List[str]
    optional_elements: List[str] = field(default_factory=list)
    eligibility_warning: str = ""
    disclosure_requirements: List[str] = field(default_factory=list)
    review_methodology_required: bool = False


# Define all content type templates
CONTENT_TYPE_TEMPLATES: Dict[ContentType, ContentTypeTemplate] = {
    ContentType.ARTICLE: ContentTypeTemplate(
        content_type=ContentType.ARTICLE,
        applicable_intents=[Intent.INFORMATIONAL, Intent.COMMERCIAL_INVESTIGATION],
        structure_requirements=StructureRequirements(
            bluf_required=True,
            h2_min=4, h2_max=8,
            conclusion_required=True,
            cta_recommended=True
        ),
        word_count_limits=WordCountLimits(min=1500, max=3000, optimal=2000),
        schema_allowed=["Article", "BlogPosting", "none"],
        rich_result_eligibility=["Article (if site eligible)"],
        required_elements=["title", "meta_description", "bluf_section", "conclusion_section", "citations"],
        optional_elements=["comparison_table", "expert_quote"]
    ),
    
    ContentType.BLOG_POST: ContentTypeTemplate(
        content_type=ContentType.BLOG_POST,
        applicable_intents=[Intent.INFORMATIONAL, Intent.NAVIGATIONAL],
        structure_requirements=StructureRequirements(
            bluf_required=True,
            h2_min=3, h2_max=6,
            conclusion_required=False
        ),
        word_count_limits=WordCountLimits(min=1200, max=2500, optimal=1600),
        schema_allowed=["BlogPosting", "none"],
        rich_result_eligibility=[],
        required_elements=["title", "meta_description", "bluf_section"]
    ),
    
    ContentType.HOW_TO_GUIDE: ContentTypeTemplate(
        content_type=ContentType.HOW_TO_GUIDE,
        applicable_intents=[Intent.TRANSACTIONAL, Intent.INFORMATIONAL],
        structure_requirements=StructureRequirements(
            bluf_required=True,
            h2_min=4, h2_max=8,
            prerequisites_required=True,
            steps_format="numbered",
            steps_min=3, steps_max=20,
            troubleshooting_required=True
        ),
        word_count_limits=WordCountLimits(min=2000, max=4000, optimal=2500),
        schema_allowed=["HowTo", "none"],
        rich_result_eligibility=["HowTo (strict guidelines)"],
        required_elements=["title", "meta_description", "bluf_section", "step_by_step_formatting", 
                          "required_tools_list", "troubleshooting_section"]
    ),
    
    ContentType.PRODUCT_REVIEW: ContentTypeTemplate(
        content_type=ContentType.PRODUCT_REVIEW,
        applicable_intents=[Intent.COMMERCIAL_INVESTIGATION, Intent.TRANSACTIONAL],
        structure_requirements=StructureRequirements(
            bluf_required=True,
            h2_min=4, h2_max=8,
            methodology_required=True,
            pros_cons_format="table"
        ),
        word_count_limits=WordCountLimits(min=1500, max=3000, optimal=2200),
        schema_allowed=["Review", "Product", "none"],
        rich_result_eligibility=["Review snippets"],
        required_elements=["title", "meta_description", "bluf_verdict", "pros_and_cons_table", 
                          "testing_methodology", "affiliate_disclosure"],
        disclosure_requirements=["affiliate", "sponsored"],
        review_methodology_required=True
    ),
    
    ContentType.FAQ: ContentTypeTemplate(
        content_type=ContentType.FAQ,
        applicable_intents=[Intent.INFORMATIONAL],
        structure_requirements=StructureRequirements(
            bluf_required=False,
            h2_min=1, h2_max=5,
            categories_min=1,
            qa_pairs_min=5, qa_pairs_max=15
        ),
        word_count_limits=WordCountLimits(min=800, max=2000, optimal=1200),
        schema_allowed=["FAQPage", "none"],
        rich_result_eligibility=["Restricted to gov/health"],
        required_elements=["title", "meta_description", "faq_section"],
        eligibility_warning="FAQ rich results only available for government and health authority sites per Google guidelines"
    ),
    
    ContentType.COMPARISON: ContentTypeTemplate(
        content_type=ContentType.COMPARISON,
        applicable_intents=[Intent.COMMERCIAL_INVESTIGATION],
        structure_requirements=StructureRequirements(
            bluf_required=True,
            h2_min=4, h2_max=8,
            comparison_table_required=True,
            verdict_required=True
        ),
        word_count_limits=WordCountLimits(min=1500, max=3500, optimal=2500),
        schema_allowed=["Article", "none"],
        rich_result_eligibility=[],
        required_elements=["title", "meta_description", "bluf_section", "comparison_table", "verdict"]
    ),
    
    ContentType.PILLAR_CONTENT: ContentTypeTemplate(
        content_type=ContentType.PILLAR_CONTENT,
        applicable_intents=[Intent.INFORMATIONAL],
        structure_requirements=StructureRequirements(
            bluf_required=True,
            h2_min=8, h2_max=15,
            table_of_contents_required=True,
            cluster_links_min=3
        ),
        word_count_limits=WordCountLimits(min=3500, max=7000, optimal=5000),
        schema_allowed=["Article", "none"],
        rich_result_eligibility=[],
        required_elements=["title", "meta_description", "table_of_contents", "bluf_section", "cluster_internal_links"]
    ),
    
    ContentType.NEWS: ContentTypeTemplate(
        content_type=ContentType.NEWS,
        applicable_intents=[Intent.INFORMATIONAL, Intent.NAVIGATIONAL],
        structure_requirements=StructureRequirements(
            bluf_required=False,
            h2_min=2, h2_max=4,
            conclusion_required=False,
            dateline_required=True,
            lead_5w_required=True
        ),
        word_count_limits=WordCountLimits(min=500, max=1000, optimal=750),
        schema_allowed=["NewsArticle", "none"],
        rich_result_eligibility=["Top stories carousel (if eligible)"],
        required_elements=["title", "meta_description", "dateline", "citation_sources"]
    ),
    
    ContentType.LANDING_PAGE: ContentTypeTemplate(
        content_type=ContentType.LANDING_PAGE,
        applicable_intents=[Intent.TRANSACTIONAL, Intent.COMMERCIAL_INVESTIGATION],
        structure_requirements=StructureRequirements(
            bluf_required=False,
            h2_min=2, h2_max=5,
            hero_section_required=True,
            value_proposition_required=True,
            cta_count="multiple"
        ),
        word_count_limits=WordCountLimits(min=800, max=1500, optimal=1200),
        schema_allowed=["Product", "LocalBusiness", "Service", "none"],
        rich_result_eligibility=[],
        required_elements=["title", "meta_description", "cta", "value_proposition"]
    ),
}


def get_content_type_template(content_type: str) -> ContentTypeTemplate:
    """Get template for a content type."""
    ct = ContentType(content_type) if content_type in [e.value for e in ContentType] else ContentType.ARTICLE
    return CONTENT_TYPE_TEMPLATES.get(ct, CONTENT_TYPE_TEMPLATES[ContentType.ARTICLE])


def validate_content_type_structure(
    content_type: str,
    outline: Any,
    site_category: str = None
) -> Dict[str, Any]:
    """Validate outline against content type requirements."""
    template = get_content_type_template(content_type)
    errors = []
    warnings = []
    
    # Check H2 count
    h2_count = len(outline.h2_sections) if hasattr(outline, 'h2_sections') else 0
    if h2_count < template.structure_requirements.h2_min:
        errors.append(f"Insufficient H2 sections: {h2_count} (minimum: {template.structure_requirements.h2_min})")
    elif h2_count > template.structure_requirements.h2_max:
        warnings.append(f"Too many H2 sections: {h2_count} (maximum: {template.structure_requirements.h2_max})")
    
    # Check BLUF
    if template.structure_requirements.bluf_required:
        if not hasattr(outline, 'bluf_section') or not outline.bluf_section:
            errors.append("BLUF section required but missing")
    
    # Check FAQ eligibility
    if content_type == "faq" and site_category:
        if site_category not in ["government", "health"]:
            warnings.append(template.eligibility_warning)
    
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "template": template
    }

"""
SEO/GEO Framework - Core Schema Definition
80+ columns across 10 groups for comprehensive SEO optimization
"""

from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from datetime import datetime


@dataclass
class CoreColumns:
    """Core 80 columns schema for SEO/GEO Framework"""
    
    # A. WordPress Core (10 fields)
    post_id: int
    post_title: str
    post_content: str
    post_excerpt: Optional[str] = None
    post_status: str = "draft"
    post_type: str = "post"
    post_date: Optional[datetime] = None
    post_modified: Optional[datetime] = None
    post_author: Optional[int] = None
    post_parent: Optional[int] = None
    
    # B. Basic SEO Metadata (8 fields)
    seo_title: Optional[str] = None
    meta_description: Optional[str] = None
    focus_keyword: Optional[str] = None
    canonical_url: Optional[str] = None
    url_slug: Optional[str] = None
    schema_type: Optional[str] = None
    schema_markup: Optional[Dict[str, Any]] = None
    robots_meta: str = "index,follow"
    
    # C. Content Structure (7 fields)
    h1_heading: Optional[str] = None
    h2_headings: List[str] = field(default_factory=list)
    h3_headings: List[str] = field(default_factory=list)
    word_count: int = 0
    paragraph_count: int = 0
    image_count: int = 0
    internal_links_count: int = 0
    
    # D. SERP Research (8 fields)
    serp_snapshot_raw: Optional[Dict[str, Any]] = None
    paa_extraction: List[str] = field(default_factory=list)
    competitor_missing_gaps: List[str] = field(default_factory=list)
    top10_avg_word_count: Optional[int] = None
    top10_common_topics: List[str] = field(default_factory=list)
    featured_snippet_type: Optional[str] = None
    serp_features_present: List[str] = field(default_factory=list)
    search_intent: Optional[str] = None
    
    # E. Entity & Knowledge Graph (7 fields)
    primary_entity_mid: Optional[str] = None
    about_schema_urls: List[str] = field(default_factory=list)
    mentions_schema_urls: List[str] = field(default_factory=list)
    entity_salience_scores: Dict[str, float] = field(default_factory=dict)
    kg_description: Optional[str] = None
    entity_types: List[str] = field(default_factory=list)
    related_entities: List[str] = field(default_factory=list)
    
    # F. Passage Optimization (6 fields)
    bluf_paragraph: Optional[str] = None
    snippet_bait_block: Optional[str] = None
    faq_schema_json: Optional[Dict[str, Any]] = None
    table_of_contents: Optional[str] = None
    key_takeaways: List[str] = field(default_factory=list)
    passage_indexing_blocks: List[Dict[str, str]] = field(default_factory=list)
    
    # G. Multimedia & Assets (6 fields)
    featured_image_url: Optional[str] = None
    featured_image_alt: Optional[str] = None
    gallery_images: List[Dict[str, str]] = field(default_factory=list)
    video_embeds: List[str] = field(default_factory=list)
    infographic_url: Optional[str] = None
    media_optimization_score: float = 0.0
    
    # H. Internal Architecture (7 fields)
    category_primary: Optional[str] = None
    categories_all: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    breadcrumb_path: Optional[str] = None
    related_posts: List[int] = field(default_factory=list)
    cornerstone_content: bool = False
    content_cluster_id: Optional[str] = None
    
    # I. External Signals (8 fields)
    backlink_count: int = 0
    referring_domains: int = 0
    domain_authority: Optional[float] = None
    page_authority: Optional[float] = None
    social_shares_total: int = 0
    social_shares_breakdown: Dict[str, int] = field(default_factory=dict)
    brand_mentions: int = 0
    citation_sources: List[str] = field(default_factory=list)
    
    # J. Performance & Technical (8 fields)
    page_speed_score: Optional[float] = None
    core_web_vitals_lcp: Optional[float] = None
    core_web_vitals_fid: Optional[float] = None
    core_web_vitals_cls: Optional[float] = None
    mobile_friendly: bool = True
    https_enabled: bool = True
    structured_data_valid: bool = False
    indexability_status: str = "indexable"
    
    # K. AI/Automation Metadata (5 fields)
    ai_generated_sections: List[str] = field(default_factory=list)
    automation_confidence_score: float = 0.0
    human_review_required: bool = True
    last_auto_update: Optional[datetime] = None
    automation_version: str = "1.0.0"


@dataclass
class ExtendedColumns:
    """Extended columns for advanced SEO features"""
    
    # Advanced Analytics
    organic_traffic_30d: int = 0
    avg_position: Optional[float] = None
    click_through_rate: Optional[float] = None
    impressions_30d: int = 0
    
    # Content Quality
    readability_score: Optional[float] = None
    sentiment_score: Optional[float] = None
    expertise_score: Optional[float] = None
    trustworthiness_score: Optional[float] = None
    
    # Competitive Intelligence
    competitor_gap_score: Optional[float] = None
    unique_value_proposition: Optional[str] = None
    content_differentiation: List[str] = field(default_factory=list)
    
    # Conversion Optimization
    cta_present: bool = False
    cta_text: Optional[str] = None
    conversion_goal: Optional[str] = None
    lead_magnet_url: Optional[str] = None


class SchemaValidator:
    """Validates SEO/GEO schema compliance"""
    
    @staticmethod
    def validate_core_columns(data: CoreColumns) -> Dict[str, Any]:
        """Validate core columns data"""
        errors = []
        warnings = []
        
        # Required field validation
        if not data.post_id:
            errors.append("post_id is required")
        if not data.post_title:
            errors.append("post_title is required")
        if not data.post_content:
            errors.append("post_content is required")
            
        # SEO validation
        if data.seo_title and len(data.seo_title) > 60:
            warnings.append("seo_title exceeds 60 characters")
        if data.meta_description and len(data.meta_description) > 160:
            warnings.append("meta_description exceeds 160 characters")
            
        # Content structure validation
        if data.word_count < 300:
            warnings.append("word_count below recommended minimum (300)")
            
        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings
        }
    
    @staticmethod
    def get_completeness_score(data: CoreColumns) -> float:
        """Calculate schema completeness score (0-100)"""
        total_fields = 80
        filled_fields = 0
        
        for field_name, field_value in data.__dict__.items():
            if field_value is not None:
                if isinstance(field_value, (list, dict)):
                    if len(field_value) > 0:
                        filled_fields += 1
                elif isinstance(field_value, (str, int, float)):
                    if field_value:
                        filled_fields += 1
                else:
                    filled_fields += 1
                    
        return (filled_fields / total_fields) * 100


if __name__ == "__main__":
    # Example usage
    core = CoreColumns(
        post_id=1,
        post_title="Example SEO Article",
        post_content="This is example content for SEO optimization.",
        seo_title="Example SEO Article - Best Practices 2024",
        meta_description="Learn SEO best practices with this comprehensive guide.",
        focus_keyword="seo best practices"
    )
    
    validator = SchemaValidator()
    validation_result = validator.validate_core_columns(core)
    completeness = validator.get_completeness_score(core)
    
    print(f"Validation: {validation_result}")
    print(f"Completeness: {completeness:.2f}%")

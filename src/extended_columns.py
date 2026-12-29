from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any
from datetime import datetime

@dataclass
class ResearchGroup:
    """GROUP 1 - research"""
    serp_snapshot_raw: Optional[Dict[str, Any]] = None
    paa_extraction: List[str] = field(default_factory=list)
    competitor_missing_gaps: List[str] = field(default_factory=list)
    information_gain_directive: Optional[str] = None
    authoritative_sources_list: List[str] = field(default_factory=list)
    ai_overview_quote_target: Optional[str] = None
    search_intent_classification: Optional[str] = None
    target_geo_locations: List[str] = field(default_factory=list)

@dataclass
class EntitiesKgGroup:
    """GROUP 2 - entities_kg"""
    primary_entity_mid: Optional[str] = None
    supporting_entity_mids: List[str] = field(default_factory=list)
    about_schema_urls: List[str] = field(default_factory=list)
    mentions_schema_urls: List[str] = field(default_factory=list)
    entity_density_score: Optional[float] = None
    semantic_salience_map: Dict[str, float] = field(default_factory=dict)
    knowledge_panel_trigger_risk: Optional[float] = None
    brand_entity_association: Optional[str] = None

@dataclass
class PassageOptimizationGroup:
    """GROUP 3 - passage_optimization"""
    bluf_paragraph: Optional[str] = None
    citable_blocks_list: List[str] = field(default_factory=list)
    markdown_tables_inventory: List[str] = field(default_factory=list)
    bulleted_lists_inventory: List[str] = field(default_factory=list)
    snippet_bait_blocks: List[str] = field(default_factory=list)
    h2_question_ratio: Optional[float] = None
    bolded_entity_count: int = 0
    paragraph_length_max: int = 0

@dataclass
class MediaGroup:
    """GROUP 4 - media"""
    image_generation_prompts: List[str] = field(default_factory=list)
    seo_filenames_generated: List[str] = field(default_factory=list)
    landing_page_relevance_score: Optional[float] = None
    video_script_draft: Optional[str] = None
    video_srt_payload: Optional[str] = None
    youtube_thumbnail_url: Optional[str] = None
    image_width_validation_array: List[int] = field(default_factory=list)
    contextual_image_placement_map: Dict[str, str] = field(default_factory=dict)

@dataclass
class SchemaGroup:
    """GROUP 5 - schema"""
    schema_validation_report: Optional[Dict[str, Any]] = None
    visible_content_schema_map: Dict[str, str] = field(default_factory=dict)
    video_object_schema: Optional[Dict[str, Any]] = None
    article_schema_compiled: Optional[Dict[str, Any]] = None
    faq_page_schema_compiled: Optional[Dict[str, Any]] = None
    person_schema_compiled: Optional[Dict[str, Any]] = None
    item_list_schema_compiled: Optional[Dict[str, Any]] = None
    publisher_organization_schema: Optional[Dict[str, Any]] = None

@dataclass
class InternalLinkingGroup:
    """GROUP 6 - internal_linking"""
    hub_spoke_graph_edges: List[Dict[str, str]] = field(default_factory=list)
    anchor_text_strategy: Optional[Dict[str, str]] = None
    breadcrumb_jsonld: Optional[Dict[str, Any]] = None
    inbound_internal_links_count: int = 0
    orphan_page_risk: bool = False
    contextual_link_placement: List[Dict[str, str]] = field(default_factory=list)
    silo_category_match: Optional[str] = None
    link_velocity_ratio: Optional[float] = None

@dataclass
class SyndicationGroup:
    """GROUP 7 - syndication"""
    pinterest_api_payloads: List[Dict[str, Any]] = field(default_factory=list)
    pinterest_publish_status: Optional[str] = None
    linkedin_canonical_payload: Optional[Dict[str, Any]] = None
    youtube_captions_api_payload: Optional[Dict[str, Any]] = None
    utm_templates_used: List[str] = field(default_factory=list)
    generated_backlink_urls: List[str] = field(default_factory=list)
    medium_syndication_payload: Optional[Dict[str, Any]] = None
    x_thread_payload: List[Dict[str, Any]] = field(default_factory=list)

@dataclass
class AnalyticsIterationGroup:
    """GROUP 8 - analytics_iteration"""
    gsc_schema_mapping: Optional[Dict[str, Any]] = None
    ga4_event_triggers: List[Dict[str, str]] = field(default_factory=list)
    refresh_trigger_date: Optional[datetime] = None
    traffic_drop_threshold: Optional[float] = None
    prune_merge_decision: Optional[str] = None
    target_conversion_event: Optional[str] = None
    bounce_rate_benchmark: Optional[float] = None
    ai_overview_citation_tracked: bool = False

@dataclass
class QaComplianceGroup:
    """GROUP 9 - qa_compliance"""
    helpful_content_checklist_pass: bool = False
    plagiarism_duplication_score: Optional[float] = None
    factuality_risk_flag: bool = False
    policy_violation_check: Optional[Dict[str, Any]] = None
    ai_watermark_detected: bool = False
    broken_links_report: List[str] = field(default_factory=list)
    schema_visibility_violation_flag: bool = False
    accessibility_alt_text_pass: bool = False

@dataclass
class ExperimentationGroup:
    """GROUP 10 - experimentation"""
    exif_gps_data_injection: Optional[Dict[str, Any]] = None
    ab_test_title_variants: List[str] = field(default_factory=list)
    experimental_schema_types: List[str] = field(default_factory=list)
    ai_overview_hack_flags: List[str] = field(default_factory=list)
    local_seo_keyword_modifiers: List[str] = field(default_factory=list)
    engagement_bait_questions: List[str] = field(default_factory=list)
    discover_mode_config: Optional[Dict[str, Any]] = None
    author_persona_testing: Optional[str] = None

@dataclass
class ExtendedColumns:
    """
    Composition of all 10 SEO/GEO framework extended column groups.
    Contains 80+ fields specifically designed for modern Search Generative Experience (SGE),
    AI Overviews, and deep entity/knowledge graph optimization.
    """
    research: ResearchGroup = field(default_factory=ResearchGroup)
    entities_kg: EntitiesKgGroup = field(default_factory=EntitiesKgGroup)
    passage_optimization: PassageOptimizationGroup = field(default_factory=PassageOptimizationGroup)
    media: MediaGroup = field(default_factory=MediaGroup)
    schema: SchemaGroup = field(default_factory=SchemaGroup)
    internal_linking: InternalLinkingGroup = field(default_factory=InternalLinkingGroup)
    syndication: SyndicationGroup = field(default_factory=SyndicationGroup)
    analytics_iteration: AnalyticsIterationGroup = field(default_factory=AnalyticsIterationGroup)
    qa_compliance: QaComplianceGroup = field(default_factory=QaComplianceGroup)
    experimentation: ExperimentationGroup = field(default_factory=ExperimentationGroup)

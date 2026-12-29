"""
Schema module for SEO/GEO Framework.
Provides core columns, extended columns, and validation utilities.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any, Set
from enum import Enum


class ColumnType(Enum):
    CORE = "core"
    EXTENDED = "extended"


@dataclass
class CoreColumns:
    CORE_COLUMNS: List[str] = field(
        default_factory=lambda: [
            "post_id",
            "post_title",
            "post_content",
            "post_excerpt",
            "seo_title",
            "meta_description",
            "focus_keyword",
            "canonical_url",
            "url_slug",
            "schema_type",
            "schema_markup",
            "h1_tag",
            "word_count",
            "reading_time_minutes",
            "target_audience_persona",
            "content_type",
            "primary_category",
            "secondary_categories",
            "publish_date",
            "last_modified_date",
            "author_name",
            "author_bio_url",
            "internal_link_count",
            "external_link_count",
            "image_count",
            "video_count",
            "faq_section_count",
            "table_count",
            "list_count",
            "blockquote_count",
            "ai_generated_flag",
            "ai_tell_count",
            "content_freshness_score",
            "cornerstone_flag",
            "pillar_page_url",
            "cluster_pages",
            "redirect_type",
            "http_status_code",
            "page_load_time_ms",
            "mobile_friendly_flag",
            "cwv_lcp_score",
            "cwv_fid_score",
            "cwv_cls_score",
            "indexability_status",
            "robots_directive",
            "canonical_tag",
            "hreflang_tags",
            "og_title",
            "og_description",
            "og_image_url",
            "twitter_card_type",
            "twitter_title",
            "twitter_description",
            "twitter_image_url",
            "alternate_titles",
            "meta_keywords_legacy",
            "breadcrumb_path",
            "sitemap_priority",
            "sitemap_changefreq",
            "last_crawled_date",
            "crawl_status",
            "index_status",
            "page_authority_score",
            "domain_authority_score",
            "backlink_count",
            "referring_domains_count",
            "social_share_count",
            "engagement_score",
            "conversion_rate",
            "bounce_rate",
            "avg_time_on_page",
            "impressions_count",
            "clicks_count",
            "ctr_percentage",
            "average_position",
            "keyword_rankings",
            "featured_snippet_flag",
            "paa_presence_flag",
            "image_pack_flag",
            "video_carousel_flag",
            "local_pack_flag",
        ]
    )


@dataclass
class ExtendedColumns:
    GROUPS: Dict[str, List[str]] = field(
        default_factory=lambda: {
            "research": [
                "serp_snapshot_raw",
                "paa_extraction",
                "competitor_missing_gaps",
                "information_gain_directive",
                "authoritative_sources_list",
                "ai_overview_quote_target",
                "search_intent_classification",
                "target_geo_locations",
            ],
            "entities_kg": [
                "primary_entity_mid",
                "supporting_entity_mids",
                "about_schema_urls",
                "mentions_schema_urls",
                "entity_density_score",
                "semantic_salience_map",
                "knowledge_panel_trigger_risk",
                "brand_entity_association",
            ],
            "passage_optimization": [
                "bluf_paragraph",
                "citable_blocks_list",
                "markdown_tables_inventory",
                "bulleted_lists_inventory",
                "snippet_bait_blocks",
                "h2_question_ratio",
                "bolded_entity_count",
                "paragraph_length_max",
            ],
            "media": [
                "image_generation_prompts",
                "seo_filenames_generated",
                "landing_page_relevance_score",
                "video_script_draft",
                "video_srt_payload",
                "youtube_thumbnail_url",
                "image_width_validation_array",
                "contextual_image_placement_map",
            ],
            "schema": [
                "schema_validation_report",
                "visible_content_schema_map",
                "video_object_schema",
                "article_schema_compiled",
                "faq_page_schema_compiled",
                "person_schema_compiled",
                "item_list_schema_compiled",
                "publisher_organization_schema",
            ],
            "internal_linking": [
                "hub_spoke_graph_edges",
                "anchor_text_strategy",
                "breadcrumb_jsonld",
                "inbound_internal_links_count",
                "orphan_page_risk",
                "contextual_link_placement",
                "silo_category_match",
                "link_velocity_ratio",
            ],
            "syndication": [
                "pinterest_api_payloads",
                "pinterest_publish_status",
                "linkedin_canonical_payload",
                "youtube_captions_api_payload",
                "utm_templates_used",
                "generated_backlink_urls",
                "medium_syndication_payload",
                "x_thread_payload",
            ],
            "analytics_iteration": [
                "gsc_schema_mapping",
                "ga4_event_triggers",
                "refresh_trigger_date",
                "traffic_drop_threshold",
                "prune_merge_decision",
                "target_conversion_event",
                "bounce_rate_benchmark",
                "ai_overview_citation_tracked",
            ],
            "backlinks": [
                "backlink_source_domains",
                "anchor_text_distribution",
                "do_follow_ratio",
                "toxic_backlink_count",
                "disavow_file_entries",
                "competitor_backlink_gap",
                "link_acquisition_velocity",
                "referring_ip_diversity",
            ],
            "technical": [
                "core_web_vitals_report",
                "mobile_usability_issues",
                "structured_data_errors",
                "crawl_budget_efficiency",
                "internal_redirect_chains",
                "server_response_codes",
                "render_blocking_resources",
                "javascript_bloat_score",
            ],
        }
    )


@dataclass
class ColumnGroups:
    RESEARCH: str = "research"
    ENTITIES_KG: str = "entities_kg"
    PASSAGE_OPTIMIZATION: str = "passage_optimization"
    MEDIA: str = "media"
    SCHEMA: str = "schema"
    INTERNAL_LINKING: str = "internal_linking"
    SYNDICATION: str = "syndication"
    ANALYTICS_ITERATION: str = "analytics_iteration"
    BACKLINKS: str = "backlinks"
    TECHNICAL: str = "technical"


_core_columns_instance = CoreColumns()
_extended_columns_instance = ExtendedColumns()


def get_core_columns() -> List[str]:
    return _core_columns_instance.CORE_COLUMNS.copy()


def get_extended_columns() -> Dict[str, List[str]]:
    return {k: v.copy() for k, v in _extended_columns_instance.GROUPS.items()}


def get_all_extended_column_names() -> List[str]:
    all_cols = []
    for cols in _extended_columns_instance.GROUPS.values():
        all_cols.extend(cols)
    return all_cols


def validate_column(column_name: str) -> bool:
    core_cols = set(_core_columns_instance.CORE_COLUMNS)
    extended_cols = set(get_all_extended_column_names())
    return column_name in core_cols or column_name in extended_cols


def get_column_type(column_name: str) -> Optional[ColumnType]:
    if column_name in _core_columns_instance.CORE_COLUMNS:
        return ColumnType.CORE
    if column_name in get_all_extended_column_names():
        return ColumnType.EXTENDED
    return None


def get_column_group(column_name: str) -> Optional[str]:
    for group, columns in _extended_columns_instance.GROUPS.items():
        if column_name in columns:
            return group
    return None


def get_columns_by_group(group_name: str) -> List[str]:
    return _extended_columns_instance.GROUPS.get(group_name, []).copy()


def get_total_column_count() -> int:
    return len(_core_columns_instance.CORE_COLUMNS) + len(get_all_extended_column_names())

"""
SEO Test Fixtures Package.

Provides comprehensive pytest fixtures for SEO testing including:
- SERP (Search Engine Results Page) fixtures
- Schema.org structured data fixtures
- Content analysis fixtures
- Mock responses and sample data generators
"""
from .serp_fixtures import (
    google_serp_result,
    bing_serp_result,
    serp_response_page,
    serp_feature_snapshot,
    keyword_ranking_data,
    competitor_serp_entry,
    serp_analysis_result,
)
from .schema_fixtures import (
    article_schema,
    product_schema,
    local_business_schema,
    faq_schema,
    how_to_schema,
    breadcrumb_schema,
    organization_schema,
    person_schema,
    event_schema,
    recipe_schema,
    review_schema,
    video_object_schema,
    aggregate_rating_schema,
)
from .content_fixtures import (
    sample_html_page,
    sample_blog_post,
    sample_product_page,
    meta_tags_data,
    heading_structure,
    image_alt_data,
    internal_links_data,
    content_analysis_result,
    readability_metrics,
    keyword_density_data,
)

__all__ = [
    # SERP fixtures
    "google_serp_result",
    "bing_serp_result",
    "serp_response_page",
    "serp_feature_snapshot",
    "keyword_ranking_data",
    "competitor_serp_entry",
    "serp_analysis_result",
    # Schema fixtures
    "article_schema",
    "product_schema",
    "local_business_schema",
    "faq_schema",
    "how_to_schema",
    "breadcrumb_schema",
    "organization_schema",
    "person_schema",
    "event_schema",
    "recipe_schema",
    "review_schema",
    "video_object_schema",
    "aggregate_rating_schema",
    # Content fixtures
    "sample_html_page",
    "sample_blog_post",
    "sample_product_page",
    "meta_tags_data",
    "heading_structure",
    "image_alt_data",
    "internal_links_data",
    "content_analysis_result",
    "readability_metrics",
    "keyword_density_data",
]

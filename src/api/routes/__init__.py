from fastapi import FastAPI
from .health import router as health_router
from .jobs import router as jobs_router
from .agents import router as agents_router
from .framework import router as framework_router
from .pseo import router as pseo_router
from .analytics import router as analytics_router
from .ab_testing import router as ab_testing_router
from .decay import router as decay_router
from .automation import router as automation_router
from .webhooks import router as webhooks_router
from .audit import router as audit_router
from .cannibalization import router as cannibalization_router
from .competitors import competitors_router
from .internal_links import links_router
from .schemas_validation import schemas_router
from .outlines import outlines_router
from .sitemaps import sitemaps_router
from .eeat import eeat_router
from .geo import geo_router
from .cwv import router as cwv_router
from .indexnow import router as indexnow_router
from .hreflang import router as hreflang_router
from .crawler_logs import router as crawler_logs_router
from .serp_volatility import router as serp_volatility_router
from .backlinks import router as backlinks_router
from .redirects import router as redirects_router
from .rep import router as rep_router
from .canonical import router as canonical_router
from .cdn import router as cdn_router
from .mobile import router as mobile_router
from .edge_prerender import edge_prerender_router
from .dom_rendering import dom_rendering_router
from .pagerank import router as pagerank_router
from .geo_optimizer import router as geo_optimizer_router
from .information_gain import router as information_gain_router
from .serp_preview import router as serp_preview_router
from .inp_loaf import router as inp_loaf_router
from .entity_embedding import router as entity_embedding_router
from .server_timing import router as server_timing_router
from .sitemap import router as sitemap_router
from .image_optimizer import router as image_optimizer_router
from .local_seo import router as local_seo_router
from .video_seo import router as video_seo_router
from .paa import router as paa_router
from .content_gap import content_gap_router
from .content_creator import content_creator_router
from .validation import validation_router
from .orchestration import router as orchestration_router
from .voice_search import router as voice_search_router
from .visual_search import router as visual_search_router
from .ecommerce_seo import router as ecommerce_seo_router
from .news_seo import router as news_seo_router
from .podcast_seo import router as podcast_seo_router
from .local_preload import router as local_preload_router

__all__ = [
    "podcast_seo_router",
    "local_preload_router",
    "news_seo_router",
    "ecommerce_seo_router",
    "visual_search_router",
    "voice_search_router",
    "orchestration_router",

    "health_router",
    "jobs_router",
    "agents_router",
    "framework_router",
    "pseo_router",
    "analytics_router",
    "ab_testing_router",
    "decay_router",
    "automation_router",
    "webhooks_router",
    "audit_router",
    "cannibalization_router",
    "competitors_router",
    "links_router",
    "schemas_router",
    "outlines_router",
    "sitemaps_router",
    "eeat_router",
    "geo_router",
    "cwv_router",
    "indexnow_router",
    "hreflang_router",
    "crawler_logs_router",
    "serp_volatility_router",
    "backlinks_router",
    "redirects_router",
    "rep_router",
    "canonical_router",
    "cdn_router",
    "mobile_router",
    "edge_prerender_router",
    "dom_rendering_router",
    "pagerank_router",
    "geo_optimizer_router",
    "information_gain_router",
    "serp_preview_router",
    "inp_loaf_router",
    "entity_embedding_router",
    "server_timing_router",
    "sitemap_router",
    "image_optimizer_router",
    "local_seo_router",
    "video_seo_router",
    "paa_router",
    "content_gap_router",
    "content_creator_router",
    "validation_router",
    "include_routers",
]


def include_routers(app: FastAPI):
    """Include all API routers in the FastAPI application."""
    app.include_router(health_router)
    app.include_router(jobs_router)
    app.include_router(agents_router)
    app.include_router(framework_router)
    app.include_router(pseo_router)
    app.include_router(analytics_router)
    app.include_router(ab_testing_router)
    app.include_router(decay_router)
    app.include_router(automation_router)
    app.include_router(webhooks_router)
    app.include_router(audit_router)
    app.include_router(cannibalization_router)
    app.include_router(competitors_router)
    app.include_router(links_router)
    app.include_router(schemas_router)
    app.include_router(outlines_router)
    app.include_router(sitemaps_router)
    app.include_router(sitemap_router)
    app.include_router(eeat_router)
    app.include_router(geo_router)
    app.include_router(cwv_router)
    app.include_router(indexnow_router)
    app.include_router(hreflang_router)
    app.include_router(crawler_logs_router)
    app.include_router(serp_volatility_router)
    app.include_router(backlinks_router)
    app.include_router(redirects_router)
    app.include_router(rep_router)
    app.include_router(canonical_router)
    app.include_router(cdn_router)
    app.include_router(mobile_router)
    app.include_router(edge_prerender_router)
    app.include_router(dom_rendering_router)
    app.include_router(pagerank_router)
    app.include_router(geo_optimizer_router)
    app.include_router(information_gain_router)
    app.include_router(serp_preview_router)
    app.include_router(inp_loaf_router)
    app.include_router(entity_embedding_router)
    app.include_router(server_timing_router)
    app.include_router(image_optimizer_router)
    app.include_router(local_seo_router)
    app.include_router(video_seo_router)
    app.include_router(paa_router)
    app.include_router(content_gap_router)
    app.include_router(content_creator_router)
    app.include_router(validation_router)
    app.include_router(orchestration_router)
    app.include_router(voice_search_router)
    app.include_router(visual_search_router)
    app.include_router(ecommerce_seo_router)
    app.include_router(news_seo_router)
    app.include_router(podcast_seo_router)
    app.include_router(local_preload_router)







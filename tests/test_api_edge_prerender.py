"""Unit and Integration tests for Edge / CDN Dynamic Prerendering & Anti-Cloaking Crawler Routing (TASK-099)."""

from unittest.mock import patch
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.edge_prerender_engine import EdgePrerenderEngine
from src.api.routes.edge_prerender import edge_prerender_router
from src.api.schemas import (
    BotDetectionRequest,
    BotDetectionResponse,
    CloakingRiskBand,
    ContentParityRequest,
    ContentParityResponse,
    CrawlerCategory,
    EdgePlatform,
    EdgePrerenderCatalogResponse,
    EdgeRuleGenerateRequest,
    EdgeRuleGenerateResponse,
    PrerenderAction,
    PrerenderDecisionRequest,
    PrerenderDecisionResponse,
)


@pytest.fixture
def client() -> TestClient:
    """FastAPI TestClient fixture with edge_prerender_router mounted."""
    app = FastAPI()
    app.include_router(edge_prerender_router)
    return TestClient(app)


# =============================================================================
# Unit Tests for EdgePrerenderEngine
# =============================================================================

class TestEdgePrerenderEngineUnit:
    """Unit test suite for EdgePrerenderEngine logic."""

    def test_detect_search_engine_bots(self):
        """Verify standard search engine spiders are correctly identified."""
        spiders = [
            ("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", "Googlebot"),
            ("Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)", "Bingbot"),
            ("Mozilla/5.0 (compatible; YandexBot/3.0; +http://yandex.com/bots)", "YandexBot"),
            ("Baiduspider+(+http://www.baidu.com/search/spider.htm)", "Baiduspider"),
            ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_10_1) AppleWebKit/600.2.5 (KHTML, like Gecko) Version/8.0.2 Safari/600.2.5 (Applebot/0.1; +http://www.apple.com/go/applebot)", "Applebot"),
            ("DuckDuckBot/1.0; (+http://duckduckgo.com/duckduckbot.html)", "DuckDuckBot"),
            ("Sogou web spider/4.0(+http://www.sogou.com/docs/help/webspider.htm)", "Sogou Spider"),
            ("SeznamBot/3.2 (+http://napoveda.seznam.cz/en/seznambot-intro/)", "SeznamBot"),
            ("Yeti/1.1 (http://naver.me/bot)", "Naver Yeti"),
        ]

        for ua, expected_name in spiders:
            res = EdgePrerenderEngine.detect_bot(ua)
            assert res.is_bot is True
            assert res.category == CrawlerCategory.SEARCH_ENGINE
            assert res.should_prerender is True
            assert res.bot_name == expected_name
            assert res.confidence == 1.0

    def test_detect_ai_crawlers(self):
        """Verify LLM and GenAI search/training crawlers are classified as AI_CRAWLER."""
        ai_bots = [
            ("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.0; +https://openai.com/gptbot)", "GPTBot"),
            ("Mozilla/5.0 AppleWebKit/537.36 (compatible; ChatGPT-User/1.0; +https://openai.com/bot)", "ChatGPT-User"),
            ("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)", "ClaudeBot"),
            ("Mozilla/5.0 (compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)", "PerplexityBot"),
            ("Bytespider; spider-feedback@bytedance.com", "Bytespider"),
            ("CCBot/2.0 (https://commoncrawl.org/faq/)", "CCBot"),
            ("Google-Extended (https://developers.google.com/search/docs/crawling-indexing/overview-google-crawlers)", "Google-Extended"),
        ]

        for ua, expected_name in ai_bots:
            res = EdgePrerenderEngine.detect_bot(ua)
            assert res.is_bot is True
            assert res.category == CrawlerCategory.AI_CRAWLER
            assert res.should_prerender is True
            assert res.bot_name == expected_name
            assert res.confidence == 1.0

    def test_detect_social_preview_bots(self):
        """Verify social media rich preview unfurlers are identified."""
        social_bots = [
            ("Twitterbot/1.0", "Twitterbot"),
            ("facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)", "Facebook External Hit"),
            ("LinkedInBot/1.0 (compatible; Mozilla/5.0; Apache-HttpClient +http://www.linkedin.com)", "LinkedInBot"),
            ("Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)", "Slackbot"),
            ("TelegramBot (like TwitterBot)", "TelegramBot"),
            ("WhatsApp/2.21.12.21 A", "WhatsApp"),
            ("Pinterest/0.2 (+http://www.pinterest.com/bot.html)", "PinterestBot"),
            ("Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)", "Discordbot"),
        ]

        for ua, expected_name in social_bots:
            res = EdgePrerenderEngine.detect_bot(ua)
            assert res.is_bot is True
            assert res.category == CrawlerCategory.SOCIAL_PREVIEW
            assert res.should_prerender is True
            assert res.bot_name == expected_name

    def test_detect_seo_audit_bots(self):
        """Verify SEO tooling spiders are categorized as SEO_AUDIT."""
        seo_bots = [
            ("Mozilla/5.0 (compatible; AhrefsBot/7.0; +http://ahrefs.com/robot/)", "AhrefsBot"),
            ("Mozilla/5.0 (compatible; SemrushBot/7~bl; +http://www.semrush.com/bot.html)", "SemrushBot"),
            ("Mozilla/5.0 (compatible; DotBot/1.2; +https://opensiteexplorer.org/dotbot)", "Moz DotBot"),
            ("Mozilla/5.0 (compatible; rogerbot/1.2; +https://moz.com/help/pro/what-is-rogerbot)", "Moz RogerBot"),
            ("Screaming Frog SEO Spider/18.0", "Screaming Frog SEO Spider"),
        ]

        for ua, expected_name in seo_bots:
            res = EdgePrerenderEngine.detect_bot(ua)
            assert res.is_bot is True
            assert res.category == CrawlerCategory.SEO_AUDIT
            assert res.should_prerender is True
            assert res.bot_name == expected_name

    def test_detect_generic_unknown_bot(self):
        """Verify generic bot regex catches generic spider or crawler strings."""
        res = EdgePrerenderEngine.detect_bot("MyCompanyAutomatedSpider/1.0 (+http://company.com/spider)")
        assert res.is_bot is True
        assert res.category == CrawlerCategory.UNKNOWN_BOT
        assert res.should_prerender is True
        assert "Spider" in res.bot_name or "spider" in res.bot_name.lower()

    def test_detect_human_browser(self):
        """Verify standard consumer browser agents pass through without prerendering."""
        browsers = [
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
        ]

        for ua in browsers:
            res = EdgePrerenderEngine.detect_bot(ua)
            assert res.is_bot is False
            assert res.category == CrawlerCategory.BROWSER
            assert res.should_prerender is False
            assert res.confidence >= 0.9

    def test_detect_empty_or_blank_user_agent(self):
        """Verify empty or whitespace-only User-Agent string handled gracefully."""
        res_none = EdgePrerenderEngine.detect_bot("")
        assert res_none.is_bot is False
        assert res_none.category == CrawlerCategory.UNKNOWN_BOT
        assert res_none.should_prerender is False

        res_spaces = EdgePrerenderEngine.detect_bot("   ")
        assert res_spaces.is_bot is False
        assert res_spaces.category == CrawlerCategory.UNKNOWN_BOT
        assert res_spaces.should_prerender is False

    def test_evaluate_route_loop_prevention(self):
        """Verify that loop prevention headers abort routing to upstream prerender."""
        req_x_prerender = PrerenderDecisionRequest(
            url="https://example.com/blog/article-1",
            user_agent="Googlebot/2.1",
            headers={"X-Prerender": "1"},
        )
        res1 = EdgePrerenderEngine.evaluate_route(req_x_prerender)
        assert res1.action == PrerenderAction.PASS_THROUGH
        assert res1.is_loop_prevented is True
        assert res1.forward_url is None
        assert any("loop" in r.lower() for r in res1.reasons)

        req_x_in_prerender = PrerenderDecisionRequest(
            url="https://example.com/blog/article-1",
            user_agent="Googlebot/2.1",
            headers={"X-In-Prerender": "true"},
        )
        res2 = EdgePrerenderEngine.evaluate_route(req_x_in_prerender)
        assert res2.action == PrerenderAction.PASS_THROUGH
        assert res2.is_loop_prevented is True

    def test_evaluate_route_static_asset_bypass(self):
        """Verify static file assets bypass prerender even when requested by bots."""
        static_urls = [
            "https://example.com/assets/app.js",
            "https://example.com/styles/theme.css",
            "https://example.com/images/hero.png",
            "https://example.com/fonts/inter.woff2",
            "https://example.com/documents/whitepaper.pdf",
            "https://example.com/sitemap.xml",
            "https://example.com/favicon.ico",
        ]

        for u in static_urls:
            req = PrerenderDecisionRequest(
                url=u,
                user_agent="Mozilla/5.0 (compatible; Googlebot/2.1)",
            )
            res = EdgePrerenderEngine.evaluate_route(req)
            assert res.action == PrerenderAction.PASS_THROUGH
            assert res.is_loop_prevented is False
            assert res.forward_url is None
            assert any("static asset" in r.lower() for r in res.reasons)

    def test_evaluate_route_bot_trigger(self):
        """Verify bot hits on standard URLs trigger upstream prerender routing."""
        req = PrerenderDecisionRequest(
            url="https://example.com/products/wireless-headphones",
            user_agent="Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
            prerender_service_url="https://service.prerender.io",
            prerender_token="secret-token-123",
            cache_ttl_seconds=3600,
        )
        res = EdgePrerenderEngine.evaluate_route(req)
        assert res.action == PrerenderAction.PRERENDER
        assert res.forward_url == "https://service.prerender.io/https://example.com/products/wireless-headphones"
        assert res.headers_to_add.get("X-Prerender-Token") == "secret-token-123"
        assert res.headers_to_add.get("X-Prerender") == "1"
        assert res.cache_ttl == 3600
        assert res.is_loop_prevented is False

    def test_evaluate_route_human_browser(self):
        """Verify human browser traffic passes through directly to origin."""
        req = PrerenderDecisionRequest(
            url="https://example.com/products/wireless-headphones",
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        )
        res = EdgePrerenderEngine.evaluate_route(req)
        assert res.action == PrerenderAction.PASS_THROUGH
        assert res.forward_url is None
        assert res.is_loop_prevented is False

    def test_audit_parity_identical_compliant(self):
        """Verify identical prerendered and client HTML results in SAFE band and 100% compliance."""
        html = """<!DOCTYPE html>
        <html>
        <head>
            <title>Best Wireless Headphones 2026 - AcousticLab</title>
            <meta name="description" content="Detailed comparative review and frequency response analysis of the best headphones.">
            <link rel="canonical" href="https://example.com/reviews/headphones">
        </head>
        <body>
            <h1>Top Rated Noise-Cancelling Headphones</h1>
            <p>We tested 25 noise cancelling headphones across active noise cancellation, soundstage width, battery longevity, and comfort.</p>
            <a href="/category/audio">Audio Equipment</a>
            <a href="/reviews/speakers">Studio Speakers</a>
        </body>
        </html>"""

        req = ContentParityRequest(
            url="https://example.com/reviews/headphones",
            prerendered_html=html,
            client_html=html,
        )
        res = EdgePrerenderEngine.audit_parity(req)
        assert res.is_compliant is True
        assert res.risk_band == CloakingRiskBand.SAFE
        assert res.cloaking_risk_score <= 15.0
        assert res.canonical_match is True
        assert res.title_similarity == 1.0
        assert res.description_similarity == 1.0
        assert res.heading_similarity == 1.0
        assert res.body_text_similarity >= 0.95
        assert len(res.violations) == 0

    def test_audit_parity_canonical_mismatch_critical(self):
        """Verify differing canonical links trigger a critical violation and fail compliance."""
        prerender = """<html>
        <head>
            <title>Buy Cheap Shoes</title>
            <link rel="canonical" href="https://example.com/bot-version">
        </head>
        <body><h1>Shoes</h1><p>Description</p></body>
        </html>"""

        client = """<html>
        <head>
            <title>Buy Cheap Shoes</title>
            <link rel="canonical" href="https://example.com/human-version">
        </head>
        <body><h1>Shoes</h1><p>Description</p></body>
        </html>"""

        req = ContentParityRequest(
            url="https://example.com/shoes",
            prerendered_html=prerender,
            client_html=client,
        )
        res = EdgePrerenderEngine.audit_parity(req)
        assert res.canonical_match is False
        assert res.is_compliant is False
        assert res.cloaking_risk_score >= 45.0
        critical_violations = [v for v in res.violations if v.severity == "critical" and v.category == "canonical_mismatch"]
        assert len(critical_violations) == 1

    def test_audit_parity_title_and_description_divergence(self):
        """Verify divergent titles and missing meta descriptions are detected."""
        prerender = """<html>
        <head>
            <title>Keyword Stuffed Title Best Cheap Deals Discounts Free</title>
            <meta name="description" content="Rich meta description for search snippets.">
        </head>
        <body><h1>Deals</h1><p>Same body text on both sides for this test case.</p></body>
        </html>"""

        client = """<html>
        <head>
            <title>Normal Human Brand Title</title>
        </head>
        <body><h1>Deals</h1><p>Same body text on both sides for this test case.</p></body>
        </html>"""

        req = ContentParityRequest(
            url="https://example.com/deals",
            prerendered_html=prerender,
            client_html=client,
        )
        res = EdgePrerenderEngine.audit_parity(req)
        assert res.title_similarity < 0.80
        assert res.description_similarity == 0.0
        assert any(v.category == "title_divergence" for v in res.violations)
        assert any(v.category == "meta_description_missing" for v in res.violations)

    def test_audit_parity_body_text_divergence(self):
        """Verify massive difference in body text triggers cloaking penalty risk."""
        prerender = """<html>
        <head><title>Compare Rates</title></head>
        <body>
            <h1>Comprehensive Mortgage Interest Guide</h1>
            <p>Here is an extensive 500 word essay on amortization tables, APR vs APY, fixed vs variable loans, points, and escrow requirements designed to rank for everything.</p>
            <a href="/link1">1</a><a href="/link2">2</a><a href="/link3">3</a><a href="/link4">4</a><a href="/link5">5</a>
        </body>
        </html>"""

        client = """<html>
        <head><title>Compare Rates</title></head>
        <body>
            <h1>Sign up now!</h1>
            <p>Paywall login modal only.</p>
        </body>
        </html>"""

        req = ContentParityRequest(
            url="https://example.com/mortgage",
            prerendered_html=prerender,
            client_html=client,
        )
        res = EdgePrerenderEngine.audit_parity(req)
        assert res.body_text_similarity < 0.60
        assert res.is_compliant is False
        assert res.risk_band in [CloakingRiskBand.HIGH, CloakingRiskBand.CRITICAL]
        assert any(v.category == "body_text_discrepancy" for v in res.violations)

    def test_generate_rules_cloudflare(self):
        """Verify Cloudflare Workers TypeScript configuration synthesis."""
        req = EdgeRuleGenerateRequest(
            platform=EdgePlatform.CLOUDFLARE_WORKERS,
            prerender_service_url="https://service.prerender.io",
            prerender_token="cf-token-abc",
            cache_ttl_seconds=86400,
        )
        res = EdgePrerenderEngine.generate_rules(req)
        assert res.platform == EdgePlatform.CLOUDFLARE_WORKERS
        assert res.filename == "worker.ts"
        assert "cf-token-abc" in res.code
        assert "X-Prerender" in res.code
        assert "export default" in res.code
        assert len(res.instructions) > 0

    def test_generate_rules_fastly(self):
        """Verify Fastly VCL configuration synthesis."""
        req = EdgeRuleGenerateRequest(
            platform=EdgePlatform.FASTLY_VCL,
            prerender_token="fastly-token-xyz",
        )
        res = EdgePrerenderEngine.generate_rules(req)
        assert res.platform == EdgePlatform.FASTLY_VCL
        assert res.filename == "default.vcl"
        assert "sub vcl_recv" in res.code
        assert "sub vcl_fetch" in res.code
        assert "fastly-token-xyz" in res.code

    def test_generate_rules_nginx(self):
        """Verify Nginx reverse proxy configuration synthesis."""
        req = EdgeRuleGenerateRequest(
            platform=EdgePlatform.NGINX,
            prerender_token="nginx-token",
        )
        res = EdgePrerenderEngine.generate_rules(req)
        assert res.platform == EdgePlatform.NGINX
        assert res.filename == "nginx.conf"
        assert "map $http_user_agent $prerender" in res.code
        assert "proxy_pass" in res.code
        assert "nginx-token" in res.code

    def test_generate_rules_apache(self):
        """Verify Apache .htaccess rewrite rules synthesis."""
        req = EdgeRuleGenerateRequest(
            platform=EdgePlatform.APACHE,
            prerender_token="apache-token",
        )
        res = EdgePrerenderEngine.generate_rules(req)
        assert res.platform == EdgePlatform.APACHE
        assert res.filename == ".htaccess"
        assert "RewriteEngine On" in res.code
        assert "HTTP_USER_AGENT" in res.code
        assert "apache-token" in res.code

    def test_generate_rules_nextjs_middleware(self):
        """Verify Next.js Edge middleware synthesis."""
        req = EdgeRuleGenerateRequest(
            platform=EdgePlatform.NEXTJS_MIDDLEWARE,
            prerender_token="next-token-999",
        )
        res = EdgePrerenderEngine.generate_rules(req)
        assert res.platform == EdgePlatform.NEXTJS_MIDDLEWARE
        assert res.filename == "middleware.ts"
        assert "NextResponse.rewrite" in res.code
        assert "next-token-999" in res.code

    def test_get_catalog(self):
        """Verify authoritative catalog contents and schema compliance."""
        catalog = EdgePrerenderEngine.get_catalog()
        assert isinstance(catalog, EdgePrerenderCatalogResponse)
        assert "search_engines" in catalog.recognized_crawlers
        assert "ai_crawlers" in catalog.recognized_crawlers
        assert ".js" in catalog.ignored_extensions
        assert ".css" in catalog.ignored_extensions
        assert len(catalog.supported_platforms) >= 5
        assert len(catalog.cloaking_policy_guidelines) >= 3
    def test_detect_unknown_user_agent_fallback(self):
        """Verify unrecognized User-Agent falls through to UNKNOWN_BOT with is_bot=False."""
        res = EdgePrerenderEngine.detect_bot("MyCustomCLIClient/1.0")
        assert res.is_bot is False
        assert res.category == CrawlerCategory.UNKNOWN_BOT
        assert res.should_prerender is False
        assert res.confidence == 0.5

    def test_evaluate_route_target_without_scheme(self):
        """Verify target URL without scheme gets prepended with https:// in forward_url."""
        req = PrerenderDecisionRequest(
            url="example.com/products/headphones",
            user_agent="Googlebot",
            prerender_service_url="https://service.prerender.io",
        )
        res = EdgePrerenderEngine.evaluate_route(req)
        assert res.action == PrerenderAction.PRERENDER
        assert res.forward_url == "https://service.prerender.io/https://example.com/products/headphones"

    def test_audit_parity_empty_titles_headings_and_body(self):
        """Verify parity audit handles cases where title, headings, and body are empty or stripped."""
        html = "<html><head><script>var x = 1;</script><style>body {color:red;}</style></head><body><header>Nav</header><footer>Foot</footer></body></html>"
        req = ContentParityRequest(
            url="https://example.com/empty",
            prerendered_html=html,
            client_html=html,
        )
        res = EdgePrerenderEngine.audit_parity(req)
        assert res.title_similarity == 1.0
        assert res.heading_similarity == 1.0
        assert res.body_text_similarity == 1.0

    def test_audit_parity_title_and_headings_missing_one_side(self):
        """Verify parity audit flags missing title and headings when present on only one side."""
        prerender = "<html><head><title>Only on Prerender</title></head><body><h1>Main Heading</h1><p>Some text</p></body></html>"
        client = "<html><head></head><body><p>Some text</p></body></html>"
        req = ContentParityRequest(
            url="https://example.com/missing-elements",
            prerendered_html=prerender,
            client_html=client,
        )
        res = EdgePrerenderEngine.audit_parity(req)
        assert res.title_similarity == 0.0
        assert res.heading_similarity == 0.0
        assert any(v.category == "title_missing" for v in res.violations)
        assert any(v.category == "headings_missing" for v in res.violations)

    def test_audit_parity_meta_description_divergence(self):
        """Verify meta description divergence below 0.75 triggers violation."""
        prerender = '<html><head><meta name="description" content="Buy the best affordable sports running shoes online with discount."></head><body><h1>Shoes</h1><p>Text</p></body></html>'
        client = '<html><head><meta name="description" content="Official luxury Italian leather boots outlet."></head><body><h1>Shoes</h1><p>Text</p></body></html>'
        req = ContentParityRequest(
            url="https://example.com/shoes",
            prerendered_html=prerender,
            client_html=client,
        )
        res = EdgePrerenderEngine.audit_parity(req)
        assert res.description_similarity < 0.75
        assert any(v.category == "meta_description_divergence" for v in res.violations)

    def test_audit_parity_body_text_empty_one_side(self):
        """Verify body text empty on one side flags body_text_empty violation."""
        prerender = "<html><body><p>Substantial content paragraph with words.</p></body></html>"
        client = "<html><body></body></html>"
        req = ContentParityRequest(
            url="https://example.com/blank-body",
            prerendered_html=prerender,
            client_html=client,
        )
        res = EdgePrerenderEngine.audit_parity(req)
        assert res.body_text_similarity == 0.0
        assert any(v.category == "body_text_empty" for v in res.violations)

    def test_audit_parity_risk_band_low_and_critical(self):
        """Verify LOW and CRITICAL risk bands are assigned accurately."""
        # LOW risk band (score between 15.1 and 35.0)
        prerender_low = '<html><head><title>Hello World Title</title><meta name="description" content="My meta desc"></head><body><h1>Heading One</h1><h2>Heading Two</h2><p>Identical body text for content testing parity check.</p></body></html>'
        client_low = '<html><head><title>Hello World Title</title><meta name="description" content="My meta desc"></head><body><h1>Heading Alpha</h1><h2>Heading Beta</h2><p>Identical body text for content testing parity check.</p></body></html>'
        res_low = EdgePrerenderEngine.audit_parity(ContentParityRequest(url="https://example.com/low", prerendered_html=prerender_low, client_html=client_low))
        assert res_low.risk_band == CloakingRiskBand.LOW

        # CRITICAL risk band (score > 85.0)
        prerender_crit = '<html><head><title>Prerender Mega SEO Page</title><meta name="description" content="Desc 1"><link rel="canonical" href="https://example.com/target"></head><body><h1>Prerender Heading</h1><p>Prerender massive content words</p><a href="/1">1</a><a href="/2">2</a><a href="/3">3</a><a href="/4">4</a><a href="/5">5</a></body></html>'
        client_crit = '<html><head><title>Mismatch Brand</title><meta name="description" content="Desc 2"><link rel="canonical" href="https://example.com/other"></head><body></body></html>'
        res_crit = EdgePrerenderEngine.audit_parity(ContentParityRequest(url="https://example.com/crit", prerendered_html=prerender_crit, client_html=client_crit))
        assert res_crit.risk_band == CloakingRiskBand.CRITICAL

    def test_generate_rules_unsupported_platform_fallback(self):
        """Verify fallback branch executes and validates enum when an unhandled platform is specified."""
        from unittest.mock import MagicMock
        from pydantic import ValidationError
        req = MagicMock()
        req.platform = "custom_edge"
        req.prerender_service_url = "https://custom.prerender.io"
        req.custom_bot_regex = None
        req.prerender_token = None
        req.cache_ttl_seconds = 3600
        with pytest.raises(ValidationError) as exc_info:
            EdgePrerenderEngine.generate_rules(req)
        assert "custom_edge" in str(exc_info.value)



# =============================================================================
# Route Integration Tests
# =============================================================================


class TestEdgePrerenderRoutes:
    """Integration tests for FastAPI endpoints under /api/v1/edge-prerender."""

    def test_route_detect_bot_success(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/detect-bot classifies Googlebot correctly."""
        payload = {"user_agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"}
        resp = client.post("/api/v1/edge-prerender/detect-bot", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_bot"] is True
        assert data["bot_name"] == "Googlebot"
        assert data["category"] == "search_engine"
        assert data["should_prerender"] is True

    def test_route_detect_bot_internal_error(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/detect-bot handles internal exceptions with HTTP 500."""
        with patch.object(EdgePrerenderEngine, "detect_crawler", side_effect=Exception("Database down")):
            resp = client.post("/api/v1/edge-prerender/detect-bot", json={"user_agent": "Googlebot"})
            assert resp.status_code == 500
            assert "Failed to classify" in resp.json()["detail"]

    def test_route_evaluate_route_success(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/evaluate-route returns prerender decision."""
        payload = {
            "url": "https://example.com/products/keyboard",
            "user_agent": "Mozilla/5.0 (compatible; GPTBot/1.0)",
            "headers": {},
            "prerender_service_url": "https://service.prerender.io",
            "prerender_token": "token-test",
            "cache_ttl_seconds": 7200,
        }
        resp = client.post("/api/v1/edge-prerender/evaluate-route", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["action"] == "prerender"
        assert "service.prerender.io" in data["forward_url"]
        assert data["cache_ttl"] == 7200
        assert data["is_loop_prevented"] is False

    def test_route_evaluate_route_empty_url_bad_request(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/evaluate-route returns HTTP 400 for empty URL."""
        payload = {
            "url": "   ",
            "user_agent": "Googlebot",
        }
        resp = client.post("/api/v1/edge-prerender/evaluate-route", json=payload)
        assert resp.status_code == 400
        assert "URL cannot be empty" in resp.json()["detail"]

    def test_route_evaluate_route_internal_error(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/evaluate-route returns HTTP 500 on unexpected exception."""
        with patch.object(EdgePrerenderEngine, "evaluate_routing", side_effect=Exception("Network fault")):
            resp = client.post(
                "/api/v1/edge-prerender/evaluate-route",
                json={"url": "https://example.com/test", "user_agent": "Googlebot"},
            )
            assert resp.status_code == 500
            assert "Failed to evaluate" in resp.json()["detail"]

    def test_route_audit_parity_success(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/audit-parity executes differential DOM comparison."""
        payload = {
            "url": "https://example.com/docs/api",
            "prerendered_html": "<html><head><title>API Docs</title><link rel='canonical' href='https://example.com/docs/api'></head><body><h1>API Reference</h1><p>Full documentation.</p></body></html>",
            "client_html": "<html><head><title>API Docs</title><link rel='canonical' href='https://example.com/docs/api'></head><body><h1>API Reference</h1><p>Full documentation.</p></body></html>",
        }
        resp = client.post("/api/v1/edge-prerender/audit-parity", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["url"] == "https://example.com/docs/api"
        assert data["is_compliant"] is True
        assert data["risk_band"] == "safe"
        assert data["canonical_match"] is True

    def test_route_audit_parity_empty_html_bad_request(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/audit-parity returns HTTP 400 when HTML is missing."""
        payload = {
            "url": "https://example.com/empty",
            "prerendered_html": "",
            "client_html": "<html><body>Hello</body></html>",
        }
        resp = client.post("/api/v1/edge-prerender/audit-parity", json=payload)
        assert resp.status_code == 400
        assert "must be provided" in resp.json()["detail"]

    def test_route_audit_parity_empty_url_bad_request(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/audit-parity returns HTTP 400 when URL is empty."""
        payload = {
            "url": "   ",
            "prerendered_html": "<html><body>1</body></html>",
            "client_html": "<html><body>2</body></html>",
        }
        resp = client.post("/api/v1/edge-prerender/audit-parity", json=payload)
        assert resp.status_code == 400
        assert "URL cannot be empty" in resp.json()["detail"]

    def test_route_audit_parity_internal_error(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/audit-parity returns HTTP 500 on unexpected exception."""
        with patch.object(EdgePrerenderEngine, "audit_parity", side_effect=Exception("Parser crashed")):
            resp = client.post(
                "/api/v1/edge-prerender/audit-parity",
                json={
                    "url": "https://example.com/test",
                    "prerendered_html": "<p>A</p>",
                    "client_html": "<p>B</p>",
                },
            )
            assert resp.status_code == 500
            assert "Failed to audit content parity" in resp.json()["detail"]

    def test_route_generate_rules_all_platforms(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/generate-rules returns code for all platforms."""
        platforms = [
            ("cloudflare_workers", "worker.ts"),
            ("fastly_vcl", "default.vcl"),
            ("nginx", "nginx.conf"),
            ("apache", ".htaccess"),
            ("nextjs_middleware", "middleware.ts"),
        ]

        for plat, expected_fn in platforms:
            payload = {
                "platform": plat,
                "prerender_service_url": "https://service.prerender.io",
                "prerender_token": "auth-token-test",
            }
            resp = client.post("/api/v1/edge-prerender/generate-rules", json=payload)
            assert resp.status_code == 200
            data = resp.json()
            assert data["platform"] == plat
            assert data["filename"] == expected_fn
            assert len(data["code"]) > 0
            assert len(data["instructions"]) > 0

    def test_route_generate_rules_internal_error(self, client: TestClient):
        """Verify POST /api/v1/edge-prerender/generate-rules returns HTTP 500 on error."""
        with patch.object(EdgePrerenderEngine, "generate_rules", side_effect=Exception("Generator bug")):
            resp = client.post(
                "/api/v1/edge-prerender/generate-rules",
                json={"platform": "nginx"},
            )
            assert resp.status_code == 500
            assert "Failed to generate edge rules" in resp.json()["detail"]

    def test_route_catalog_success(self, client: TestClient):
        """Verify GET /api/v1/edge-prerender/catalog returns standards and guidelines."""
        resp = client.get("/api/v1/edge-prerender/catalog")
        assert resp.status_code == 200
        data = resp.json()
        assert "recognized_crawlers" in data
        assert "ignored_extensions" in data
        assert "supported_platforms" in data
        assert "cloaking_policy_guidelines" in data
        assert "best_practices" in data

    def test_route_catalog_internal_error(self, client: TestClient):
        """Verify GET /api/v1/edge-prerender/catalog returns HTTP 500 on unexpected exception."""
        with patch.object(EdgePrerenderEngine, "get_catalog", side_effect=Exception("Catalog error")):
            resp = client.get("/api/v1/edge-prerender/catalog")
            assert resp.status_code == 500
            assert "Failed to retrieve catalog" in resp.json()["detail"]

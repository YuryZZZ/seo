"""Comprehensive tests for Multi-Region CDN Edge Caching, Stale-While-Revalidate & HTTP Header Security Engine (TASK-097)."""

import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient

from src.api.cdn_engine import CdnEngine
from src.api.schemas import (
    CacheControlDirectives,
    CdnAuditRequest,
    CdnAuditResponse,
    CdnBatchAuditRequest,
    CdnBatchAuditResponse,
    CdnBatchItemRequest,
    CdnIssue,
    CdnIssueSeverity,
    CdnResourceType,
    CdnRuleGenerateRequest,
    CdnRuleGenerateResponse,
    CdnStandardsCatalogResponse,
    ConditionalRequestAudit,
    SecurityHeaderAudit,
)
from src.main import app

client = TestClient(app)


# =====================================================================
# Unit Tests: CdnEngine
# =====================================================================

class TestCdnEngineUnit:
    """Unit tests for CdnEngine parsing, scoring, audits, batching, and rule generation."""

    def test_infer_resource_type_content_type(self):
        """Should infer resource type based on Content-Type header."""
        assert CdnEngine.infer_resource_type("https://example.com/item", {"Content-Type": "text/html; charset=utf-8"}) == CdnResourceType.HTML
        assert CdnEngine.infer_resource_type("https://example.com/script", {"content-type": "application/javascript"}) == CdnResourceType.STATIC_ASSET
        assert CdnEngine.infer_resource_type("https://example.com/font", {"content-type": "font/woff2"}) == CdnResourceType.STATIC_ASSET
        assert CdnEngine.infer_resource_type("https://example.com/pic", {"content-type": "image/webp"}) == CdnResourceType.MEDIA
        assert CdnEngine.infer_resource_type("https://example.com/clip", {"content-type": "video/mp4"}) == CdnResourceType.MEDIA
        assert CdnEngine.infer_resource_type("https://example.com/audio", {"content-type": "audio/mpeg"}) == CdnResourceType.MEDIA
        assert CdnEngine.infer_resource_type("https://example.com/data", {"content-type": "application/json"}) == CdnResourceType.API
        assert CdnEngine.infer_resource_type("https://example.com/feed", {"content-type": "application/xml"}) == CdnResourceType.API

    def test_infer_resource_type_url_extensions(self):
        """Should infer resource type based on URL extension when Content-Type is missing."""
        assert CdnEngine.infer_resource_type("https://example.com/app.js?v=123") == CdnResourceType.STATIC_ASSET
        assert CdnEngine.infer_resource_type("https://example.com/styles.css") == CdnResourceType.STATIC_ASSET
        assert CdnEngine.infer_resource_type("https://example.com/font.woff2") == CdnResourceType.STATIC_ASSET
        assert CdnEngine.infer_resource_type("https://example.com/banner.png") == CdnResourceType.MEDIA
        assert CdnEngine.infer_resource_type("https://example.com/photo.avif") == CdnResourceType.MEDIA
        assert CdnEngine.infer_resource_type("https://example.com/video.mp4") == CdnResourceType.MEDIA
        assert CdnEngine.infer_resource_type("https://example.com/api/v1/posts.json") == CdnResourceType.API
        assert CdnEngine.infer_resource_type("https://example.com/sitemap.xml") == CdnResourceType.API
        assert CdnEngine.infer_resource_type("https://example.com/page.html") == CdnResourceType.HTML
        assert CdnEngine.infer_resource_type("https://example.com/index.php") == CdnResourceType.HTML
        assert CdnEngine.infer_resource_type("https://example.com/some/path/") == CdnResourceType.HTML

    def test_parse_cache_control_none_or_empty(self):
        """Should return empty directives for None or whitespace."""
        res1 = CdnEngine.parse_cache_control(None)
        assert res1.raw_value is None
        assert res1.is_public is False
        assert res1.max_age is None

        res2 = CdnEngine.parse_cache_control("   ")
        assert res2.raw_value is None
        assert res2.is_public is False

    def test_parse_cache_control_comprehensive_tokens(self):
        """Should parse public, max-age, s-maxage, stale directives, and immutable."""
        header = "public, max-age=3600, s-maxage=86400, stale-while-revalidate=604800, stale-if-error=86400, immutable"
        res = CdnEngine.parse_cache_control(header)

        assert res.is_public is True
        assert res.is_private is False
        assert res.no_cache is False
        assert res.no_store is False
        assert res.must_revalidate is False
        assert res.immutable is True
        assert res.max_age == 3600
        assert res.s_maxage == 86400
        assert res.stale_while_revalidate == 604800
        assert res.stale_if_error == 86400

    def test_parse_cache_control_private_no_store_must_revalidate(self):
        """Should parse private, no-store, no-cache, and must-revalidate directives."""
        header = "private, no-cache, no-store, must-revalidate"
        res = CdnEngine.parse_cache_control(header)

        assert res.is_public is False
        assert res.is_private is True
        assert res.no_cache is True
        assert res.no_store is True
        assert res.must_revalidate is True
        assert res.immutable is False

    def test_audit_conditional_headers_etag_strong(self):
        """Strong ETag should be detected and marked as non-weak."""
        headers = {"ETag": '"33a64df551425fcc55e4d42a148795d9f25f89d4"'}
        res = CdnEngine.audit_conditional_headers(headers)

        assert res.etag == '"33a64df551425fcc55e4d42a148795d9f25f89d4"'
        assert res.is_weak_etag is False
        assert res.last_modified is None
        assert res.supports_304_revalidation is True

    def test_audit_conditional_headers_etag_weak(self):
        """Weak ETag (W/) should be detected correctly."""
        headers = {"etag": 'W/"12345abcde"'}
        res = CdnEngine.audit_conditional_headers(headers)

        assert res.etag == 'W/"12345abcde"'
        assert res.is_weak_etag is True
        assert res.supports_304_revalidation is True

    def test_audit_conditional_headers_last_modified(self):
        """Last-Modified timestamp should allow 304 revalidation."""
        headers = {"Last-Modified": "Wed, 21 Oct 2025 07:28:00 GMT"}
        res = CdnEngine.audit_conditional_headers(headers)

        assert res.etag is None
        assert res.last_modified == "Wed, 21 Oct 2025 07:28:00 GMT"
        assert res.supports_304_revalidation is True

    def test_audit_conditional_headers_missing(self):
        """Missing both ETag and Last-Modified fails 304 eligibility."""
        res = CdnEngine.audit_conditional_headers({})
        assert res.etag is None
        assert res.last_modified is None
        assert res.supports_304_revalidation is False

    def test_audit_security_headers_perfect_score(self):
        """Full compliance across all security headers should score 100.0."""
        headers = {
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains; preload",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Content-Security-Policy": "default-src 'self'",
        }
        res = CdnEngine.audit_security_headers(headers)

        assert res.hsts_present is True
        assert res.hsts_max_age == 31536000
        assert res.hsts_includes_subdomains is True
        assert res.hsts_preload is True
        assert res.nosniff_present is True
        assert res.x_frame_options == "DENY"
        assert res.referrer_policy == "strict-origin-when-cross-origin"
        assert res.csp_present is True
        assert res.security_score == 100.0

    def test_audit_security_headers_partial_score(self):
        """Short HSTS and present headers should score according to weight matrix."""
        headers = {
            "Strict-Transport-Security": "max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "unsafe-url",
        }
        res = CdnEngine.audit_security_headers(headers)

        assert res.hsts_present is True
        assert res.hsts_max_age == 86400
        assert res.hsts_includes_subdomains is False
        assert res.nosniff_present is True
        assert res.x_frame_options is None
        assert res.csp_present is False
        # 15 (hsts present) + 20 (nosniff) + 10 (referrer) = 45.0
        assert res.security_score == 45.0

    def test_audit_security_headers_empty(self):
        """Missing all security headers should score 0.0."""
        res = CdnEngine.audit_security_headers({})
        assert res.hsts_present is False
        assert res.nosniff_present is False
        assert res.security_score == 0.0

    def test_audit_resource_empty_url_raises_error(self):
        """Empty URL should raise ValueError."""
        with pytest.raises(ValueError, match="Target URL cannot be empty"):
            CdnEngine.audit_resource(url="", resource_type=CdnResourceType.HTML, headers={})

    def test_audit_resource_html_optimal(self):
        """HTML resource with optimal caching, conditional revalidation, and security headers."""
        headers = {
            "Cache-Control": "public, max-age=0, s-maxage=86400, stale-while-revalidate=604800",
            "ETag": '"abc12345"',
            "Vary": "Accept-Encoding",
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains; preload",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "SAMEORIGIN",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Content-Security-Policy": "default-src 'self'",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/blog/article",
            resource_type=CdnResourceType.HTML,
            headers=headers,
        )

        assert res.cache_health_score == 100.0
        assert res.security_header_score == 100.0
        assert res.composite_score == 100.0
        assert len(res.issues) == 0

    def test_audit_resource_html_missing_s_maxage_and_stale_revalidate(self):
        """HTML lacking s-maxage and stale-while-revalidate should trigger warning codes."""
        headers = {
            "Cache-Control": "public, max-age=3600",
            "ETag": '"xyz"',
            "Vary": "Accept-Encoding",
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains; preload",
            "X-Content-Type-Options": "nosniff",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/page",
            resource_type=CdnResourceType.HTML,
            headers=headers,
        )

        codes = {i.code for i in res.issues}
        assert "MISSING_S_MAXAGE" in codes
        assert "MISSING_STALE_WHILE_REVALIDATE" in codes
        assert res.cache_health_score < 100.0

    def test_audit_resource_html_no_store(self):
        """HTML configured with no-store should trigger HTML_NO_STORE warning issue."""
        headers = {
            "Cache-Control": "no-store",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/dashboard",
            resource_type=CdnResourceType.HTML,
            headers=headers,
        )

        codes = {i.code for i in res.issues}
        assert "HTML_NO_STORE" in codes

    def test_audit_resource_static_asset_no_store_critical(self):
        """Static asset configured with no-store should trigger STATIC_ASSET_NO_STORE."""
        headers = {
            "Cache-Control": "no-store, no-cache",
            "Vary": "Accept-Encoding",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/bundle.js",
            resource_type=CdnResourceType.STATIC_ASSET,
            headers=headers,
        )

        critical_issues = [i for i in res.issues if i.severity == CdnIssueSeverity.CRITICAL]
        assert len(critical_issues) >= 1
        assert critical_issues[0].code == "STATIC_ASSET_NO_STORE"
        assert res.cache_health_score <= 65.0

    def test_audit_resource_static_asset_short_ttl(self):
        """Static asset with short max-age should trigger SHORT_STATIC_TTL warning."""
        headers = {
            "Cache-Control": "public, max-age=3600",
            "ETag": '"v1"',
            "Vary": "Accept-Encoding",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/style.css",
            resource_type=CdnResourceType.STATIC_ASSET,
            headers=headers,
        )

        codes = {i.code for i in res.issues}
        assert "SHORT_STATIC_TTL" in codes

    def test_audit_resource_media_no_store_and_short_ttl(self):
        """Media assets with no-store or short TTL should trigger corresponding issue codes."""
        headers_nostore = {
            "Cache-Control": "no-store",
        }
        res1 = CdnEngine.audit_resource(
            url="https://example.com/hero.jpg",
            resource_type=CdnResourceType.MEDIA,
            headers=headers_nostore,
        )
        codes1 = {i.code for i in res1.issues}
        assert "MEDIA_NO_STORE" in codes1

        headers_short = {
            "Cache-Control": "public, max-age=3600",
            "ETag": '"m1"',
        }
        res2 = CdnEngine.audit_resource(
            url="https://example.com/photo.png",
            resource_type=CdnResourceType.MEDIA,
            headers=headers_short,
        )
        codes2 = {i.code for i in res2.issues}
        assert "SHORT_MEDIA_TTL" in codes2

    def test_audit_resource_api_public_missing_s_maxage(self):
        """Public API endpoint lacking s-maxage should trigger recommendation."""
        headers = {
            "Cache-Control": "public, max-age=60",
            "ETag": '"api1"',
            "Vary": "Accept-Encoding",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/api/v1/products",
            resource_type=CdnResourceType.API,
            headers=headers,
        )
        assert any("s-maxage" in rec for rec in res.recommendations)

    def test_audit_resource_vary_wildcard_critical(self):
        """Vary: * header must be flagged with VARY_WILDCARD critical issue."""
        headers = {
            "Cache-Control": "public, max-age=86400",
            "ETag": '"etag"',
            "Vary": "*",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/api/data",
            resource_type=CdnResourceType.API,
            headers=headers,
        )

        codes = {i.code for i in res.issues}
        assert "VARY_WILDCARD" in codes

    def test_audit_resource_missing_vary_accept_encoding(self):
        """Compressible HTML missing Vary: Accept-Encoding should trigger MISSING_VARY_ACCEPT_ENCODING."""
        headers = {
            "Cache-Control": "public, max-age=0, s-maxage=86400",
            "ETag": '"etag1"',
            "Vary": "User-Agent",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/about",
            resource_type=CdnResourceType.HTML,
            headers=headers,
        )

        codes = {i.code for i in res.issues}
        assert "MISSING_VARY_ACCEPT_ENCODING" in codes

    def test_audit_resource_missing_conditional_validation(self):
        """Missing both ETag and Last-Modified triggers NO_CONDITIONAL_VALIDATORS."""
        headers = {
            "Cache-Control": "public, max-age=3600",
            "Vary": "Accept-Encoding",
        }
        res = CdnEngine.audit_resource(
            url="https://example.com/contact",
            resource_type=CdnResourceType.HTML,
            headers=headers,
        )

        codes = {i.code for i in res.issues}
        assert "NO_CONDITIONAL_VALIDATORS" in codes

    def test_audit_batch_success(self):
        """Batch audit should compute average scores, ratings, and systemic recommendations."""
        items = [
            CdnBatchItemRequest(
                url="https://example.com/",
                resource_type=CdnResourceType.HTML,
                headers={
                    "Cache-Control": "public, max-age=0, s-maxage=86400, stale-while-revalidate=604800",
                    "ETag": '"123"',
                    "Vary": "Accept-Encoding",
                    "Strict-Transport-Security": "max-age=31536000; includeSubDomains; preload",
                    "X-Content-Type-Options": "nosniff",
                    "X-Frame-Options": "DENY",
                    "Referrer-Policy": "strict-origin-when-cross-origin",
                    "Content-Security-Policy": "default-src 'self'",
                },
            ),
            CdnBatchItemRequest(
                url="https://example.com/app.js",
                resource_type=CdnResourceType.STATIC_ASSET,
                headers={
                    "Cache-Control": "no-store",
                },
            ),
        ]

        batch_res = CdnEngine.audit_batch(items)

        assert batch_res.total_resources_audited == 2
        assert len(batch_res.results) == 2
        assert batch_res.critical_issues_count >= 1
        assert batch_res.caching_efficiency_rating in {"excellent", "good", "suboptimal", "poor"}
        assert len(batch_res.systemic_recommendations) > 0

    def test_audit_batch_empty_raises_error(self):
        """Empty batch list should raise ValueError."""
        with pytest.raises(ValueError, match="Batch items list cannot be empty."):
            CdnEngine.audit_batch([])

    def test_audit_batch_rating_tiers(self):
        """Check rating tiers: excellent (>=85), good (>=70), suboptimal (>=50), poor (<50)."""
        with patch.object(CdnEngine, "audit_resource") as mock_audit:
            # Excellent tier (>=85)
            mock_res_exc = CdnAuditResponse(
                url="https://example.com/",
                resource_type=CdnResourceType.HTML,
                cache_directives=CacheControlDirectives(),
                conditional_audit=ConditionalRequestAudit(supports_304_revalidation=True),
                security_audit=SecurityHeaderAudit(hsts_present=True, nosniff_present=True, csp_present=True, security_score=100.0),
                cache_health_score=95.0,
                security_header_score=95.0,
                composite_score=95.0,
                issues=[],
                recommendations=["Configure edge CDN caching properly."],
            )
            mock_audit.return_value = mock_res_exc
            res_exc = CdnEngine.audit_batch([CdnBatchItemRequest(url="https://example.com/test", headers={})])
            assert res_exc.caching_efficiency_rating == "excellent"

            # Good tier (70-84)
            mock_res_exc.composite_score = 75.0
            mock_res_exc.recommendations = ["Standardize edge CDN caching headers across reverse proxies."]
            res_good = CdnEngine.audit_batch([CdnBatchItemRequest(url="https://example.com/test", headers={})])
            assert res_good.caching_efficiency_rating == "good"
            assert len(res_good.systemic_recommendations) >= 1

            # Suboptimal tier (50-69)
            mock_res_exc.composite_score = 60.0
            res_sub = CdnEngine.audit_batch([CdnBatchItemRequest(url="https://example.com/test", headers={})])
            assert res_sub.caching_efficiency_rating == "suboptimal"

            # Poor tier (<50)
            mock_res_exc.composite_score = 40.0
            res_poor = CdnEngine.audit_batch([CdnBatchItemRequest(url="https://example.com/test", headers={})])
            assert res_poor.caching_efficiency_rating == "poor"

    def test_generate_rules_html_public(self):
        """Should generate valid Nginx, Apache, Cloudflare, and Next.js rules."""
        req = CdnRuleGenerateRequest(
            resource_type=CdnResourceType.HTML,
            is_public=True,
            max_age=0,
            s_maxage=86400,
            stale_while_revalidate=604800,
            stale_if_error=86400,
            immutable=False,
            enable_hsts=True,
            enable_nosniff=True,
            referrer_policy="strict-origin-when-cross-origin",
        )
        res = CdnEngine.generate_rules(req)

        assert "public, max-age=0, s-maxage=86400, stale-while-revalidate=604800, stale-if-error=86400" in res.nginx_config
        assert "Strict-Transport-Security" in res.nginx_config
        assert "X-Content-Type-Options" in res.nginx_config
        assert "Referrer-Policy" in res.nginx_config

        assert "<IfModule mod_headers.c>" in res.apache_htaccess
        assert "Header set Cache-Control" in res.apache_htaccess

        assert "/*" in res.cloudflare_headers
        assert "Cache-Control:" in res.cloudflare_headers

        assert "module.exports" in res.nextjs_headers_config
        assert "Cache-Control" in res.nextjs_headers_config

    def test_generate_rules_static_asset_immutable_private(self):
        """Should generate private immutable rule with static asset paths."""
        req = CdnRuleGenerateRequest(
            resource_type=CdnResourceType.STATIC_ASSET,
            is_public=False,
            max_age=31536000,
            s_maxage=None,
            stale_while_revalidate=None,
            stale_if_error=None,
            immutable=True,
            enable_hsts=False,
            enable_nosniff=False,
            referrer_policy="",
        )
        res = CdnEngine.generate_rules(req)

        assert "private, max-age=31536000, immutable" in res.nginx_config
        assert "/_next/static/*" in res.cloudflare_headers
        assert "Strict-Transport-Security" not in res.nginx_config

    def test_get_standards(self):
        """Standards should contain optimal TTLs, guides, security standards, and anti-patterns."""
        std = CdnEngine.get_standards()

        assert "html" in std.optimal_ttls
        assert "static_asset" in std.optimal_ttls
        assert "media" in std.optimal_ttls
        assert "api" in std.optimal_ttls

        assert "ETag" in std.conditional_headers_guide
        assert "Strict-Transport-Security" in std.security_headers_standards
        assert len(std.anti_patterns_guide) >= 5

    def test_cdn_engine_extended_coverage(self):
        """Cover remaining edge cases: request objects, batch requests, media/api rules, weak etag, hsts zero."""
        # 1. audit_resource via CdnAuditRequest object and infer_resource_type
        req_obj = CdnAuditRequest(
            url="https://example.com/dynamic-feed",
            resource_type=CdnResourceType.API,
            headers={"Content-Type": "application/rss+xml", "ETag": 'W/"weak-123"', "Cache-Control": "public, max-age=60"},
        )
        res_req = CdnEngine.audit_resource(req_obj)
        assert res_req.resource_type == CdnResourceType.API
        assert res_req.conditional_audit.is_weak_etag is True

        # 2. generate_rules with STATIC_ASSET and security headers
        rules_static = CdnEngine.generate_rules(
            CdnRuleGenerateRequest(
                resource_type=CdnResourceType.STATIC_ASSET,
                is_public=True,
                max_age=31536000,
                enable_hsts=True,
                enable_nosniff=True,
                referrer_policy="no-referrer",
            )
        )
        assert "Strict-Transport-Security" in rules_static.nginx_config
        assert "X-Content-Type-Options" in rules_static.nginx_config
        assert "Referrer-Policy" in rules_static.nginx_config

        # 3. generate_rules with MEDIA and API
        rules_media = CdnEngine.generate_rules(
            CdnRuleGenerateRequest(resource_type=CdnResourceType.MEDIA, max_age=86400)
        )
        assert "/images/*" in rules_media.cloudflare_headers

        rules_api = CdnEngine.generate_rules(
            CdnRuleGenerateRequest(resource_type=CdnResourceType.API, max_age=60)
        )
        assert "/api/*" in rules_api.cloudflare_headers

        # 4. audit_batch via CdnBatchAuditRequest with low cache and low security scores
        batch_req = CdnBatchAuditRequest(
            items=[
                CdnBatchItemRequest(
                    url="https://example.com/unprotected",
                    resource_type=CdnResourceType.HTML,
                    headers={"Cache-Control": "no-store"},
                )
            ]
        )
        batch_res = CdnEngine.audit_batch(batch_req)
        assert any("Audit origin cache headers" in r for r in batch_res.systemic_recommendations)
        assert any("Deploy baseline security headers" in r for r in batch_res.systemic_recommendations)

        # 5. HSTS max-age=0
        sec_zero = CdnEngine.audit_security_headers({"Strict-Transport-Security": "max-age=0"})
        assert sec_zero.hsts_present is True
        assert sec_zero.hsts_max_age == 0


# =====================================================================
# Integration Tests: FastAPI Endpoints (/api/v1/cdn)
# =====================================================================

class TestCdnRoutesIntegration:
    """Integration tests for FastAPI endpoints in src/api/routes/cdn.py."""

    def test_post_audit_success(self):
        """POST /api/v1/cdn/audit with valid payload returns 200 OK."""
        payload = {
            "url": "https://example.com/home",
            "resource_type": "html",
            "headers": {
                "Cache-Control": "public, max-age=0, s-maxage=86400, stale-while-revalidate=604800",
                "ETag": '"etag-val"',
                "Vary": "Accept-Encoding",
                "Strict-Transport-Security": "max-age=31536000; includeSubDomains; preload",
                "X-Content-Type-Options": "nosniff",
            },
            "status_code": 200,
        }
        resp = client.post("/api/v1/cdn/audit", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["url"] == "https://example.com/home"
        assert data["resource_type"] == "html"
        assert data["cache_health_score"] == 100.0
        assert data["security_header_score"] > 0

    def test_post_audit_empty_url_bad_request(self):
        """POST /api/v1/cdn/audit with whitespace/empty URL returns 400 Bad Request."""
        payload = {
            "url": "   ",
            "resource_type": "html",
            "headers": {},
            "status_code": 200,
        }
        resp = client.post("/api/v1/cdn/audit", json=payload)
        assert resp.status_code == 400
        data = resp.json()
        assert "Target URL cannot be empty" in data["detail"]

    def test_post_audit_internal_error_handling(self):
        """POST /api/v1/cdn/audit unexpected exception returns 500."""
        with patch.object(CdnEngine, "audit_resource", side_effect=RuntimeError("Engine failure")):
            payload = {
                "url": "https://example.com/",
                "resource_type": "html",
                "headers": {},
            }
            resp = client.post("/api/v1/cdn/audit", json=payload)
            assert resp.status_code == 500
            assert "Failed to audit CDN headers" in resp.json()["detail"]

    def test_post_audit_batch_success(self):
        """POST /api/v1/cdn/audit-batch with valid items returns 200 OK."""
        payload = {
            "items": [
                {
                    "url": "https://example.com/",
                    "resource_type": "html",
                    "headers": {
                        "Cache-Control": "public, max-age=0, s-maxage=86400",
                        "ETag": '"1"',
                        "Vary": "Accept-Encoding",
                    },
                },
                {
                    "url": "https://example.com/static/style.css",
                    "resource_type": "static_asset",
                    "headers": {
                        "Cache-Control": "public, max-age=31536000, immutable",
                        "ETag": '"2"',
                        "Vary": "Accept-Encoding",
                    },
                },
            ]
        }
        resp = client.post("/api/v1/cdn/audit-batch", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_resources_audited"] == 2
        assert "caching_efficiency_rating" in data
        assert len(data["results"]) == 2

    def test_post_audit_batch_validation_error(self):
        """POST /api/v1/cdn/audit-batch with empty URL in an item returns 400."""
        payload = {
            "items": [
                {
                    "url": "  ",
                    "resource_type": "html",
                    "headers": {},
                }
            ]
        }
        resp = client.post("/api/v1/cdn/audit-batch", json=payload)
        assert resp.status_code == 400
        assert "Target URL cannot be empty" in resp.json()["detail"]

    def test_post_audit_batch_internal_error_handling(self):
        """POST /api/v1/cdn/audit-batch unexpected exception returns 500."""
        with patch.object(CdnEngine, "audit_batch", side_effect=RuntimeError("Batch engine crash")):
            payload = {
                "items": [
                    {
                        "url": "https://example.com/",
                        "resource_type": "html",
                        "headers": {},
                    }
                ]
            }
            resp = client.post("/api/v1/cdn/audit-batch", json=payload)
            assert resp.status_code == 500
            assert "Failed to execute CDN batch audit" in resp.json()["detail"]

    def test_post_generate_rules_success(self):
        """POST /api/v1/cdn/generate-rules returns 200 with all configurations."""
        payload = {
            "resource_type": "html",
            "is_public": True,
            "max_age": 0,
            "s_maxage": 86400,
            "stale_while_revalidate": 604800,
            "enable_hsts": True,
            "enable_nosniff": True,
        }
        resp = client.post("/api/v1/cdn/generate-rules", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert "nginx_config" in data
        assert "apache_htaccess" in data
        assert "cloudflare_headers" in data
        assert "nextjs_headers_config" in data

    def test_post_generate_rules_validation_error(self):
        """POST /api/v1/cdn/generate-rules with ValueError returns 400."""
        with patch.object(CdnEngine, "generate_rules", side_effect=ValueError("Invalid rule generation")):
            payload = {
                "resource_type": "html",
                "max_age": 3600,
            }
            resp = client.post("/api/v1/cdn/generate-rules", json=payload)
            assert resp.status_code == 400
            assert "Invalid rule generation" in resp.json()["detail"]

    def test_post_generate_rules_internal_error_handling(self):
        """POST /api/v1/cdn/generate-rules unexpected exception returns 500."""
        with patch.object(CdnEngine, "generate_rules", side_effect=RuntimeError("Rule synthesis error")):
            payload = {
                "resource_type": "html",
                "max_age": 3600,
            }
            resp = client.post("/api/v1/cdn/generate-rules", json=payload)
            assert resp.status_code == 500
            assert "Failed to generate CDN rules" in resp.json()["detail"]

    def test_get_standards_success(self):
        """GET /api/v1/cdn/standards returns 200 with reference standards catalog."""
        resp = client.get("/api/v1/cdn/standards")
        assert resp.status_code == 200
        data = resp.json()
        assert "optimal_ttls" in data
        assert "conditional_headers_guide" in data
        assert "security_headers_standards" in data
        assert "anti_patterns_guide" in data

    def test_get_standards_internal_error_handling(self):
        """GET /api/v1/cdn/standards unexpected exception returns 500."""
        with patch.object(CdnEngine, "get_standards", side_effect=RuntimeError("Standards catalog failure")):
            resp = client.get("/api/v1/cdn/standards")
            assert resp.status_code == 500
            assert "Failed to retrieve CDN standards" in resp.json()["detail"]

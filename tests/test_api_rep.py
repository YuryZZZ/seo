"""Comprehensive tests for Robots Exclusion Protocol (REP) & Indexing Directive Conflict Resolution Engine (TASK-095)."""

import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient

from src.api.rep_engine import RepEngine
from src.api.schemas import (
    RepAuditRequest,
    RepAuditResult,
    RepBatchAuditRequest,
    RepBatchAuditResponse,
    RepConflictType,
    RepRuleFormat,
    RepRuleGenerateRequest,
    RepRuleGenerateResponse,
    RepStandardsCatalogResponse,
    RobotsDirectiveSet,
)
from src.main import app

client = TestClient(app)


# =====================================================================
# Unit Tests: RepEngine
# =====================================================================

class TestRepEngineUnit:
    """Unit tests for RepEngine parsing, conflict detection, batching, and rule generation."""

    def test_parse_directive_string_empty_or_none(self):
        """Should handle None or empty directive string gracefully."""
        res, warnings = RepEngine.parse_directive_string(None)
        assert res.raw_content == ""
        assert res.index is None
        assert res.follow is None
        assert warnings == []

        res2, warnings2 = RepEngine.parse_directive_string("   ")
        assert res2.raw_content == ""
        assert warnings2 == []

    def test_parse_directive_string_standard_keywords(self):
        """Should parse all, none, index, follow, and negation flags."""
        res, warnings = RepEngine.parse_directive_string("all, noarchive, nosnippet, noimageindex, notranslate")
        assert res.index is True
        assert res.follow is True
        assert res.noarchive is True
        assert res.nosnippet is True
        assert res.noimageindex is True
        assert res.notranslate is True
        assert len(warnings) == 0

        res_none, _ = RepEngine.parse_directive_string("none")
        assert res_none.index is False
        assert res_none.follow is False

    def test_parse_directive_string_contradictions(self):
        """Should detect contradictory directives like index + noindex, follow + nofollow."""
        _, w1 = RepEngine.parse_directive_string("index, noindex")
        assert any("Contradictory" in w for w in w1)

        _, w2 = RepEngine.parse_directive_string("noindex, index")
        assert any("Contradictory" in w for w in w2)

        _, w3 = RepEngine.parse_directive_string("follow, nofollow")
        assert any("Contradictory" in w for w in w3)

        _, w4 = RepEngine.parse_directive_string("nofollow, follow")
        assert any("Contradictory" in w for w in w4)

    def test_parse_directive_string_parameterized_directives(self):
        """Should parse parameterized directives and catch invalid types."""
        valid_str = "max-snippet:150, max-image-preview:large, max-video-preview:10, unavailable_after:2026-12-31"
        res, warnings = RepEngine.parse_directive_string(valid_str)
        assert res.max_snippet == 150
        assert res.max_image_preview == "large"
        assert res.max_video_preview == 10
        assert res.unavailable_after == "2026-12-31"
        assert len(warnings) == 0

        # Invalid integers and enum values
        invalid_str = "max-snippet:foo, max-image-preview:ultra, max-video-preview:bar, unknown-directive:123, random_token"
        res2, warnings2 = RepEngine.parse_directive_string(invalid_str)
        assert res2.max_snippet is None
        assert res2.max_image_preview is None
        assert res2.max_video_preview is None
        assert any("Invalid integer value for max-snippet" in w for w in warnings2)
        assert any("Invalid value for max-image-preview" in w for w in warnings2)
        assert any("Invalid integer value for max-video-preview" in w for w in warnings2)
        assert any("Unrecognized parameterized directive" in w for w in warnings2)
        assert any("Unrecognized robots directive token" in w for w in warnings2)

    def test_audit_url_clean_and_discover_ready(self):
        """Should audit clean indexable URL with Discover support and high health score."""
        req = RepAuditRequest(
            url="https://example.com/blog/article-1",
            html_meta_robots="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1",
            is_disallowed_in_robots_txt=False,
            is_in_sitemap=True,
        )
        res = RepEngine.audit_url(req)
        assert res.is_indexable is True
        assert res.is_followable is True
        assert res.is_discover_eligible is True
        assert res.is_snippet_allowed is True
        assert res.rep_health_score == 100.0
        assert len(res.conflicts_detected) == 0
        assert "All robots directives, headers, and protocol rules are harmonious" in res.recommendations[0]

    def test_audit_url_disallowed_and_noindex_critical_trap(self):
        """Should detect critical trap: blocked in robots.txt while having noindex."""
        req = RepAuditRequest(
            url="https://example.com/secret",
            html_meta_robots="noindex, follow",
            is_disallowed_in_robots_txt=True,
            is_in_sitemap=False,
        )
        res = RepEngine.audit_url(req)
        assert res.is_indexable is False
        assert RepConflictType.DISALLOWED_AND_NOINDEX in res.conflicts_detected
        assert res.rep_health_score <= 60.0
        assert any("CRITICAL TRAP" in d for d in res.conflict_details)
        assert any("Remove robots.txt Disallow rule" in r for r in res.recommendations)

    def test_audit_url_sitemap_with_noindex(self):
        """Should detect noindexed URL submitted inside XML sitemap."""
        req = RepAuditRequest(
            url="https://example.com/checkout/step-2",
            html_meta_robots="noindex, nofollow",
            is_disallowed_in_robots_txt=False,
            is_in_sitemap=True,
        )
        res = RepEngine.audit_url(req)
        assert res.is_indexable is False
        assert RepConflictType.SITEMAP_WITH_NOINDEX in res.conflicts_detected
        assert any("Sitemap Inconsistency" in d for d in res.conflict_details)

    def test_audit_url_header_vs_html_conflict(self):
        """Should detect conflict between HTTP X-Robots-Tag and HTML meta."""
        req = RepAuditRequest(
            url="https://example.com/page",
            html_meta_robots="index, follow",
            x_robots_tag_headers=["noindex", "nofollow"],
            is_disallowed_in_robots_txt=False,
            is_in_sitemap=False,
        )
        res = RepEngine.audit_url(req)
        # Most restrictive wins: noindex, nofollow
        assert res.is_indexable is False
        assert res.is_followable is False
        assert RepConflictType.HEADER_HTML_CONFLICT in res.conflicts_detected
        assert any("Header vs HTML mismatch" in d for d in res.conflict_details)

        # Test follow-only divergence to trigger line 204
        req_follow_only = RepAuditRequest(
            url="https://example.com/follow-conflict",
            html_meta_robots="index, follow",
            x_robots_tag_headers=["index, nofollow"],
        )
        res_follow_only = RepEngine.audit_url(req_follow_only)
        assert res_follow_only.is_indexable is True
        assert res_follow_only.is_followable is False
        assert RepConflictType.HEADER_HTML_CONFLICT in res_follow_only.conflicts_detected

    def test_audit_url_user_agent_conflict_googlebot(self):
        """Should detect user-agent override conflict (googlebot vs generic robots)."""
        req = RepAuditRequest(
            url="https://example.com/special",
            html_meta_robots="index, follow",
            html_meta_googlebot="noindex, follow",
        )
        res = RepEngine.audit_url(req)
        assert res.is_indexable is False
        assert RepConflictType.USER_AGENT_CONFLICT in res.conflicts_detected
        assert any("User-agent override" in d for d in res.conflict_details)

    def test_audit_url_snippet_suppression_and_discover_ineligible(self):
        """Should detect snippet suppression (nosnippet or max-snippet:0) and discover ineligibility."""
        req = RepAuditRequest(
            url="https://example.com/articles/news",
            html_meta_robots="index, follow, nosnippet",
        )
        res = RepEngine.audit_url(req)
        assert res.is_indexable is True
        assert res.is_snippet_allowed is False
        assert res.is_discover_eligible is False
        assert RepConflictType.SNIPPET_SUPPRESSION in res.conflicts_detected
        assert RepConflictType.DISCOVER_INELIGIBLE in res.conflicts_detected

    def test_audit_url_syntax_anomalies_and_contradictions(self):
        """Should flag contradictory and malformed tokens in directives."""
        req = RepAuditRequest(
            url="https://example.com/bad-syntax",
            html_meta_robots="index, noindex, invalid_token",
        )
        res = RepEngine.audit_url(req)
        assert RepConflictType.CONTRADICTORY_DIRECTIVES in res.conflicts_detected
        assert RepConflictType.MALFORMED_DIRECTIVE in res.conflicts_detected

    def test_audit_url_parameterized_precedence_and_unavailable_after(self):
        """Should aggregate min parameters and unavailable_after across sources."""
        req = RepAuditRequest(
            url="https://example.com/expiring",
            html_meta_robots="index, follow, max-snippet:300, max-video-preview:30, unavailable_after:2026-10-01",
            html_meta_googlebot="max-snippet:160, max-video-preview:10",
            x_robots_tag_headers=["max-image-preview:large", "noarchive"],
        )
        res = RepEngine.audit_url(req)
        assert res.effective_directives["max_snippet"] == 160
        assert res.effective_directives["max_video_preview"] == 10
        assert res.effective_directives["max_image_preview"] == "large"
        assert res.effective_directives["noarchive"] is True
        assert res.effective_directives["unavailable_after"] == "2026-10-01"

    def test_audit_batch_empty(self):
        """Should return empty response with 100 health score when no pages supplied."""
        req = RepBatchAuditRequest(pages=[])
        res = RepEngine.audit_batch(req)
        assert res.total_pages == 0
        assert res.overall_health_score == 100.0
        assert "No pages provided" in res.systemic_recommendations[0]

    def test_audit_batch_mixed_systemic_recommendations(self):
        """Should audit multiple pages, compute stats, and generate systemic recommendations."""
        pages = [
            # Clean
            RepAuditRequest(
                url="https://example.com/clean",
                html_meta_robots="index, follow, max-image-preview:large",
            ),
            # Disallowed and noindex
            RepAuditRequest(
                url="https://example.com/trap",
                html_meta_robots="noindex, follow",
                is_disallowed_in_robots_txt=True,
            ),
            # Sitemap with noindex
            RepAuditRequest(
                url="https://example.com/sitemap-issue",
                html_meta_robots="noindex, follow",
                is_in_sitemap=True,
            ),
            # Header vs HTML conflict
            RepAuditRequest(
                url="https://example.com/header-conflict",
                html_meta_robots="index, follow",
                x_robots_tag_headers=["noindex"],
            ),
            # Discover missing
            RepAuditRequest(
                url="https://example.com/discover-missing",
                html_meta_robots="index, follow",
            ),
        ]
        req = RepBatchAuditRequest(pages=pages)
        res = RepEngine.audit_batch(req)
        assert res.total_pages == 5
        assert res.indexable_count == 2
        assert res.noindex_count == 3
        assert res.conflict_count == 4
        assert res.discover_ready_count == 1
        assert res.overall_health_score <= 85.0
        assert any("URGENT" in r for r in res.systemic_recommendations)
        assert any("HIGH" in r for r in res.systemic_recommendations)
        assert any("MEDIUM" in r for r in res.systemic_recommendations)
        assert any("OPPORTUNITY" in r for r in res.systemic_recommendations)

    def test_audit_batch_all_clean(self):
        """Should report clean systemic recommendation when all pages are optimal."""
        pages = [
            RepAuditRequest(
                url="https://example.com/p1",
                html_meta_robots="index, follow, max-image-preview:large",
            ),
            RepAuditRequest(
                url="https://example.com/p2",
                html_meta_robots="index, follow, max-image-preview:large",
            ),
        ]
        req = RepBatchAuditRequest(pages=pages)
        res = RepEngine.audit_batch(req)
        assert res.total_pages == 2
        assert res.conflict_count == 0
        assert res.overall_health_score == 100.0
        assert "All audited URLs possess synchronized" in res.systemic_recommendations[0]

    def test_generate_rule_html(self):
        """Should generate valid HTML meta robots tag."""
        req = RepRuleGenerateRequest(
            format=RepRuleFormat.HTML,
            index=True,
            follow=True,
            enable_discover=True,
            allow_snippets=True,
            noarchive=True,
        )
        res = RepEngine.generate_rule(req)
        assert res.format == RepRuleFormat.HTML
        assert '<meta name="robots" content="' in res.code_snippet
        assert "max-image-preview:large" in res.code_snippet
        assert "noarchive" in res.code_snippet

    def test_generate_rule_nginx_and_apache(self):
        """Should generate valid Nginx and Apache headers."""
        req_nginx = RepRuleGenerateRequest(
            format=RepRuleFormat.NGINX,
            index=False,
            follow=False,
            noarchive=True,
        )
        res_nginx = RepEngine.generate_rule(req_nginx)
        assert 'add_header X-Robots-Tag "noindex, nofollow, noarchive" always;' in res_nginx.code_snippet

        req_apache = RepRuleGenerateRequest(
            format=RepRuleFormat.APACHE,
            index=True,
            follow=True,
            enable_discover=False,
            allow_snippets=False,
        )
        res_apache = RepEngine.generate_rule(req_apache)
        assert 'Header set X-Robots-Tag "index, follow, nosnippet"' in res_apache.code_snippet

    def test_generate_rule_nextjs(self):
        """Should generate valid Next.js App Router metadata."""
        req = RepRuleGenerateRequest(
            format=RepRuleFormat.NEXTJS,
            index=True,
            follow=True,
            enable_discover=True,
            allow_snippets=True,
            noarchive=False,
        )
        res = RepEngine.generate_rule(req)
        assert "export const metadata =" in res.code_snippet
        assert '"max-image-preview": "large"' in res.code_snippet

        # Test index=False Next.js path
        req_noindex = RepRuleGenerateRequest(
            format=RepRuleFormat.NEXTJS,
            index=False,
            follow=False,
            noarchive=True,
        )
        res_noindex = RepEngine.generate_rule(req_noindex)
        assert '"index": false' in res_noindex.code_snippet
        assert '"nocache": true' in res_noindex.code_snippet

    def test_generate_rule_unsupported_format(self):
        """Should raise ValueError if format is unrecognized."""
        req = RepRuleGenerateRequest(
            format=RepRuleFormat.HTML,
        )
        req.format = "unsupported_server"
        with pytest.raises(ValueError, match="Unsupported format"):
            RepEngine.generate_rule(req)

    def test_get_standards_catalog(self):
        """Should return authoritative dictionary of REP directives and rules."""
        cat = RepEngine.get_standards_catalog()
        assert "index" in cat.standard_directives
        assert "noindex" in cat.standard_directives
        assert "max-image-preview:[none|standard|large]" in cat.extended_google_directives
        assert "Disallowed but Noindexed" in cat.common_traps_and_pitfalls
        assert "Most Restrictive Wins" in cat.precedence_rules


# =====================================================================
# Integration Tests: FastAPI /api/v1/rep Endpoints
# =====================================================================

class TestRepApiIntegration:
    """Integration tests for FastAPI routes in src/api/routes/rep.py."""

    def test_audit_route_success(self):
        """POST /api/v1/rep/audit should return 200 OK with audit results."""
        payload = {
            "url": "https://example.com/products/shoes",
            "html_meta_robots": "index, follow, max-image-preview:large",
            "is_disallowed_in_robots_txt": False,
            "is_in_sitemap": True,
        }
        resp = client.post("/api/v1/rep/audit", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["url"] == "https://example.com/products/shoes"
        assert data["is_indexable"] is True
        assert data["rep_health_score"] == 100.0

    def test_audit_route_empty_url(self):
        """POST /api/v1/rep/audit should return 400 Bad Request when URL is empty."""
        payload = {"url": "   "}
        resp = client.post("/api/v1/rep/audit", json=payload)
        assert resp.status_code == 400
        assert "URL must not be empty" in resp.json()["detail"]

    def test_audit_route_value_error_handling(self):
        """POST /api/v1/rep/audit should handle ValueError as 400 Bad Request."""
        payload = {"url": "https://example.com"}
        with patch.object(RepEngine, "audit_url", side_effect=ValueError("Invalid audit configuration")):
            resp = client.post("/api/v1/rep/audit", json=payload)
            assert resp.status_code == 400
            assert "Invalid audit configuration" in resp.json()["detail"]

    def test_audit_route_error_handling(self):
        """POST /api/v1/rep/audit should return 500 Internal Server Error on unexpected exception."""
        payload = {"url": "https://example.com"}
        with patch.object(RepEngine, "audit_url", side_effect=Exception("Database connection timeout")):
            resp = client.post("/api/v1/rep/audit", json=payload)
            assert resp.status_code == 500
            assert "Failed to audit REP directives" in resp.json()["detail"]

    def test_audit_batch_route_success(self):
        """POST /api/v1/rep/audit-batch should return 200 OK with batch aggregation."""
        payload = {
            "pages": [
                {
                    "url": "https://example.com/page1",
                    "html_meta_robots": "index, follow, max-image-preview:large",
                },
                {
                    "url": "https://example.com/page2",
                    "html_meta_robots": "noindex, follow",
                    "is_disallowed_in_robots_txt": True,
                },
            ]
        }
        resp = client.post("/api/v1/rep/audit-batch", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_pages"] == 2
        assert data["conflict_count"] == 1

    def test_audit_batch_route_value_error_handling(self):
        """POST /api/v1/rep/audit-batch should handle ValueError as 400."""
        payload = {"pages": []}
        with patch.object(RepEngine, "audit_batch", side_effect=ValueError("Batch validation failed")):
            resp = client.post("/api/v1/rep/audit-batch", json=payload)
            assert resp.status_code == 400
            assert "Batch validation failed" in resp.json()["detail"]

    def test_audit_batch_route_error_handling(self):
        """POST /api/v1/rep/audit-batch should handle Exception as 500."""
        payload = {"pages": []}
        with patch.object(RepEngine, "audit_batch", side_effect=Exception("Batch pipeline crashed")):
            resp = client.post("/api/v1/rep/audit-batch", json=payload)
            assert resp.status_code == 500
            assert "Failed to audit REP batch" in resp.json()["detail"]

    def test_generate_rules_route_success(self):
        """POST /api/v1/rep/generate should return 200 OK with code snippet."""
        payload = {
            "format": "nginx",
            "index": True,
            "follow": True,
            "enable_discover": True,
            "allow_snippets": True,
            "noarchive": False,
        }
        resp = client.post("/api/v1/rep/generate", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["format"] == "nginx"
        assert "add_header X-Robots-Tag" in data["code_snippet"]

    def test_generate_rules_route_value_error_handling(self):
        """POST /api/v1/rep/generate should handle ValueError as 400."""
        payload = {"format": "nginx"}
        with patch.object(RepEngine, "generate_rule", side_effect=ValueError("Invalid rule parameters")):
            resp = client.post("/api/v1/rep/generate", json=payload)
            assert resp.status_code == 400
            assert "Invalid rule parameters" in resp.json()["detail"]

    def test_generate_rules_route_error_handling(self):
        """POST /api/v1/rep/generate should handle Exception as 500."""
        payload = {"format": "nginx"}
        with patch.object(RepEngine, "generate_rule", side_effect=Exception("Template generation error")):
            resp = client.post("/api/v1/rep/generate", json=payload)
            assert resp.status_code == 500
            assert "Failed to generate REP code" in resp.json()["detail"]

    def test_standards_route_success(self):
        """GET /api/v1/rep/standards should return 200 OK with standards catalog."""
        resp = client.get("/api/v1/rep/standards")
        assert resp.status_code == 200
        data = resp.json()
        assert "index" in data["standard_directives"]
        assert "Most Restrictive Wins" in data["precedence_rules"]

    def test_standards_route_error_handling(self):
        """GET /api/v1/rep/standards should handle Exception as 500."""
        with patch.object(RepEngine, "get_standards_catalog", side_effect=Exception("Catalog file missing")):
            resp = client.get("/api/v1/rep/standards")
            assert resp.status_code == 500
            assert "Failed to fetch REP standards catalog" in resp.json()["detail"]

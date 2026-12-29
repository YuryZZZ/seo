"""
Unit and Integration Tests for Hreflang & International Multi-Regional SEO Architecture Engine (TASK-090).
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.hreflang_engine import HreflangEngine
from src.api.main import app
from src.api.schemas import (
    HreflangAuditRequest,
    HreflangClusterItem,
    HreflangGenerateRequest,
    HreflangIssueCategory,
    HreflangIssueSeverity,
    HreflangTag,
)

client = TestClient(app)


# ==============================================================================
# 1. Unit Tests for HreflangEngine
# ==============================================================================

class TestHreflangEngineUnit:
    """Unit test suite for HreflangEngine protocol, normalization, and cluster validation."""

    def test_normalize_locale(self):
        """Test normalization and casing standardization for language, script, and region codes."""
        assert HreflangEngine.normalize_locale("EN") == "en"
        assert HreflangEngine.normalize_locale("en-us") == "en-US"
        assert HreflangEngine.normalize_locale("ES_mx") == "es-MX"
        assert HreflangEngine.normalize_locale("zh-hans") == "zh-Hans"
        assert HreflangEngine.normalize_locale("zh-hant-hk") == "zh-Hant-HK"
        assert HreflangEngine.normalize_locale("X-DEFAULT") == "x-default"
        assert HreflangEngine.normalize_locale("") == ""

    def test_validate_locale_valid(self):
        """Test validation of valid ISO 639-1, ISO 3166-1, ISO 15924, and x-default codes."""
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("en")
        assert is_valid is True
        assert norm == "en"
        assert err is None

        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("en-US")
        assert is_valid is True
        assert norm == "en-US"

        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("es-ES")
        assert is_valid is True
        assert norm == "es-ES"

        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("zh-Hans")
        assert is_valid is True
        assert norm == "zh-Hans"

        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("zh-Hans-CN")
        assert is_valid is True
        assert norm == "zh-Hans-CN"

        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("x-default")
        assert is_valid is True
        assert norm == "x-default"

    def test_validate_locale_common_mistakes_with_corrections(self):
        """Test detection and automated suggestions for common mistaken hreflang codes."""
        # en-UK -> en-GB
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("en-uk")
        assert is_valid is False
        assert suggestion == "en-GB"
        assert "en-GB" in err

        # jp -> ja
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("jp")
        assert is_valid is False
        assert suggestion == "ja"

        # zh-cn -> zh-Hans
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("zh-cn")
        assert is_valid is False
        assert suggestion == "zh-Hans"

    def test_validate_locale_invalid_codes(self):
        """Test rejection of invalid language, region, and script codes."""
        # Empty
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("")
        assert is_valid is False
        assert "cannot be empty" in err

        # Invalid language code
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("xx")
        assert is_valid is False
        assert "not a recognized ISO 639-1" in err

        # Invalid region code
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("en-ZZ")
        assert is_valid is False
        assert "not a recognized ISO 3166-1" in err

        # Invalid 4-letter script code
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("zh-Xxxx")
        assert is_valid is False
        assert "not a recognized ISO 15924" in err

        # Invalid 3-part script or region
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("zh-Xxxx-CN")
        assert is_valid is False
        assert "Invalid script code" in err

        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("zh-Hans-ZZ")
        assert is_valid is False
        assert "Invalid region code" in err

        # Country used as language in 2-part code (e.g. jp-US)
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("jp-US")
        assert is_valid is False
        assert suggestion == "ja"
        assert "not a recognized ISO 639-1" in err

        # Unsupported format (>3 parts)
        is_valid, norm, suggestion, err = HreflangEngine.validate_locale("en-US-extra-part")
        assert is_valid is False
        assert "Unsupported locale format" in err

    def test_is_absolute_url(self):
        """Test absolute HTTP/HTTPS URL verification."""
        assert HreflangEngine.is_absolute_url("https://example.com") is True
        assert HreflangEngine.is_absolute_url("http://example.com/en/page") is True
        assert HreflangEngine.is_absolute_url("/relative/path") is False
        assert HreflangEngine.is_absolute_url("ftp://example.com") is False
        assert HreflangEngine.is_absolute_url("") is False
        assert HreflangEngine.is_absolute_url(None) is False  # type: ignore

    def test_normalize_url(self):
        """Test URL normalization for cluster graph comparison."""
        assert (
            HreflangEngine.normalize_url("HTTPS://EXAMPLE.COM/page#section")
            == "https://example.com/page"
        )
        assert (
            HreflangEngine.normalize_url("https://example.com")
            == "https://example.com/"
        )
        assert (
            HreflangEngine.normalize_url("https://example.com/path?query=1")
            == "https://example.com/path?query=1"
        )
        assert HreflangEngine.normalize_url("") == ""

    def test_audit_cluster_perfect_pass(self):
        """Test a fully compliant multi-regional cluster with reciprocal tags and x-default."""
        tags = [
            HreflangTag(lang_code="en-US", url="https://example.com/us/page"),
            HreflangTag(lang_code="en-GB", url="https://example.com/uk/page"),
            HreflangTag(lang_code="es-ES", url="https://example.com/es/page"),
            HreflangTag(lang_code="x-default", url="https://example.com/page"),
        ]

        cluster = [
            HreflangClusterItem(url="https://example.com/us/page", tags=tags),
            HreflangClusterItem(url="https://example.com/uk/page", tags=tags),
            HreflangClusterItem(url="https://example.com/es/page", tags=tags),
            HreflangClusterItem(url="https://example.com/page", tags=tags),
        ]

        req = HreflangAuditRequest(cluster=cluster, check_x_default=True)
        resp = HreflangEngine.audit_cluster(req)

        assert resp.is_valid is True
        assert resp.overall_score == 100.0
        assert resp.total_urls_audited == 4
        assert resp.total_locales_detected == 4
        assert len(resp.issues) == 0
        assert "Cluster passed all international SEO checks" in resp.recommendations[0]

    def test_audit_cluster_missing_self_reference(self):
        """Test detection of missing self-referencing hreflang tag."""
        cluster = [
            HreflangClusterItem(
                url="https://example.com/us/page",
                tags=[
                    # Missing self-reference to us/page!
                    HreflangTag(lang_code="es-ES", url="https://example.com/es/page"),
                    HreflangTag(lang_code="x-default", url="https://example.com/page"),
                ],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)

        assert resp.is_valid is False
        assert any(i.category == HreflangIssueCategory.MISSING_SELF_REFERENCE for i in resp.issues)
        assert resp.overall_score < 100.0

    def test_audit_cluster_missing_reciprocal_return_tag(self):
        """Test detection of unreciprocated alternate reference."""
        page_us = HreflangClusterItem(
            url="https://example.com/us/page",
            tags=[
                HreflangTag(lang_code="en-US", url="https://example.com/us/page"),
                HreflangTag(lang_code="es-ES", url="https://example.com/es/page"),
            ],
        )
        page_es = HreflangClusterItem(
            url="https://example.com/es/page",
            tags=[
                # Page ES points only to itself, forgetting page US!
                HreflangTag(lang_code="es-ES", url="https://example.com/es/page"),
            ],
        )

        req = HreflangAuditRequest(cluster=[page_us, page_es], check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)

        assert resp.is_valid is False
        return_issues = [i for i in resp.issues if i.category == HreflangIssueCategory.MISSING_RETURN_TAG]
        assert len(return_issues) == 1
        assert "Reciprocal link missing" in return_issues[0].description

    def test_audit_cluster_relative_url_critical(self):
        """Test rejection of relative URLs in hreflang alternate declarations."""
        cluster = [
            HreflangClusterItem(
                url="https://example.com/us/page",
                tags=[
                    HreflangTag(lang_code="en-US", url="https://example.com/us/page"),
                    HreflangTag(lang_code="es-ES", url="/es/page"),  # Relative!
                ],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)

        assert resp.is_valid is False
        rel_issues = [i for i in resp.issues if i.category == HreflangIssueCategory.RELATIVE_URL]
        assert len(rel_issues) == 1
        assert rel_issues[0].severity == HreflangIssueSeverity.CRITICAL

    def test_audit_cluster_source_relative_url(self):
        """Test handling when source URL itself is relative."""
        cluster = [
            HreflangClusterItem(
                url="/relative-source",
                tags=[HreflangTag(lang_code="en", url="https://example.com/en")],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)
        assert any(i.category == HreflangIssueCategory.RELATIVE_URL for i in resp.issues)

    def test_audit_cluster_invalid_locale_syntax(self):
        """Test detection of invalid locale codes with and without automated suggestions in cluster audit."""
        cluster = [
            HreflangClusterItem(
                url="https://example.com/page",
                tags=[
                    HreflangTag(lang_code="en", url="https://example.com/page"),
                    HreflangTag(lang_code="en-uk", url="https://example.com/uk"),  # With suggestion en-GB
                    HreflangTag(lang_code="zz-99", url="https://example.com/zz"),  # Without suggestion
                ],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)
        assert resp.is_valid is False
        syntax_issues = [i for i in resp.issues if i.category == HreflangIssueCategory.SYNTAX_ERROR]
        assert len(syntax_issues) == 2
        assert any("en-GB" in i.remediation for i in syntax_issues)
        assert any("valid ISO 639-1" in i.remediation for i in syntax_issues)

    def test_audit_cluster_canonical_mismatch(self):
        """Test detection of canonical URL mismatch."""
        cluster = [
            HreflangClusterItem(
                url="https://example.com/us/page",
                canonical_url="https://example.com/us/canonical-master",
                tags=[
                    HreflangTag(lang_code="en-US", url="https://example.com/us/page"),
                ],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)

        assert any(i.category == HreflangIssueCategory.CANONICAL_MISMATCH for i in resp.issues)

    def test_audit_cluster_duplicate_locale(self):
        """Test detection of duplicate locale codes declared on the same page."""
        cluster = [
            HreflangClusterItem(
                url="https://example.com/us/page",
                tags=[
                    HreflangTag(lang_code="en-US", url="https://example.com/us/page"),
                    HreflangTag(lang_code="en-US", url="https://example.com/us/duplicate-page"),
                ],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)

        assert any(i.category == HreflangIssueCategory.DUPLICATE_LOCALE for i in resp.issues)

    def test_audit_cluster_missing_x_default_warning(self):
        """Test warning emitted when x-default is missing and check_x_default is True."""
        cluster = [
            HreflangClusterItem(
                url="https://example.com/us/page",
                tags=[
                    HreflangTag(lang_code="en-US", url="https://example.com/us/page"),
                ],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=True)
        resp = HreflangEngine.audit_cluster(req)

        assert any(i.category == HreflangIssueCategory.MISSING_X_DEFAULT for i in resp.issues)
        assert any("x-default" in r for r in resp.recommendations)

    def test_audit_cluster_asymmetric_external_page(self):
        """Test warning when alternate points to a page outside the audited cluster."""
        cluster = [
            HreflangClusterItem(
                url="https://example.com/us/page",
                tags=[
                    HreflangTag(lang_code="en-US", url="https://example.com/us/page"),
                    HreflangTag(lang_code="de-DE", url="https://example.com/de/page"),
                ],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)

        assert any(i.category == HreflangIssueCategory.ASYMMETRIC_CLUSTER for i in resp.issues)

    def test_audit_cluster_invalid_locale_syntax(self):
        """Test detection of invalid and mistaken locale codes in cluster audit."""
        cluster = [
            HreflangClusterItem(
                url="https://example.com/us/page",
                tags=[
                    HreflangTag(lang_code="en-US", url="https://example.com/us/page"),
                    HreflangTag(lang_code="en-uk", url="https://example.com/uk/page"),
                    HreflangTag(lang_code="xx", url="https://example.com/xx/page"),
                ],
            )
        ]
        req = HreflangAuditRequest(cluster=cluster, check_x_default=False)
        resp = HreflangEngine.audit_cluster(req)

        syntax_errors = [i for i in resp.issues if i.category == HreflangIssueCategory.SYNTAX_ERROR]
        assert len(syntax_errors) == 2
        assert any("en-GB" in i.remediation for i in syntax_errors)
        assert any("ISO 639-1" in i.remediation for i in syntax_errors)

    def test_generate_tags(self):
        """Test generation of HTML links, HTTP headers, and XML sitemap snippets."""
        url_map = {
            "en-US": "https://example.com/us",
            "es-ES": "https://example.com/es",
            "fr-FR": "https://example.com/fr",
        }
        req = HreflangGenerateRequest(
            url_map=url_map,
            default_url="https://example.com/global",
        )
        resp = HreflangEngine.generate_tags(req)

        assert resp.total_variants == 4

        # HTML
        assert '<link rel="alternate" hreflang="x-default" href="https://example.com/global" />' in resp.html_tags
        assert '<link rel="alternate" hreflang="en-US" href="https://example.com/us" />' in resp.html_tags

        # HTTP Header
        assert '<https://example.com/global>; rel="alternate"; hreflang="x-default"' in resp.http_header
        assert '<https://example.com/es>; rel="alternate"; hreflang="es-ES"' in resp.http_header

        # XML Sitemap
        assert '<xhtml:link rel="alternate" hreflang="x-default" href="https://example.com/global"/>' in resp.xml_sitemap_snippet
        assert '<xhtml:link rel="alternate" hreflang="fr-FR" href="https://example.com/fr"/>' in resp.xml_sitemap_snippet

    def test_get_catalog(self):
        """Test catalog reference retrieval."""
        catalog = HreflangEngine.get_catalog()
        assert "en" in catalog.supported_languages
        assert "US" in catalog.supported_regions
        assert "en-uk" in catalog.common_corrections
        assert catalog.common_corrections["en-uk"] == "en-GB"


# ==============================================================================
# 2. Integration Tests for Hreflang API Endpoints
# ==============================================================================

class TestHreflangApiIntegration:
    """Integration test suite for FastAPI /api/v1/hreflang routes."""

    def test_audit_route_success(self):
        """Test POST /api/v1/hreflang/audit with valid cluster."""
        payload = {
            "cluster": [
                {
                    "url": "https://example.com/us",
                    "tags": [
                        {"lang_code": "en-US", "url": "https://example.com/us"},
                        {"lang_code": "x-default", "url": "https://example.com/us"},
                    ],
                }
            ],
            "check_x_default": True,
        }
        resp = client.post("/api/v1/hreflang/audit", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_valid"] is True
        assert data["overall_score"] == 100.0
        assert data["total_urls_audited"] == 1

    def test_audit_route_validation_error_empty_cluster(self):
        """Test POST /api/v1/hreflang/audit with empty cluster rejects with 422."""
        resp = client.post("/api/v1/hreflang/audit", json={"cluster": []})
        assert resp.status_code == 422

    def test_generate_route_success(self):
        """Test POST /api/v1/hreflang/generate endpoint."""
        payload = {
            "url_map": {
                "en-US": "https://example.com/en-us",
                "de-DE": "https://example.com/de-de",
            },
            "default_url": "https://example.com/",
        }
        resp = client.post("/api/v1/hreflang/generate", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_variants"] == 3
        assert "hreflang=\"en-US\"" in data["html_tags"]
        assert "hreflang=\"de-DE\"" in data["http_header"]
        assert "xhtml:link" in data["xml_sitemap_snippet"]

    def test_generate_route_validation_error_empty_map(self):
        """Test POST /api/v1/hreflang/generate with empty map rejects with 422."""
        resp = client.post("/api/v1/hreflang/generate", json={"url_map": {}})
        assert resp.status_code == 422

    def test_catalog_route_success(self):
        """Test GET /api/v1/hreflang/catalog endpoint."""
        resp = client.get("/api/v1/hreflang/catalog")
        assert resp.status_code == 200
        data = resp.json()
        assert "en" in data["supported_languages"]
        assert "US" in data["supported_regions"]
        assert "jp" in data["common_corrections"]

    def test_audit_route_value_error_handling(self):
        """Test error handling when audit raises ValueError."""
        with patch.object(HreflangEngine, "audit_cluster", side_effect=ValueError("Invalid cluster data")):
            payload = {
                "cluster": [
                    {
                        "url": "https://example.com/us",
                        "tags": [{"lang_code": "en-US", "url": "https://example.com/us"}],
                    }
                ]
            }
            resp = client.post("/api/v1/hreflang/audit", json=payload)
            assert resp.status_code == 400
            assert "Invalid cluster data" in resp.json()["detail"]

    def test_audit_route_internal_server_error_handling(self):
        """Test error handling when audit raises unexpected Exception."""
        with patch.object(HreflangEngine, "audit_cluster", side_effect=RuntimeError("Unexpected DB crash")):
            payload = {
                "cluster": [
                    {
                        "url": "https://example.com/us",
                        "tags": [{"lang_code": "en-US", "url": "https://example.com/us"}],
                    }
                ]
            }
            resp = client.post("/api/v1/hreflang/audit", json=payload)
            assert resp.status_code == 500
            assert "Failed to audit hreflang cluster" in resp.json()["detail"]

    def test_generate_route_value_error_handling(self):
        """Test error handling when generate raises ValueError."""
        with patch.object(HreflangEngine, "generate_tags", side_effect=ValueError("Invalid locale map")):
            payload = {"url_map": {"en": "https://example.com"}}
            resp = client.post("/api/v1/hreflang/generate", json=payload)
            assert resp.status_code == 400
            assert "Invalid locale map" in resp.json()["detail"]

    def test_generate_route_internal_server_error_handling(self):
        """Test error handling when generate raises unexpected Exception."""
        with patch.object(HreflangEngine, "generate_tags", side_effect=RuntimeError("Unexpected generator crash")):
            payload = {"url_map": {"en": "https://example.com"}}
            resp = client.post("/api/v1/hreflang/generate", json=payload)
            assert resp.status_code == 500
            assert "Failed to generate hreflang tags" in resp.json()["detail"]

    def test_catalog_route_internal_server_error_handling(self):
        """Test error handling when catalog retrieval raises unexpected Exception."""
        with patch.object(HreflangEngine, "get_catalog", side_effect=RuntimeError("Catalog failure")):
            resp = client.get("/api/v1/hreflang/catalog")
            assert resp.status_code == 500
            assert "Failed to retrieve hreflang catalog" in resp.json()["detail"]

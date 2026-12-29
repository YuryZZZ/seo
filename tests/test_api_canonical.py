"""Unit and Integration Tests for Faceted Navigation & Query Parameter Canonicalization Engine (TASK-091).
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.canonical_engine import CanonicalEngine
from src.api.main import app
from src.api.schemas import (
    ParamCategory,
    ParamAction,
    UrlCanonicalizeRequest,
    FacetedClusterAnalysisRequest,
)

client = TestClient(app)


# ==============================================================================
# 1. Unit Tests for CanonicalEngine
# ==============================================================================

class TestCanonicalEngineUnit:
    """Unit test suite for CanonicalEngine parameter classification, URL normalization, and cluster auditing."""

    def test_normalize_url(self):
        """Test URL normalization: scheme/host lowercasing, port removal, fragment stripping, protocol-relative."""
        assert CanonicalEngine.normalize_url("HTTP://EXAMPLE.COM:80/path?a=1#section") == "http://example.com/path?a=1"
        assert CanonicalEngine.normalize_url("HTTPS://EXAMPLE.COM:443/products") == "https://example.com/products"
        assert CanonicalEngine.normalize_url("//store.example.com/item") == "https://store.example.com/item"
        assert CanonicalEngine.normalize_url("https://example.com:8443/custom-port") == "https://example.com:8443/custom-port"
        assert CanonicalEngine.normalize_url("https://example.com") == "https://example.com/"
        assert CanonicalEngine.normalize_url("") == ""
        assert CanonicalEngine.normalize_url(None) == ""  # type: ignore

    def test_classify_parameter_tracking(self):
        """Test classification of marketing and attribution tracking query parameters."""
        c = CanonicalEngine.classify_parameter("utm_source", "google")
        assert c.category == ParamCategory.TRACKING
        assert c.action == ParamAction.STRIP

        c = CanonicalEngine.classify_parameter("gclid", "xyz123")
        assert c.category == ParamCategory.TRACKING
        assert c.action == ParamAction.STRIP

        c = CanonicalEngine.classify_parameter("fbclid", "abc456")
        assert c.category == ParamCategory.TRACKING
        assert c.action == ParamAction.STRIP

        c = CanonicalEngine.classify_parameter("utm_custom_campaign", "spring")
        assert c.category == ParamCategory.TRACKING
        assert c.action == ParamAction.STRIP

        c = CanonicalEngine.classify_parameter("ga_source", "test")
        assert c.category == ParamCategory.TRACKING
        assert c.action == ParamAction.STRIP

    def test_classify_parameter_session(self):
        """Test classification of session state parameters."""
        c = CanonicalEngine.classify_parameter("session_id", "sess999")
        assert c.category == ParamCategory.SESSION
        assert c.action == ParamAction.STRIP

        c = CanonicalEngine.classify_parameter("phpsessid", "xyz")
        assert c.category == ParamCategory.SESSION
        assert c.action == ParamAction.STRIP

    def test_classify_parameter_sorting(self):
        """Test classification of sort and ordering parameters."""
        c = CanonicalEngine.classify_parameter("sort", "price_asc")
        assert c.category == ParamCategory.SORTING
        assert c.action == ParamAction.CANONICALIZE_TO_BASE

        c = CanonicalEngine.classify_parameter("order", "desc")
        assert c.category == ParamCategory.SORTING
        assert c.action == ParamAction.CANONICALIZE_TO_BASE

    def test_classify_parameter_pagination(self):
        """Test classification of pagination parameters (page 1 vs page > 1)."""
        c1 = CanonicalEngine.classify_parameter("page", "1")
        assert c1.category == ParamCategory.PAGINATION
        assert c1.action == ParamAction.STRIP

        c0 = CanonicalEngine.classify_parameter("page", "0")
        assert c0.action == ParamAction.STRIP

        c_empty = CanonicalEngine.classify_parameter("page", "")
        assert c_empty.action == ParamAction.STRIP

        c2 = CanonicalEngine.classify_parameter("page", "2")
        assert c2.category == ParamCategory.PAGINATION
        assert c2.action == ParamAction.PRESERVE

    def test_classify_parameter_facets(self):
        """Test classification of faceted navigation filter parameters."""
        c = CanonicalEngine.classify_parameter("color", "blue")
        assert c.category == ParamCategory.FILTER
        assert c.action == ParamAction.PRESERVE

        c_allowed = CanonicalEngine.classify_parameter("brand", "nike", allowed_facets={"brand", "category"})
        assert c_allowed.category == ParamCategory.FILTER
        assert c_allowed.action == ParamAction.PRESERVE

        c_unknown = CanonicalEngine.classify_parameter("custom_xyz", "val123")
        assert c_unknown.category == ParamCategory.UNKNOWN
        assert c_unknown.action == ParamAction.PRESERVE

    def test_canonicalize_url_clean(self):
        """Test canonicalization of a clean indexable URL."""
        res = CanonicalEngine.canonicalize_url("https://example.com/shoes")
        assert res.original_url == "https://example.com/shoes"
        assert res.canonical_url == "https://example.com/shoes"
        assert res.is_self_canonical is True
        assert res.is_indexable is True
        assert res.robots_directive == "index, follow"
        assert res.canonical_html_tag == '<link rel="canonical" href="https://example.com/shoes" />'
        assert res.canonical_header == 'Link: <https://example.com/shoes>; rel="canonical"'
        assert len(res.stripped_params) == 0

    def test_canonicalize_url_tracking_and_sorting(self):
        """Test stripping tracking parameters and canonicalizing sorted listing back to base."""
        raw = "https://example.com/shop?utm_source=newsletter&sort=price_asc&utm_medium=email"
        res = CanonicalEngine.canonicalize_url(raw)
        assert res.canonical_url == "https://example.com/shop"
        assert res.is_self_canonical is False
        assert res.is_indexable is False
        assert res.robots_directive == "noindex, follow"
        assert "utm_source" in res.stripped_params
        assert "utm_medium" in res.stripped_params
        assert "sort" in res.stripped_params

    def test_canonicalize_url_empty_and_default_pruning(self):
        """Test pruning empty values and redundant default values."""
        raw = "https://example.com/catalog?color=&page=1&sort=default&category=shoes"
        res = CanonicalEngine.canonicalize_url(
            raw,
            default_param_values={"category": "all"}
        )
        assert res.canonical_url == "https://example.com/catalog?category=shoes"
        assert "color" in res.stripped_params
        assert "page" in res.stripped_params
        assert "sort" in res.stripped_params

    def test_canonicalize_url_parameter_alphabetical_sorting(self):
        """Test query parameter sorting eliminates duplicate permutations."""
        url_a = "https://example.com/search?size=m&brand=nike&color=blue"
        url_b = "https://example.com/search?color=blue&size=m&brand=nike"
        res_a = CanonicalEngine.canonicalize_url(url_a, max_indexable_facets=3)
        res_b = CanonicalEngine.canonicalize_url(url_b, max_indexable_facets=3)
        assert res_a.canonical_url == res_b.canonical_url
        assert res_a.canonical_url == "https://example.com/search?brand=nike&color=blue&size=m"

    def test_canonicalize_url_pagination_handling(self):
        """Test Google-compliant pagination: page 1 stripped, page > 1 self-canonicalizes."""
        res_p1 = CanonicalEngine.canonicalize_url("https://example.com/blog?page=1")
        assert res_p1.canonical_url == "https://example.com/blog"
        assert res_p1.is_self_canonical is False

        res_p3 = CanonicalEngine.canonicalize_url("https://example.com/blog?page=3")
        assert res_p3.canonical_url == "https://example.com/blog?page=3"
        assert res_p3.is_self_canonical is True
        assert res_p3.is_indexable is True
        assert res_p3.robots_directive == "index, follow"

        # page_number parameter stripped via classification action
        res_pnum = CanonicalEngine.canonicalize_url("https://example.com/blog?page_number=1")
        assert res_pnum.canonical_url == "https://example.com/blog"
        assert "page_number" in res_pnum.stripped_params


    def test_canonicalize_url_combinatorial_facets_limit(self):
        """Test combinatorial faceted trap prevention: exceeding max facets marks noindex and prunes."""
        # 3 facets with max_indexable_facets=1 and allowed_indexable_facets=['brand']
        url = "https://example.com/shop?brand=adidas&color=black&size=10"
        res = CanonicalEngine.canonicalize_url(
            url,
            allowed_indexable_facets=["brand"],
            max_indexable_facets=1,
        )
        assert res.is_indexable is False
        assert res.robots_directive == "noindex, follow"
        assert res.canonical_url == "https://example.com/shop?brand=adidas"
        assert "color" in res.stripped_params
        assert "size" in res.stripped_params

        # Fallback when no allowed facets explicitly given
        res_no_allowed = CanonicalEngine.canonicalize_url(url, max_indexable_facets=1)
        assert res_no_allowed.is_indexable is False
        assert res_no_allowed.robots_directive == "noindex, follow"
        # Keeps only 1 facet
        assert "brand=adidas" in res_no_allowed.canonical_url

    def test_canonicalize_url_session_id(self):
        """Test session identifier detection, stripping, and cookie recommendation."""
        raw = "https://example.com/checkout?session_id=abcdef123456"
        res = CanonicalEngine.canonicalize_url(raw)
        assert res.canonical_url == "https://example.com/checkout"
        assert "session_id" in res.stripped_params
        assert any("cookie-based" in note.lower() for note in res.remediation_notes)

    def test_canonicalize_url_pagination_strip_custom_defaults(self):
        """Test pagination parameter stripped when default_param_values is custom/empty."""
        res = CanonicalEngine.canonicalize_url(
            "https://example.com/items?page=1",
            default_param_values={},
        )
        assert res.canonical_url == "https://example.com/items"
        assert "page" in res.stripped_params

    def test_canonicalize_url_empty_raises_value_error(self):
        """Test that empty URL strings raise ValueError."""
        with pytest.raises(ValueError, match="Input URL cannot be empty"):
            CanonicalEngine.canonicalize_url("")

        with pytest.raises(ValueError, match="Input URL cannot be empty"):
            CanonicalEngine.canonicalize_url("   ")

    def test_audit_faceted_cluster_empty_raises_value_error(self):
        """Test that empty URL batch raises ValueError."""
        with pytest.raises(ValueError, match="URL list cannot be empty"):
            CanonicalEngine.audit_faceted_cluster([])

    def test_audit_faceted_cluster_healthy(self):
        """Test auditing clean distinct URLs yields 0% waste and low risk."""
        urls = [
            "https://example.com/page1",
            "https://example.com/page2",
            "https://example.com/page3",
        ]
        res = CanonicalEngine.audit_faceted_cluster(urls)
        assert res.total_urls == 3
        assert res.unique_canonicals == 3
        assert res.duplicate_urls_count == 0
        assert res.crawl_budget_waste_ratio == 0.0
        assert res.crawl_risk_level == "low"
        assert len(res.suggested_robots_disallow) == 0

    def test_audit_faceted_cluster_high_waste_with_traps(self):
        """Test auditing URL cluster with sorting, tracking, and session traps."""
        urls = [
            "https://example.com/shop",
            "https://example.com/shop?utm_source=fb&sort=price",
            "https://example.com/shop?session_id=123",
            "https://example.com/shop?sort=date_desc",
            "https://example.com/shop?utm_medium=cpc",
            "https://example.com/blog",
            "https://example.com/blog?page=1",
        ]
        res = CanonicalEngine.audit_faceted_cluster(urls)
        assert res.total_urls == 7
        assert res.unique_canonicals == 2  # /shop and /blog
        assert res.duplicate_urls_count == 5
        assert res.crawl_budget_waste_ratio > 0.70
        assert res.crawl_risk_level == "critical"
        assert len(res.duplicate_clusters) >= 1
        assert res.duplicate_clusters[0].canonical_url == "https://example.com/shop"
        assert res.duplicate_clusters[0].variant_count == 5

        # Check robots.txt disallows
        disallows = res.suggested_robots_disallow
        assert any("session_id" in d for d in disallows)
        assert any("sort" in d for d in disallows)
        assert any("utm_" in d for d in disallows)

        # Check recommendations
        assert any("Severe crawl budget waste" in r for r in res.recommendations)
        assert any("Session parameters" in r for r in res.recommendations)
        assert any("Sorting parameters" in r for r in res.recommendations)

    def test_audit_faceted_cluster_moderate_and_high_risk_thresholds(self):
        """Test moderate (15-40%) and high (40-70%) waste risk thresholds."""
        # 10 URLs, 3 duplicates -> 30% waste -> moderate
        urls_moderate = [
            "https://example.com/p1", "https://example.com/p1?utm_source=a",
            "https://example.com/p2", "https://example.com/p2?utm_source=b",
            "https://example.com/p3", "https://example.com/p3?utm_source=c",
            "https://example.com/p4", "https://example.com/p5",
            "https://example.com/p6", "https://example.com/p7",
        ]
        res_mod = CanonicalEngine.audit_faceted_cluster(urls_moderate)
        assert res_mod.crawl_risk_level == "moderate"

        # 10 URLs, 5 duplicates -> 50% waste -> high
        urls_high = [
            "https://example.com/p1", "https://example.com/p1?utm_source=a", "https://example.com/p1?utm_source=b",
            "https://example.com/p2", "https://example.com/p2?utm_source=c", "https://example.com/p2?utm_source=d",
            "https://example.com/p3", "https://example.com/p4",
            "https://example.com/p5", "https://example.com/p6",
        ]
        res_high = CanonicalEngine.audit_faceted_cluster(urls_high)
        assert res_high.crawl_risk_level == "high"

    def test_canonicalize_url_edge_cases_and_whitespace_cluster(self):
        """Test edge cases: page=0 strip, non-facet param preservation in allowed/default facet policies, and whitespace URL pruning in cluster audit."""
        # 1. offset=0 (pagination action=STRIP) and unknown/language param with allowed facets
        raw_allowed = "https://example.com/catalog?offset=0&lang=en&color=blue&size=large&brand=nike&q=shoes"
        res_allowed = CanonicalEngine.canonicalize_url(
            raw_allowed,
            allowed_indexable_facets=["brand"],
            max_indexable_facets=1,
        )
        assert "offset" in res_allowed.stripped_params
        assert res_allowed.is_indexable is False
        assert "brand=nike" in res_allowed.canonical_url
        assert "lang=en" in res_allowed.canonical_url
        assert "q=shoes" in res_allowed.canonical_url

        # 2. default facets (allowed_facets_set is None/empty) with non-facet param
        raw_default = "https://example.com/catalog?color=blue&size=large&lang=en"
        res_default = CanonicalEngine.canonicalize_url(
            raw_default,
            max_indexable_facets=1,
        )
        assert res_default.is_indexable is False
        assert "lang=en" in res_default.canonical_url

        # 3. cluster audit with whitespace/empty URLs
        urls_with_whitespace = [
            "https://example.com/p1",
            "   ",
            "",
            "https://example.com/p1?utm_source=test",
        ]
        res_cluster = CanonicalEngine.audit_faceted_cluster(urls_with_whitespace)
        assert res_cluster.total_urls == 4
        assert res_cluster.unique_canonicals == 1

    def test_get_catalog(self):
        """Test retrieving recognized parameter catalog and guidelines."""
        catalog = CanonicalEngine.get_catalog()
        assert "utm_source" in catalog.tracking_parameters
        assert "session_id" in catalog.session_parameters
        assert "sort" in catalog.sorting_parameters
        assert "page" in catalog.pagination_parameters
        assert "tracking" in catalog.default_rules
        assert len(catalog.best_practices) >= 4


# ==============================================================================
# 2. Integration Tests for Canonical REST API Endpoints
# ==============================================================================

class TestCanonicalApiIntegration:
    """Integration test suite for FastAPI /api/v1/canonical endpoints."""

    def test_canonicalize_route_success(self):
        """Test POST /api/v1/canonical/canonicalize with tracking and sorting."""
        payload = {
            "url": "https://example.com/shop?utm_source=google&sort=rating&color=red",
            "allowed_indexable_facets": ["color"],
            "max_indexable_facets": 1,
        }
        response = client.post("/api/v1/canonical/canonicalize", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["canonical_url"] == "https://example.com/shop?color=red"
        assert data["is_indexable"] is False  # sorting stripped -> noindex
        assert data["robots_directive"] == "noindex, follow"
        assert "utm_source" in data["stripped_params"]
        assert "sort" in data["stripped_params"]
        assert "color" in data["preserved_params"]

    def test_canonicalize_route_validation_error_empty_url(self):
        """Test POST /api/v1/canonical/canonicalize rejects empty url with 422."""
        payload = {"url": ""}
        response = client.post("/api/v1/canonical/canonicalize", json=payload)
        assert response.status_code == 422

    def test_canonicalize_route_value_error_handling(self):
        """Test POST /api/v1/canonical/canonicalize handles engine ValueError with 400."""
        with patch.object(CanonicalEngine, "canonicalize_url", side_effect=ValueError("Invalid URL format")):
            payload = {"url": "https://example.com"}
            response = client.post("/api/v1/canonical/canonicalize", json=payload)
            assert response.status_code == 400
            assert "Invalid URL format" in response.json()["detail"]

    def test_canonicalize_route_internal_server_error_handling(self):
        """Test POST /api/v1/canonical/canonicalize handles unexpected errors with 500."""
        with patch.object(CanonicalEngine, "canonicalize_url", side_effect=RuntimeError("Engine failure")):
            payload = {"url": "https://example.com"}
            response = client.post("/api/v1/canonical/canonicalize", json=payload)
            assert response.status_code == 500
            assert "Failed to canonicalize URL" in response.json()["detail"]

    def test_audit_cluster_route_success(self):
        """Test POST /api/v1/canonical/audit-cluster with valid URL list."""
        payload = {
            "urls": [
                "https://example.com/items",
                "https://example.com/items?utm_source=twitter",
                "https://example.com/items?sort=price",
                "https://example.com/about",
            ],
            "max_indexable_facets": 1,
        }
        response = client.post("/api/v1/canonical/audit-cluster", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["total_urls"] == 4
        assert data["unique_canonicals"] == 2
        assert data["duplicate_urls_count"] == 2
        assert data["crawl_budget_waste_ratio"] == 0.50
        assert data["crawl_risk_level"] == "high"
        assert len(data["duplicate_clusters"]) == 1

    def test_audit_cluster_route_validation_error_empty_list(self):
        """Test POST /api/v1/canonical/audit-cluster rejects empty urls with 422."""
        payload = {"urls": []}
        response = client.post("/api/v1/canonical/audit-cluster", json=payload)
        assert response.status_code == 422

    def test_audit_cluster_route_value_error_handling(self):
        """Test POST /api/v1/canonical/audit-cluster handles engine ValueError with 400."""
        with patch.object(CanonicalEngine, "audit_faceted_cluster", side_effect=ValueError("Invalid cluster")):
            payload = {"urls": ["https://example.com"]}
            response = client.post("/api/v1/canonical/audit-cluster", json=payload)
            assert response.status_code == 400
            assert "Invalid cluster" in response.json()["detail"]

    def test_audit_cluster_route_internal_server_error_handling(self):
        """Test POST /api/v1/canonical/audit-cluster handles unexpected errors with 500."""
        with patch.object(CanonicalEngine, "audit_faceted_cluster", side_effect=RuntimeError("Cluster crash")):
            payload = {"urls": ["https://example.com"]}
            response = client.post("/api/v1/canonical/audit-cluster", json=payload)
            assert response.status_code == 500
            assert "Failed to audit cluster" in response.json()["detail"]

    def test_policies_route_success(self):
        """Test GET /api/v1/canonical/policies returns 200 and catalog."""
        response = client.get("/api/v1/canonical/policies")
        assert response.status_code == 200
        data = response.json()
        assert "utm_source" in data["tracking_parameters"]
        assert "session_id" in data["session_parameters"]
        assert "sorting" in data["default_rules"]
        assert len(data["best_practices"]) >= 4

    def test_policies_route_internal_server_error_handling(self):
        """Test GET /api/v1/canonical/policies handles unexpected errors with 500."""
        with patch.object(CanonicalEngine, "get_catalog", side_effect=RuntimeError("Catalog lookup error")):
            response = client.get("/api/v1/canonical/policies")
            assert response.status_code == 500
            assert "Failed to retrieve parameter policies" in response.json()["detail"]

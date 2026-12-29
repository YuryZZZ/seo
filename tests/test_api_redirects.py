"""Tests for HTTP Redirect Chain, Canonical Graph & PageRank Leak Resolution Engine (TASK-094)."""

import json
from unittest.mock import patch
from fastapi.testclient import TestClient
import pytest

from src.api.app import app
from src.api.redirect_engine import RedirectEngine
from src.api.schemas import (
    RedirectBatchAuditRequest,
    RedirectHop,
    RedirectIssueType,
    RedirectPair,
    RedirectRuleGenerateRequest,
    RedirectTraceRequest,
    ServerRuleFormat,
)

client = TestClient(app)


class TestRedirectEngineUnit:
    """Unit tests for RedirectEngine logic, loop detection, canonical reconciliation, and syntax generation."""

    def test_normalize_url(self):
        """Should normalize scheme, domain casing, and strip trailing slash cleanly."""
        assert RedirectEngine.normalize_url("HTTPS://Example.COM/Path/") == "https://example.com/Path"
        assert RedirectEngine.normalize_url("http://example.com:80/deep/page/?q=1") == "http://example.com:80/deep/page?q=1"
        assert RedirectEngine.normalize_url("https://example.com/") == "https://example.com/"
        assert RedirectEngine.normalize_url("/local/path/") == "/local/path"
        assert RedirectEngine.normalize_url("") == ""
        assert RedirectEngine.normalize_url(None) == ""

    def test_is_trailing_slash_or_case_only(self):
        """Should detect URLs that differ only in slash or casing."""
        assert RedirectEngine.is_trailing_slash_or_case_only("https://example.com/blog/", "https://example.com/blog")
        assert RedirectEngine.is_trailing_slash_or_case_only("https://example.com/Page", "https://example.com/page")
        assert not RedirectEngine.is_trailing_slash_or_case_only("https://example.com/page1", "https://example.com/page2")

    def test_trace_path_zero_hops_aligned(self):
        """Zero-hop request with aligned self-canonical should return clean 0% loss."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/article",
            hops=[],
            final_canonical_url="https://example.com/article",
        )
        res = RedirectEngine.trace_path(req)
        assert res.hop_count == 0
        assert res.final_url == "https://example.com/article"
        assert not res.has_loop
        assert res.canonical_aligned
        assert res.estimated_equity_loss_pct == 0.0
        assert len(res.issues) == 0

    def test_trace_path_zero_hops_canonical_mismatch(self):
        """Zero-hop request with different canonical URL should flag CANONICAL_MISMATCH."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/article?tracking=123",
            hops=[],
            final_canonical_url="https://example.com/article",
        )
        res = RedirectEngine.trace_path(req)
        assert res.hop_count == 0
        assert not res.canonical_aligned
        assert RedirectIssueType.CANONICAL_MISMATCH in res.issues
        assert res.estimated_equity_loss_pct == 15.0

    def test_trace_path_clean_single_hop(self):
        """Clean 1-hop 301 redirect should have minimal loss (2%) and no issues."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/old-page",
            hops=[
                RedirectHop(
                    from_url="https://example.com/old-page",
                    to_url="https://example.com/new-page",
                    status_code=301,
                    latency_ms=45.0,
                )
            ],
            final_canonical_url="https://example.com/new-page",
        )
        res = RedirectEngine.trace_path(req)
        assert res.hop_count == 1
        assert res.final_url == "https://example.com/new-page"
        assert not res.has_loop
        assert res.final_status_code == 301
        assert res.estimated_equity_loss_pct == 2.0
        assert res.total_latency_ms == 45.0
        assert len(res.issues) == 0

    def test_trace_path_loop_detection(self):
        """Circular cycle (A -> B -> A) should be detected as REDIRECT_LOOP with 100% loss."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/a",
            hops=[
                RedirectHop(from_url="https://example.com/a", to_url="https://example.com/b", status_code=301),
                RedirectHop(from_url="https://example.com/b", to_url="https://example.com/a", status_code=301),
            ],
        )
        res = RedirectEngine.trace_path(req)
        assert res.has_loop is True
        assert RedirectIssueType.REDIRECT_LOOP in res.issues
        assert res.estimated_equity_loss_pct == 100.0

    def test_trace_path_excessive_chain(self):
        """Multi-hop chain (>1 hop) should be flagged with direct redirect target recommendation."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/1",
            hops=[
                RedirectHop(from_url="https://example.com/1", to_url="https://example.com/2", status_code=301, latency_ms=50.0),
                RedirectHop(from_url="https://example.com/2", to_url="https://example.com/3", status_code=301, latency_ms=60.0),
                RedirectHop(from_url="https://example.com/3", to_url="https://example.com/4", status_code=301, latency_ms=70.0),
            ],
        )
        res = RedirectEngine.trace_path(req)
        assert res.hop_count == 3
        assert RedirectIssueType.EXCESSIVE_CHAIN in res.issues
        assert res.direct_redirect_target == "https://example.com/4"
        assert res.total_latency_ms == 180.0
        assert res.estimated_equity_loss_pct > 20.0

    def test_trace_path_temporary_leak(self):
        """Hops using 302/307 should trigger TEMPORARY_REDIRECT_LEAK."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/start",
            hops=[
                RedirectHop(from_url="https://example.com/start", to_url="https://example.com/landing", status_code=302),
            ],
        )
        res = RedirectEngine.trace_path(req)
        assert RedirectIssueType.TEMPORARY_REDIRECT_LEAK in res.issues
        assert res.estimated_equity_loss_pct >= 22.0

    def test_trace_path_protocol_downgrade(self):
        """Hop moving from HTTPS to HTTP should trigger PROTOCOL_DOWNGRADE."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/secure",
            hops=[
                RedirectHop(from_url="https://example.com/secure", to_url="http://example.com/insecure", status_code=301),
                RedirectHop(from_url="http://example.com/insecure", to_url="https://example.com/secure-final", status_code=301),
            ],
        )
        res = RedirectEngine.trace_path(req)
        assert RedirectIssueType.PROTOCOL_DOWNGRADE in res.issues

    def test_trace_path_broken_endpoint(self):
        """Chains terminating in 404/500 should trigger BROKEN_REDIRECT with 100% equity loss."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/broken",
            hops=[
                RedirectHop(from_url="https://example.com/broken", to_url="https://example.com/dead", status_code=404),
            ],
        )
        res = RedirectEngine.trace_path(req)
        assert RedirectIssueType.BROKEN_REDIRECT in res.issues
        assert res.estimated_equity_loss_pct == 100.0
        assert res.direct_redirect_target is None

    def test_trace_path_trailing_slash_inefficiency(self):
        """1-hop redirect differing only in trailing slash should trigger TRAILING_SLASH_INCONSISTENCY."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/category/",
            hops=[
                RedirectHop(from_url="https://example.com/category/", to_url="https://example.com/category", status_code=301),
            ],
        )
        res = RedirectEngine.trace_path(req)
        assert RedirectIssueType.TRAILING_SLASH_INCONSISTENCY in res.issues

    def test_trace_path_canonical_conflict(self):
        """Redirect terminating at URL X whose canonical points to URL Y should recommend direct target Y."""
        req = RedirectTraceRequest(
            initial_url="https://example.com/old",
            hops=[
                RedirectHop(from_url="https://example.com/old", to_url="https://example.com/intermediary", status_code=301),
            ],
            final_canonical_url="https://example.com/true-master",
        )
        res = RedirectEngine.trace_path(req)
        assert RedirectIssueType.CANONICAL_MISMATCH in res.issues
        assert not res.canonical_aligned
        assert res.direct_redirect_target == "https://example.com/true-master"

    def test_audit_batch_empty(self):
        """Empty trace batch should return pristine scores."""
        req = RedirectBatchAuditRequest(traces=[])
        res = RedirectEngine.audit_batch(req)
        assert res.total_traces == 0
        assert res.overall_health_score == 100.0
        assert res.average_equity_preservation_pct == 100.0
        assert len(res.trace_results) == 0

    def test_audit_batch_mixed(self):
        """Batch with clean, loop, chain, and broken paths should compute correct breakdown."""
        traces = [
            # Clean
            RedirectTraceRequest(
                initial_url="https://example.com/clean",
                hops=[RedirectHop(from_url="https://example.com/clean", to_url="https://example.com/dest", status_code=301)],
            ),
            # Loop
            RedirectTraceRequest(
                initial_url="https://example.com/l1",
                hops=[
                    RedirectHop(from_url="https://example.com/l1", to_url="https://example.com/l2", status_code=301),
                    RedirectHop(from_url="https://example.com/l2", to_url="https://example.com/l1", status_code=301),
                ],
            ),
            # Chain
            RedirectTraceRequest(
                initial_url="https://example.com/c1",
                hops=[
                    RedirectHop(from_url="https://example.com/c1", to_url="https://example.com/c2", status_code=301),
                    RedirectHop(from_url="https://example.com/c2", to_url="https://example.com/c3", status_code=301),
                ],
            ),
            # Broken
            RedirectTraceRequest(
                initial_url="https://example.com/b1",
                hops=[RedirectHop(from_url="https://example.com/b1", to_url="https://example.com/404", status_code=404)],
            ),
        ]
        req = RedirectBatchAuditRequest(traces=traces)
        res = RedirectEngine.audit_batch(req)
        assert res.total_traces == 4
        assert res.clean_count == 1
        assert res.loop_count == 1
        assert res.chained_count == 1
        assert res.broken_count == 1
        assert res.overall_health_score < 80.0
        assert res.average_equity_preservation_pct < 80.0
        assert len(res.recommendations) >= 3

    def test_generate_server_rules_nginx(self):
        """Should generate correct Nginx rewrite rules."""
        req = RedirectRuleGenerateRequest(
            redirect_pairs=[
                RedirectPair(source="/old-path", target="/new-path"),
                RedirectPair(source="https://example.com/promo", target="https://example.com/offers"),
            ],
            format=ServerRuleFormat.NGINX,
            status_code=301,
        )
        res = RedirectEngine.generate_server_rules(req)
        assert res.format == ServerRuleFormat.NGINX
        assert res.rule_count == 2
        assert res.file_extension == "conf"
        assert "rewrite ^/old\\-path$ /new-path permanent;" in res.configuration_content
        assert "rewrite ^/promo$ https://example.com/offers permanent;" in res.configuration_content

    def test_generate_server_rules_apache(self):
        """Should generate correct Apache .htaccess rules."""
        req = RedirectRuleGenerateRequest(
            redirect_pairs=[RedirectPair(source="/old", target="/new")],
            format=ServerRuleFormat.APACHE,
            status_code=301,
        )
        res = RedirectEngine.generate_server_rules(req)
        assert res.format == ServerRuleFormat.APACHE
        assert res.file_extension == "htaccess"
        assert "Redirect 301 /old /new" in res.configuration_content

    def test_generate_server_rules_cloudflare(self):
        """Should generate correct Cloudflare JSON rules."""
        req = RedirectRuleGenerateRequest(
            redirect_pairs=[RedirectPair(source="https://example.com/old", target="https://example.com/new")],
            format=ServerRuleFormat.CLOUDFLARE,
            status_code=301,
        )
        res = RedirectEngine.generate_server_rules(req)
        assert res.format == ServerRuleFormat.CLOUDFLARE
        assert res.file_extension == "json"
        parsed = json.loads(res.configuration_content)
        assert len(parsed) == 1
        assert parsed[0]["source_url"] == "https://example.com/old"
        assert parsed[0]["status_code"] == 301

    def test_generate_server_rules_nextjs(self):
        """Should generate correct Next.js configuration format."""
        req = RedirectRuleGenerateRequest(
            redirect_pairs=[RedirectPair(source="/legacy-blog", target="/blog")],
            format=ServerRuleFormat.NEXTJS,
            status_code=301,
        )
        res = RedirectEngine.generate_server_rules(req)
        assert res.format == ServerRuleFormat.NEXTJS
        assert res.file_extension == "js"
        assert "async redirects()" in res.configuration_content
        assert '"source": "/legacy-blog"' in res.configuration_content
        assert '"permanent": true' in res.configuration_content

    def test_generate_server_rules_empty_pairs(self):
        """Should raise ValueError if redirect_pairs is empty."""
        req = RedirectRuleGenerateRequest(redirect_pairs=[], format=ServerRuleFormat.NGINX)
        with pytest.raises(ValueError, match="At least one redirect pair"):
            RedirectEngine.generate_server_rules(req)

    def test_get_standards_catalog(self):
        """Should return reference catalog of status codes and PageRank limits."""
        cat = RedirectEngine.get_standards_catalog()
        assert "301" in cat.status_code_reference
        assert "308" in cat.status_code_reference
        assert "1-Hop 301/308" in cat.pagerank_preservation_guidelines
        assert "nginx" in cat.server_syntax_templates
        assert "Googlebot Limit" in cat.crawler_limits

    def test_audit_batch_temp_and_canonical_recommendations(self):
        """Should include recommendations for temporary leaks and canonical conflicts."""
        traces = [
            # Temp leak
            RedirectTraceRequest(
                initial_url="https://example.com/t1",
                hops=[RedirectHop(from_url="https://example.com/t1", to_url="https://example.com/t2", status_code=302)],
            ),
            # Canonical conflict
            RedirectTraceRequest(
                initial_url="https://example.com/cn1",
                hops=[RedirectHop(from_url="https://example.com/cn1", to_url="https://example.com/cn2", status_code=301)],
                final_canonical_url="https://example.com/canonical-master",
            ),
        ]
        req = RedirectBatchAuditRequest(traces=traces)
        res = RedirectEngine.audit_batch(req)
        assert any("temporary redirect" in rec for rec in res.recommendations)
        assert any("rel='canonical'" in rec for rec in res.recommendations)

    def test_generate_server_rules_unsupported_format(self):
        """Should raise ValueError when unsupported server format is supplied directly."""
        req = RedirectRuleGenerateRequest(
            redirect_pairs=[RedirectPair(source="/a", target="/b")],
            format=ServerRuleFormat.NGINX,
        )
        req.format = "unsupported_custom_server"
        with pytest.raises(ValueError, match="Unsupported server configuration format"):
            RedirectEngine.generate_server_rules(req)


class TestRedirectApiIntegration:
    """Integration tests for FastAPI /api/v1/redirects endpoints."""

    def test_trace_route_success(self):
        """POST /api/v1/redirects/trace should return 200 OK with trace analysis."""
        payload = {
            "initial_url": "https://example.com/old",
            "hops": [
                {
                    "from_url": "https://example.com/old",
                    "to_url": "https://example.com/new",
                    "status_code": 301,
                    "latency_ms": 35.5,
                }
            ],
            "final_canonical_url": "https://example.com/new",
        }
        response = client.post("/api/v1/redirects/trace", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["initial_url"] == "https://example.com/old"
        assert data["final_url"] == "https://example.com/new"
        assert data["hop_count"] == 1
        assert not data["has_loop"]
        assert data["canonical_aligned"]

    def test_trace_route_empty_url(self):
        """POST /api/v1/redirects/trace should reject empty initial URL with 400."""
        payload = {"initial_url": "   ", "hops": []}
        response = client.post("/api/v1/redirects/trace", json=payload)
        assert response.status_code == 400
        assert "Initial URL must not be empty" in response.json()["detail"]

    def test_trace_route_value_error_handling(self):
        """POST /api/v1/redirects/trace should handle ValueError with 400."""
        with patch.object(RedirectEngine, "trace_path", side_effect=ValueError("Invalid hop configuration")):
            payload = {"initial_url": "https://example.com/start", "hops": []}
            response = client.post("/api/v1/redirects/trace", json=payload)
            assert response.status_code == 400
            assert "Invalid hop configuration" in response.json()["detail"]

    def test_trace_route_error_handling(self):
        """POST /api/v1/redirects/trace should handle unexpected exceptions with 500."""
        with patch.object(RedirectEngine, "trace_path", side_effect=Exception("Network timeout")):
            payload = {"initial_url": "https://example.com/start", "hops": []}
            response = client.post("/api/v1/redirects/trace", json=payload)
            assert response.status_code == 500
            assert "Failed to trace redirect path" in response.json()["detail"]

    def test_audit_batch_route_success(self):
        """POST /api/v1/redirects/audit-batch should return 200 OK with summary statistics."""
        payload = {
            "traces": [
                {
                    "initial_url": "https://example.com/page-a",
                    "hops": [
                        {"from_url": "https://example.com/page-a", "to_url": "https://example.com/page-b", "status_code": 301}
                    ],
                }
            ]
        }
        response = client.post("/api/v1/redirects/audit-batch", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["total_traces"] == 1
        assert data["clean_count"] == 1
        assert data["overall_health_score"] == 100.0

    def test_audit_batch_route_value_error_handling(self):
        """POST /api/v1/redirects/audit-batch should handle ValueError with 400."""
        with patch.object(RedirectEngine, "audit_batch", side_effect=ValueError("Invalid trace batch")):
            payload = {"traces": []}
            response = client.post("/api/v1/redirects/audit-batch", json=payload)
            assert response.status_code == 400
            assert "Invalid trace batch" in response.json()["detail"]

    def test_audit_batch_route_error_handling(self):
        """POST /api/v1/redirects/audit-batch should handle unexpected exceptions with 500."""
        with patch.object(RedirectEngine, "audit_batch", side_effect=Exception("Database error")):
            payload = {"traces": []}
            response = client.post("/api/v1/redirects/audit-batch", json=payload)
            assert response.status_code == 500
            assert "Failed to audit redirect batch" in response.json()["detail"]

    def test_generate_rules_route_success(self):
        """POST /api/v1/redirects/generate-rules should return 200 OK with configuration."""
        payload = {
            "redirect_pairs": [{"source": "/v1", "target": "/v2"}],
            "format": "nginx",
            "status_code": 301,
        }
        response = client.post("/api/v1/redirects/generate-rules", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["format"] == "nginx"
        assert data["rule_count"] == 1
        assert "rewrite ^/v1$ /v2 permanent;" in data["configuration_content"]

    def test_generate_rules_route_empty_pairs(self):
        """POST /api/v1/redirects/generate-rules should reject empty pairs with 400."""
        payload = {"redirect_pairs": [], "format": "nginx"}
        response = client.post("/api/v1/redirects/generate-rules", json=payload)
        assert response.status_code == 400
        assert "At least one redirect pair" in response.json()["detail"]

    def test_generate_rules_route_value_error_handling(self):
        """POST /api/v1/redirects/generate-rules should handle ValueError with 400."""
        with patch.object(RedirectEngine, "generate_server_rules", side_effect=ValueError("Invalid pair format")):
            payload = {"redirect_pairs": [{"source": "/a", "target": "/b"}], "format": "nginx"}
            response = client.post("/api/v1/redirects/generate-rules", json=payload)
            assert response.status_code == 400
            assert "Invalid pair format" in response.json()["detail"]

    def test_generate_rules_route_error_handling(self):
        """POST /api/v1/redirects/generate-rules should handle unexpected exceptions with 500."""
        with patch.object(RedirectEngine, "generate_server_rules", side_effect=Exception("Syntax generation failed")):
            payload = {"redirect_pairs": [{"source": "/a", "target": "/b"}], "format": "nginx"}
            response = client.post("/api/v1/redirects/generate-rules", json=payload)
            assert response.status_code == 500
            assert "Failed to generate server rules" in response.json()["detail"]

    def test_standards_route_success(self):
        """GET /api/v1/redirects/standards should return 200 OK with standards catalog."""
        response = client.get("/api/v1/redirects/standards")
        assert response.status_code == 200
        data = response.json()
        assert "301" in data["status_code_reference"]
        assert "nginx" in data["server_syntax_templates"]

    def test_standards_route_error_handling(self):
        """GET /api/v1/redirects/standards should handle unexpected exceptions with 500."""
        with patch.object(RedirectEngine, "get_standards_catalog", side_effect=Exception("Disk read error")):
            response = client.get("/api/v1/redirects/standards")
            assert response.status_code == 500
            assert "Failed to fetch redirect standards catalog" in response.json()["detail"]

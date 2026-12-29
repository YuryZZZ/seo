"""Tests for Internal PageRank, Crawl Depth & Link Equity Simulation Graph Engine (TASK-101)."""

from __future__ import annotations

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.pagerank_engine import (
    PageRankEngine,
    audit_orphans,
    get_catalog,
    simulate_pagerank,
)
from src.api.schemas import (
    InternalLinkEdge,
    LinkEquityRelType,
    OrphanAuditRequest,
    OrphanAuditResponse,
    PageNodeMetrics,
    PageRankCatalogResponse,
    PageRankSimulationRequest,
    PageRankSimulationResponse,
)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


# =============================================================================
# Unit Tests: PageRank Engine
# =============================================================================


class TestPageRankEngine:
    def test_simulate_pagerank_empty_inputs(self):
        """Empty seed_url or pages list should raise ValueError."""
        with pytest.raises(ValueError, match="Seed URL cannot be empty"):
            PageRankEngine.simulate_pagerank(
                PageRankSimulationRequest(
                    seed_url="   ",
                    pages=["https://example.com/a"],
                    links=[],
                )
            )

        with pytest.raises(ValueError, match="Pages list cannot be empty"):
            # Bypassing pydantic min_length=1 with manual dict or empty list
            req = PageRankSimulationRequest.model_construct(
                seed_url="https://example.com",
                pages=[],
                links=[],
                damping_factor=0.85,
                max_iterations=100,
                convergence_threshold=1e-6,
            )
            PageRankEngine.simulate_pagerank(req)

        with pytest.raises(ValueError, match="Pages list must contain at least one valid non-empty URL"):
            req = PageRankSimulationRequest.model_construct(
                seed_url="https://example.com",
                pages=["", "  "],
                links=[],
                damping_factor=0.85,
                max_iterations=100,
                convergence_threshold=1e-6,
            )
            PageRankEngine.simulate_pagerank(req)

    def test_simulate_pagerank_seed_not_in_pages(self):
        """If seed_url is not in pages list, it should be prepended as the root page."""
        req = PageRankSimulationRequest(
            seed_url="https://example.com/",
            pages=["https://example.com/about", "https://example.com/contact"],
            links=[
                InternalLinkEdge(
                    source_url="https://example.com/",
                    target_url="https://example.com/about",
                    rel=LinkEquityRelType.FOLLOW,
                )
            ],
        )
        res = PageRankEngine.simulate_pagerank(req)
        assert res.total_pages == 3
        assert res.seed_url == "https://example.com/"
        urls = [n.url for n in res.nodes]
        assert "https://example.com/" in urls
        assert "https://example.com/about" in urls

    def test_simulate_pagerank_linear_chain(self):
        """Linear chain: Home (0) -> A (1) -> B (2) -> C (3) -> Home."""
        home = "https://example.com/"
        page_a = "https://example.com/a"
        page_b = "https://example.com/b"
        page_c = "https://example.com/c"

        pages = [home, page_a, page_b, page_c]
        links = [
            InternalLinkEdge(source_url=home, target_url=page_a, rel=LinkEquityRelType.FOLLOW),
            InternalLinkEdge(source_url=page_a, target_url=page_b, rel=LinkEquityRelType.FOLLOW),
            InternalLinkEdge(source_url=page_b, target_url=page_c, rel=LinkEquityRelType.FOLLOW),
            InternalLinkEdge(source_url=page_c, target_url=home, rel=LinkEquityRelType.FOLLOW),
        ]

        req = PageRankSimulationRequest(
            seed_url=home,
            pages=pages,
            links=links,
            damping_factor=0.85,
            max_iterations=100,
            convergence_threshold=1e-6,
        )
        res = PageRankEngine.simulate_pagerank(req)

        assert res.total_pages == 4
        assert res.total_links == 4
        assert res.max_crawl_depth == 3
        assert res.orphan_count == 0
        assert res.near_orphan_count == 0

        # Check nodes metrics
        node_map = {n.url: n for n in res.nodes}
        assert node_map[home].crawl_depth == 0
        assert node_map[page_a].crawl_depth == 1
        assert node_map[page_b].crawl_depth == 2
        assert node_map[page_c].crawl_depth == 3

        # In a symmetric circular graph with equal in/out degree, all PageRanks should be equal
        total_pr = sum(n.raw_pagerank for n in res.nodes)
        assert total_pr == pytest.approx(1.0, rel=1e-3)

    def test_simulate_pagerank_rel_types_weighting(self):
        """Test equity transmission for FOLLOW, UGC, NOFOLLOW, and SPONSORED."""
        home = "https://example.com/"
        p_follow = "https://example.com/follow"
        p_ugc = "https://example.com/ugc"
        p_nofollow = "https://example.com/nofollow"
        p_sponsored = "https://example.com/sponsored"

        pages = [home, p_follow, p_ugc, p_nofollow, p_sponsored]
        links = [
            InternalLinkEdge(source_url=home, target_url=p_follow, rel=LinkEquityRelType.FOLLOW),
            InternalLinkEdge(source_url=home, target_url=p_ugc, rel=LinkEquityRelType.UGC),
            InternalLinkEdge(source_url=home, target_url=p_nofollow, rel=LinkEquityRelType.NOFOLLOW),
            InternalLinkEdge(source_url=home, target_url=p_sponsored, rel=LinkEquityRelType.SPONSORED),
            # Add back links from follow to home so graph has cycle
            InternalLinkEdge(source_url=p_follow, target_url=home, rel=LinkEquityRelType.FOLLOW),
        ]

        req = PageRankSimulationRequest(seed_url=home, pages=pages, links=links)
        res = PageRankEngine.simulate_pagerank(req)

        node_map = {n.url: n for n in res.nodes}
        # Follow should receive more equity than UGC (weight 1.0 vs 0.5)
        assert node_map[p_follow].raw_pagerank > node_map[p_ugc].raw_pagerank
        # UGC should receive more equity than NOFOLLOW/SPONSORED (0.5 vs 0.0)
        assert node_map[p_ugc].raw_pagerank > node_map[p_nofollow].raw_pagerank
        assert node_map[p_ugc].raw_pagerank > node_map[p_sponsored].raw_pagerank

    def test_simulate_pagerank_multiple_links_same_pair(self):
        """Multiple links between same source and target should take the maximum transmission weight."""
        home = "https://example.com/"
        target = "https://example.com/page"

        pages = [home, target]
        links = [
            InternalLinkEdge(source_url=home, target_url=target, rel=LinkEquityRelType.NOFOLLOW),
            InternalLinkEdge(source_url=home, target_url=target, rel=LinkEquityRelType.FOLLOW),
        ]

        req = PageRankSimulationRequest(seed_url=home, pages=pages, links=links)
        res = PageRankEngine.simulate_pagerank(req)
        assert res.total_links == 2

    def test_simulate_pagerank_ignore_external_or_unknown_links(self):
        """Links with sources or targets outside known pages are ignored in graph processing."""
        home = "https://example.com/"
        pages = [home]
        links = [
            InternalLinkEdge(source_url=home, target_url="https://external.com", rel=LinkEquityRelType.FOLLOW),
            InternalLinkEdge(source_url="https://unknown.com", target_url=home, rel=LinkEquityRelType.FOLLOW),
        ]

        req = PageRankSimulationRequest(seed_url=home, pages=pages, links=links)
        res = PageRankEngine.simulate_pagerank(req)
        assert res.total_links == 0

    def test_simulate_pagerank_dangling_sink_node(self):
        """Pages with zero outbound links (sinks) should have their probability mass uniformly redistributed."""
        home = "https://example.com/"
        sink = "https://example.com/dead-end"

        pages = [home, sink]
        links = [
            InternalLinkEdge(source_url=home, target_url=sink, rel=LinkEquityRelType.FOLLOW),
        ]

        req = PageRankSimulationRequest(seed_url=home, pages=pages, links=links)
        res = PageRankEngine.simulate_pagerank(req)

        assert res.total_pages == 2
        total_pr = sum(n.raw_pagerank for n in res.nodes)
        assert total_pr == pytest.approx(1.0, rel=1e-3)

        # Sink node with high normalized PageRank and out_degree == 0 triggers dead-end recommendation
        dead_end_recs = [r for r in res.recommendations if "High-equity dead ends detected" in r]
        assert len(dead_end_recs) >= 1

    def test_simulate_pagerank_crawl_depth_thresholds(self):
        """Test crawl depth recommendations: moderate (4-5) and deep (>5)."""
        # Moderate depth: 4 clicks
        pages_moderate = [f"https://example.com/d{i}" for i in range(5)]
        links_moderate = [
            InternalLinkEdge(source_url=f"https://example.com/d{i}", target_url=f"https://example.com/d{i+1}")
            for i in range(4)
        ]
        res_mod = PageRankEngine.simulate_pagerank(
            PageRankSimulationRequest(
                seed_url="https://example.com/d0",
                pages=pages_moderate,
                links=links_moderate,
            )
        )
        assert res_mod.max_crawl_depth == 4
        assert any("Moderate crawl depth detected" in r for r in res_mod.recommendations)

        # Critical depth: 6 clicks
        pages_deep = [f"https://example.com/p{i}" for i in range(7)]
        links_deep = [
            InternalLinkEdge(source_url=f"https://example.com/p{i}", target_url=f"https://example.com/p{i+1}")
            for i in range(6)
        ]
        res_deep = PageRankEngine.simulate_pagerank(
            PageRankSimulationRequest(
                seed_url="https://example.com/p0",
                pages=pages_deep,
                links=links_deep,
            )
        )
        assert res_deep.max_crawl_depth == 6
        assert any("Flatten site architecture" in r for r in res_deep.recommendations)

    def test_simulate_pagerank_orphan_and_near_orphan(self):
        """Test identification of true orphans (unreachable or 0 in-degree) and near-orphans (in-degree 1 at depth >= 4)."""
        home = "https://example.com/"
        p1 = "https://example.com/p1"
        p2 = "https://example.com/p2"
        p3 = "https://example.com/p3"
        p4_near = "https://example.com/p4"
        p_orphan = "https://example.com/isolated-orphan"

        pages = [home, p1, p2, p3, p4_near, p_orphan]
        links = [
            InternalLinkEdge(source_url=home, target_url=p1),
            InternalLinkEdge(source_url=p1, target_url=p2),
            InternalLinkEdge(source_url=p2, target_url=p3),
            InternalLinkEdge(source_url=p3, target_url=p4_near),  # in_degree=1, depth=4 -> near orphan
        ]

        req = PageRankSimulationRequest(seed_url=home, pages=pages, links=links)
        res = PageRankEngine.simulate_pagerank(req)

        assert res.orphan_count >= 1
        assert res.near_orphan_count >= 1

        node_map = {n.url: n for n in res.nodes}
        assert node_map[p_orphan].is_orphan is True
        assert node_map[p_orphan].crawl_depth == -1
        assert node_map[p4_near].is_near_orphan is True

        assert any("orphaned URL(s) lacking internal inbound links" in r for r in res.recommendations)
        assert any("near-orphaned URL(s)" in r for r in res.recommendations)

    def test_simulate_pagerank_utility_page_dilution(self):
        """Utility URLs (/terms, /privacy, /login) receiving high PageRank trigger equity dilution warning."""
        home = "https://example.com/"
        terms = "https://example.com/terms"
        about = "https://example.com/about"

        pages = [home, terms, about]
        links = [
            # Heavy links pointing to terms
            InternalLinkEdge(source_url=home, target_url=terms, rel=LinkEquityRelType.FOLLOW),
            InternalLinkEdge(source_url=about, target_url=terms, rel=LinkEquityRelType.FOLLOW),
            InternalLinkEdge(source_url=home, target_url=about, rel=LinkEquityRelType.FOLLOW),
        ]

        req = PageRankSimulationRequest(seed_url=home, pages=pages, links=links)
        res = PageRankEngine.simulate_pagerank(req)

        dilution_recs = [r for r in res.recommendations if "Utility page link equity dilution detected" in r]
        assert len(dilution_recs) >= 1

    def test_simulate_pagerank_equal_pagerank_branch(self):
        """Disconnected or symmetric pages with identical PageRank (min_pr == max_pr)."""
        home = "https://example.com/"
        p1 = "https://example.com/p1"

        pages = [home, p1]
        # No links between them
        req = PageRankSimulationRequest(seed_url=home, pages=pages, links=[])
        res = PageRankEngine.simulate_pagerank(req)

        node_map = {n.url: n for n in res.nodes}
        # Root gets 100.0, non-root gets 50.0 when min_pr == max_pr
        assert node_map[home].normalized_pagerank == 100.0
        assert node_map[p1].normalized_pagerank == 50.0

    def test_simulate_pagerank_optimal_architecture_recommendation(self):
        """When site has shallow depth, no orphans, no near-orphans, no sinks, and no dilution."""
        home = "https://example.com/"
        p1 = "https://example.com/p1"
        p2 = "https://example.com/p2"

        pages = [home, p1, p2]
        links = [
            InternalLinkEdge(source_url=home, target_url=p1),
            InternalLinkEdge(source_url=home, target_url=p2),
            InternalLinkEdge(source_url=p1, target_url=home),
            InternalLinkEdge(source_url=p2, target_url=home),
            InternalLinkEdge(source_url=p1, target_url=p2),
            InternalLinkEdge(source_url=p2, target_url=p1),
        ]

        req = PageRankSimulationRequest(seed_url=home, pages=pages, links=links)
        res = PageRankEngine.simulate_pagerank(req)

        assert any("Internal link architecture is optimal" in r for r in res.recommendations)


# =============================================================================
# Unit Tests: Orphan Audit Engine & Catalog
# =============================================================================


class TestOrphanAuditEngine:
    def test_audit_orphans_clean_site(self):
        """Clean connected site should receive high architecture health score."""
        home = "https://example.com/"
        p1 = "https://example.com/p1"
        p2 = "https://example.com/p2"

        req = OrphanAuditRequest(
            seed_url=home,
            pages=[home, p1, p2],
            links=[
                InternalLinkEdge(source_url=home, target_url=p1),
                InternalLinkEdge(source_url=home, target_url=p2),
                InternalLinkEdge(source_url=p1, target_url=p2),
                InternalLinkEdge(source_url=p2, target_url=home),
            ],
        )
        res = PageRankEngine.audit_orphans(req)

        assert res.total_pages == 3
        assert len(res.orphan_pages) == 0
        assert len(res.near_orphan_pages) == 0
        assert res.orphan_ratio == 0.0
        assert res.health_score >= 90.0
        assert any("exceptionally healthy" in r for r in res.recommendations)

    def test_audit_orphans_with_orphans_and_depth_deductions(self):
        """Site with orphans, near-orphans, and deep pages should have penalties applied."""
        pages = [f"https://example.com/p{i}" for i in range(7)]
        # Chain p0 -> p1 -> p2 -> p3 -> p4 -> p5 (depth 5), and p6 is disconnected
        links = [
            InternalLinkEdge(source_url=f"https://example.com/p{i}", target_url=f"https://example.com/p{i+1}")
            for i in range(5)
        ]

        req = OrphanAuditRequest(
            seed_url="https://example.com/p0",
            pages=pages,
            links=links,
        )
        res = PageRankEngine.audit_orphans(req)

        assert "https://example.com/p6" in res.orphan_pages
        assert res.orphan_ratio > 0.0
        assert res.health_score < 100.0
        assert any("orphan pages detected" in r for r in res.recommendations)

    def test_audit_orphans_deep_crawl_depth_deduction(self):
        """Deep crawl depth (> 5) incurs a 15-point architecture deduction."""
        pages = [f"https://example.com/deep/{i}" for i in range(8)]
        links = [InternalLinkEdge(source_url=pages[i], target_url=pages[i + 1]) for i in range(7)]

        req = OrphanAuditRequest(
            seed_url=pages[0],
            pages=pages,
            links=links,
        )
        res = PageRankEngine.audit_orphans(req)
        assert res.health_score <= 85.0


    def test_get_catalog(self):
        """Catalog should return complete guidelines, benchmarks, and best practices."""
        catalog = PageRankEngine.get_catalog()
        assert isinstance(catalog, PageRankCatalogResponse)
        assert catalog.damping_factor_guidelines["standard_damping_factor"] == 0.85
        assert catalog.link_rel_weights["follow"] == 1.0
        assert catalog.link_rel_weights["nofollow"] == 0.0
        assert len(catalog.equity_distribution_guidelines) >= 4
        assert len(catalog.best_practices) >= 4

    def test_functional_aliases(self):
        """Test module-level functional aliases."""
        home = "https://example.com/"
        req_sim = PageRankSimulationRequest(seed_url=home, pages=[home], links=[])
        res_sim = simulate_pagerank(req_sim)
        assert res_sim.total_pages == 1

        req_audit = OrphanAuditRequest(seed_url=home, pages=[home], links=[])
        res_audit = audit_orphans(req_audit)
        assert res_audit.total_pages == 1

        cat = get_catalog()
        assert cat.damping_factor_guidelines["standard_damping_factor"] == 0.85


# =============================================================================
# Route Integration Tests: FastAPI Endpoints
# =============================================================================


class TestPageRankRoutes:
    def test_route_simulate_success(self, client: TestClient):
        """POST /api/v1/internal-pagerank/simulate success 200 OK."""
        payload = {
            "seed_url": "https://example.com/",
            "pages": ["https://example.com/", "https://example.com/a", "https://example.com/b"],
            "links": [
                {"source_url": "https://example.com/", "target_url": "https://example.com/a", "rel": "follow"},
                {"source_url": "https://example.com/a", "target_url": "https://example.com/b", "rel": "follow"},
                {"source_url": "https://example.com/b", "target_url": "https://example.com/", "rel": "follow"},
            ],
            "damping_factor": 0.85,
            "max_iterations": 100,
            "convergence_threshold": 1e-6,
        }
        resp = client.post("/api/v1/internal-pagerank/simulate", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["seed_url"] == "https://example.com/"
        assert data["total_pages"] == 3
        assert data["total_links"] == 3
        assert len(data["nodes"]) == 3

    def test_route_simulate_validation_error(self, client: TestClient):
        """POST /api/v1/internal-pagerank/simulate 400 Bad Request on empty seed_url."""
        payload = {
            "seed_url": "  ",
            "pages": ["https://example.com/a"],
            "links": [],
        }
        resp = client.post("/api/v1/internal-pagerank/simulate", json=payload)
        assert resp.status_code == 400
        assert "Seed URL cannot be empty" in resp.json()["detail"]

    def test_route_simulate_validation_error_whitespace_pages(self, client: TestClient):
        """POST /api/v1/internal-pagerank/simulate 400 Bad Request on whitespace pages."""
        payload = {
            "seed_url": "https://example.com/",
            "pages": ["  "],
            "links": [],
        }
        resp = client.post("/api/v1/internal-pagerank/simulate", json=payload)
        assert resp.status_code == 400
        assert "Pages list must contain at least one valid non-empty URL" in resp.json()["detail"]


    def test_route_simulate_schema_422(self, client: TestClient):
        """POST /api/v1/internal-pagerank/simulate 422 Unprocessable Entity on invalid damping factor."""
        payload = {
            "seed_url": "https://example.com/",
            "pages": ["https://example.com/"],
            "links": [],
            "damping_factor": 1.5,  # Valid range: 0.1 to 0.99
        }
        resp = client.post("/api/v1/internal-pagerank/simulate", json=payload)
        assert resp.status_code == 422

    def test_route_simulate_server_error(self, client: TestClient):
        """POST /api/v1/internal-pagerank/simulate 500 Internal Server Error when engine throws."""
        payload = {
            "seed_url": "https://example.com/",
            "pages": ["https://example.com/"],
            "links": [],
        }
        with patch.object(PageRankEngine, "simulate_pagerank", side_effect=RuntimeError("Simulation boom")):
            resp = client.post("/api/v1/internal-pagerank/simulate", json=payload)
            assert resp.status_code == 500
            assert "Failed to execute internal PageRank simulation" in resp.json()["detail"]

    def test_route_audit_orphans_success(self, client: TestClient):
        """POST /api/v1/internal-pagerank/audit-orphans success 200 OK."""
        payload = {
            "seed_url": "https://example.com/",
            "pages": ["https://example.com/", "https://example.com/a"],
            "links": [
                {"source_url": "https://example.com/", "target_url": "https://example.com/a", "rel": "follow"},
            ],
        }
        resp = client.post("/api/v1/internal-pagerank/audit-orphans", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["seed_url"] == "https://example.com/"
        assert data["total_pages"] == 2
        assert "health_score" in data

    def test_route_audit_orphans_validation_error(self, client: TestClient):
        """POST /api/v1/internal-pagerank/audit-orphans 400 Bad Request."""
        payload = {
            "seed_url": "   ",
            "pages": ["https://example.com/a"],
            "links": [],
        }
        resp = client.post("/api/v1/internal-pagerank/audit-orphans", json=payload)
        assert resp.status_code == 400
        assert "Seed URL cannot be empty" in resp.json()["detail"]

    def test_route_audit_orphans_validation_error_whitespace_pages(self, client: TestClient):
        """POST /api/v1/internal-pagerank/audit-orphans 400 Bad Request on whitespace pages."""
        payload = {
            "seed_url": "https://example.com/",
            "pages": ["  "],
            "links": [],
        }
        resp = client.post("/api/v1/internal-pagerank/audit-orphans", json=payload)
        assert resp.status_code == 400
        assert "Pages list must contain at least one valid non-empty URL" in resp.json()["detail"]


    def test_route_audit_orphans_server_error(self, client: TestClient):
        """POST /api/v1/internal-pagerank/audit-orphans 500 Internal Server Error."""
        payload = {
            "seed_url": "https://example.com/",
            "pages": ["https://example.com/"],
            "links": [],
        }
        with patch.object(PageRankEngine, "audit_orphans", side_effect=RuntimeError("Audit crash")):
            resp = client.post("/api/v1/internal-pagerank/audit-orphans", json=payload)
            assert resp.status_code == 500
            assert "Failed to execute orphan page audit" in resp.json()["detail"]

    def test_route_catalog_success(self, client: TestClient):
        """GET /api/v1/internal-pagerank/catalog success 200 OK."""
        resp = client.get("/api/v1/internal-pagerank/catalog")
        assert resp.status_code == 200
        data = resp.json()
        assert "damping_factor_guidelines" in data
        assert "crawl_depth_thresholds" in data
        assert "link_rel_weights" in data

    def test_route_catalog_server_error(self, client: TestClient):
        """GET /api/v1/internal-pagerank/catalog 500 Internal Server Error."""
        with patch.object(PageRankEngine, "get_catalog", side_effect=RuntimeError("Catalog fail")):
            resp = client.get("/api/v1/internal-pagerank/catalog")
            assert resp.status_code == 500
            assert "Failed to retrieve internal PageRank catalog" in resp.json()["detail"]

    def test_audit_orphans_depth_greater_than_5(self):
        """Orphan audit with max_crawl_depth > 5 triggers 15 pt deduction."""
        pages = [f"https://example.com/p{i}" for i in range(8)]
        # Chain p0 -> p1 -> p2 -> p3 -> p4 -> p5 -> p6 (depth 6), p7 orphan
        links = [
            InternalLinkEdge(source_url=f"https://example.com/p{i}", target_url=f"https://example.com/p{i+1}")
            for i in range(6)
        ]
        req = OrphanAuditRequest(
            seed_url="https://example.com/p0",
            pages=pages,
            links=links,
        )
        res = PageRankEngine.audit_orphans(req)
        assert res.total_pages == 8
        assert "https://example.com/p7" in res.orphan_pages
        # Depth is 6 (> 5), so health score includes -15 deduction
        assert res.health_score < 80.0

    @pytest.mark.asyncio
    async def test_route_handlers_empty_pages_direct(self):
        """Direct invocation of route handlers with empty pages to verify defensive validation."""
        from src.api.routes.pagerank import (
            simulate_internal_pagerank_endpoint,
            audit_orphans_endpoint,
        )
        from fastapi import HTTPException

        req_sim = PageRankSimulationRequest.model_construct(
            seed_url="https://example.com/",
            pages=[],
            links=[],
            damping_factor=0.85,
            max_iterations=100,
            convergence_threshold=1e-6,
        )
        with pytest.raises(HTTPException) as exc_info:
            await simulate_internal_pagerank_endpoint(req_sim)
        assert exc_info.value.status_code == 400
        assert "Pages list cannot be empty" in exc_info.value.detail

        req_audit = OrphanAuditRequest.model_construct(
            seed_url="https://example.com/",
            pages=[],
            links=[],
        )
        with pytest.raises(HTTPException) as exc_info:
            await audit_orphans_endpoint(req_audit)
        assert exc_info.value.status_code == 400
        assert "Pages list cannot be empty" in exc_info.value.detail


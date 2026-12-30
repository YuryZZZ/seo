"""Wave 4 route 500/503 error-detail sanitization tests (TASK-174).

Verifies that all 5xx error paths across:
  - src/api/routes/entity_embedding.py (4 endpoints)
  - src/api/routes/server_timing.py (4 endpoints)
  - src/api/routes/video_seo.py (4 endpoints)
  - src/api/routes/pagerank.py (3 endpoints)
  - src/api/routes/orchestration.py (503 init + 2 500 execution paths)
log unexpected internal exceptions server-side with `exc_info=True` and return
generic sanitized HTTP 500/503 details (never leaking raw exception strings,
credentials, or internal file paths), while preserving 4xx validation errors.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.api.pagerank_engine import PageRankEngine
from src.api.routes import entity_embedding as entity_embedding_routes
from src.api.routes import orchestration as orchestration_routes
from src.api.routes import server_timing as server_timing_routes
from src.api.routes import video_seo as video_seo_routes
from src.middleware_security import RateLimitingMiddleware

LEAK_SENTINEL = "sqlalchemy.OperationalError: token=sk-live-secret444 /etc/internal/prod.conf"
LEAK_FRAGMENTS = ("sk-live-secret444", "/etc/internal/prod.conf", "sqlalchemy")

REPO_ROOT = Path(__file__).resolve().parents[1]
SANITIZED_ROUTE_FILES = (
    REPO_ROOT / "src" / "api" / "routes" / "entity_embedding.py",
    REPO_ROOT / "src" / "api" / "routes" / "server_timing.py",
    REPO_ROOT / "src" / "api" / "routes" / "video_seo.py",
    REPO_ROOT / "src" / "api" / "routes" / "pagerank.py",
    REPO_ROOT / "src" / "api" / "routes" / "orchestration.py",
)


def _reset_rate_limiter(app: Any) -> None:
    cur = getattr(app, "middleware_stack", None)
    visited: set[int] = set()
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        if isinstance(cur, RateLimitingMiddleware):
            cur.clients.clear()
            return
        cur = getattr(cur, "app", None)


@pytest.fixture(autouse=True)
def _clean_rate_limit_buckets() -> Any:
    _reset_rate_limiter(api_app)
    yield
    _reset_rate_limiter(api_app)


@pytest.fixture(scope="module")
def client() -> Any:
    with TestClient(api_app) as test_client:
        yield test_client


def _assert_sanitized_5xx(response: Any, expected_status: int, expected_detail: str, caplog: Any) -> None:
    assert response.status_code == expected_status, response.text
    assert response.json()["detail"] == expected_detail
    for frag in LEAK_FRAGMENTS:
        assert frag not in response.text
    matching_records = [
        rec
        for rec in caplog.records
        if rec.levelno >= logging.ERROR and LEAK_SENTINEL in rec.getMessage()
    ]
    assert matching_records, f"Expected ERROR log containing sentinel; got {caplog.records!r}"
    assert any(rec.exc_info is not None for rec in matching_records)


class TestEntityEmbeddingRoutesSanitization:
    def test_extract_and_disambiguate_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            entity_embedding_routes.engine,
            "audit_document_entities",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            resp = client.post(
                "/api/v1/entity-embedding/extract-and-disambiguate",
                json={"text": "Google Knowledge Graph entity optimization."},
            )
        _assert_sanitized_5xx(resp, 500, "Failed to execute entity audit.", caplog)

        bad = client.post("/api/v1/entity-embedding/extract-and-disambiguate", json={"text": "   "})
        assert bad.status_code == 400
        assert "empty" in bad.json()["detail"].lower()

    def test_cross_lingual_parity_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            entity_embedding_routes.engine,
            "audit_cross_lingual_parity",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            resp = client.post(
                "/api/v1/entity-embedding/cross-lingual-parity",
                json={
                    "source_text": "Cloud architecture guide",
                    "target_text": "Guide architecture cloud",
                    "source_lang": "en",
                    "target_lang": "fr",
                },
            )
        _assert_sanitized_5xx(resp, 500, "Failed to execute cross-lingual parity audit.", caplog)

        bad = client.post(
            "/api/v1/entity-embedding/cross-lingual-parity",
            json={
                "source_text": "   ",
                "target_text": "Valid",
                "source_lang": "en",
                "target_lang": "fr",
            },
        )
        assert bad.status_code == 400

    def test_similarity_and_catalog_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            entity_embedding_routes.engine,
            "analyze_semantic_similarity",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            resp = client.post(
                "/api/v1/entity-embedding/similarity",
                json={"text_a": "Semantic search", "text_b": "Vector embeddings"},
            )
        _assert_sanitized_5xx(resp, 500, "Failed to compute semantic similarity.", caplog)

        bad = client.post("/api/v1/entity-embedding/similarity", json={"text_a": "   ", "text_b": "Vector"})
        assert bad.status_code == 400

        caplog.clear()
        with patch.object(
            entity_embedding_routes.engine,
            "get_catalog",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            cat_resp = client.get("/api/v1/entity-embedding/catalog")
        _assert_sanitized_5xx(cat_resp, 500, "Failed to retrieve catalog.", caplog)


class TestServerTimingRoutesSanitization:
    def test_all_four_server_timing_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            server_timing_routes.engine,
            "audit_server_timing",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r1 = client.post(
                "/api/v1/server-timing/audit-timing",
                json={"server_timing_header": "db;dur=42"},
            )
        _assert_sanitized_5xx(r1, 500, "Internal error processing Server-Timing audit.", caplog)
        assert client.post("/api/v1/server-timing/audit-timing", json={"server_timing_header": "  "}).status_code == 400

        caplog.clear()
        with patch.object(
            server_timing_routes.engine,
            "audit_resource_hints",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r2 = client.post(
                "/api/v1/server-timing/audit-hints",
                json={"html_content": "<link rel='preload' href='/a.css' as='style'>"},
            )
        _assert_sanitized_5xx(r2, 500, "Internal error processing resource hints audit.", caplog)
        assert client.post("/api/v1/server-timing/audit-hints", json={}).status_code == 400

        caplog.clear()
        with patch.object(
            server_timing_routes.engine,
            "generate_early_hints",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r3 = client.post(
                "/api/v1/server-timing/generate-early-hints",
                json={"preload_styles": ["/main.css"]},
            )
        _assert_sanitized_5xx(r3, 500, "Internal error generating Early Hints.", caplog)
        assert client.post("/api/v1/server-timing/generate-early-hints", json={}).status_code == 400

        caplog.clear()
        with patch.object(
            server_timing_routes.engine,
            "get_standards",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r4 = client.get("/api/v1/server-timing/catalog")
        _assert_sanitized_5xx(r4, 500, "Failed to retrieve standards catalog.", caplog)


class TestVideoSeoRoutesSanitization:
    def test_all_four_video_seo_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            video_seo_routes.engine,
            "audit_video",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r1 = client.post(
                "/api/v1/video-seo/audit",
                json={"page_url": "https://acme.example/video", "video_title": "Demo"},
            )
        _assert_sanitized_5xx(r1, 500, "Video SEO audit failed.", caplog)
        assert (
            client.post("/api/v1/video-seo/audit", json={"page_url": "   ", "video_title": "Demo"}).status_code
            == 400
        )

        caplog.clear()
        with patch.object(
            video_seo_routes.engine,
            "generate_schema",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r2 = client.post(
                "/api/v1/video-seo/generate-schema",
                json={
                    "name": "Demo Video",
                    "description": "Walkthrough video",
                    "thumbnail_url": "https://acme.example/thumb.jpg",
                    "upload_date": "2026-12-01",
                },
            )
        _assert_sanitized_5xx(r2, 500, "VideoObject schema generation failed.", caplog)
        assert (
            client.post(
                "/api/v1/video-seo/generate-schema",
                json={
                    "name": "   ",
                    "description": "Walkthrough",
                    "thumbnail_url": "https://acme.example/thumb.jpg",
                    "upload_date": "2026-12-01",
                },
            ).status_code
            == 400
        )

        caplog.clear()
        with patch.object(
            video_seo_routes.engine,
            "parse_duration_request",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r3 = client.post("/api/v1/video-seo/parse-duration", json={"input_duration": "05:30"})
        _assert_sanitized_5xx(r3, 500, "Duration parsing failed.", caplog)
        assert client.post("/api/v1/video-seo/parse-duration", json={"input_duration": "   "}).status_code == 400

        caplog.clear()
        with patch.object(
            video_seo_routes.engine,
            "get_standards",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r4 = client.get("/api/v1/video-seo/standards")
        _assert_sanitized_5xx(r4, 500, "Failed to retrieve video SEO standards.", caplog)


class TestPageRankRoutesSanitization:
    def test_all_three_pagerank_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        valid_payload = {
            "seed_url": "https://acme.example/",
            "pages": ["https://acme.example/"],
            "links": [],
        }
        with patch.object(PageRankEngine, "simulate_pagerank", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/internal-pagerank/simulate", json=valid_payload)
        _assert_sanitized_5xx(r1, 500, "Failed to execute internal PageRank simulation.", caplog)
        assert (
            client.post(
                "/api/v1/internal-pagerank/simulate",
                json={"seed_url": "   ", "pages": ["https://acme.example/"], "links": []},
            ).status_code
            == 400
        )

        caplog.clear()
        with patch.object(PageRankEngine, "audit_orphans", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post("/api/v1/internal-pagerank/audit-orphans", json=valid_payload)
        _assert_sanitized_5xx(r2, 500, "Failed to execute orphan page audit.", caplog)
        assert (
            client.post(
                "/api/v1/internal-pagerank/audit-orphans",
                json={"seed_url": "   ", "pages": ["https://acme.example/"], "links": []},
            ).status_code
            == 400
        )

        caplog.clear()
        with patch.object(PageRankEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/internal-pagerank/catalog")
        _assert_sanitized_5xx(r3, 500, "Failed to retrieve internal PageRank catalog.", caplog)


class TestOrchestrationRoutesSanitization:
    def test_orchestration_503_and_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(orchestration_routes, "_orchestrator", None), patch(
            "src.orchestrator.SEOGEOOrchestrator", side_effect=RuntimeError(LEAK_SENTINEL)
        ):
            r503 = client.get("/api/v1/orchestration/phases")
        _assert_sanitized_5xx(r503, 503, "Orchestrator unavailable.", caplog)

        mock_orch = MagicMock()
        mock_orch.execute_phase = AsyncMock(side_effect=RuntimeError(LEAK_SENTINEL))
        mock_orch.execute_full_pipeline = AsyncMock(side_effect=RuntimeError(LEAK_SENTINEL))

        caplog.clear()
        with patch.object(orchestration_routes, "_get_orchestrator", return_value=mock_orch):
            r_phase = client.post("/api/v1/orchestration/phase/0", json={"task_data": {}})
        _assert_sanitized_5xx(r_phase, 500, "Phase 0 execution failed.", caplog)
        assert client.post("/api/v1/orchestration/phase/99", json={"task_data": {}}).status_code == 400

        caplog.clear()
        with patch.object(orchestration_routes, "_get_orchestrator", return_value=mock_orch):
            r_pipe = client.post(
                "/api/v1/orchestration/pipeline",
                json={"target_url": "https://acme.example/", "focus_keyword": "seo"},
            )
        _assert_sanitized_5xx(r_pipe, 500, "Full pipeline execution failed.", caplog)
        assert (
            client.post("/api/v1/orchestration/pipeline", json={"phases": [99]}).status_code == 400
        )


@pytest.mark.parametrize("route_path", SANITIZED_ROUTE_FILES, ids=lambda p: p.name)
def test_no_raw_exception_interpolation_in_5xx_http_exceptions(route_path: Path) -> None:
    src_text = route_path.read_text(encoding="utf-8")
    # Ensure no HTTPException(status_code=500/503/HTTP_500...) interpolates {str(e)}, {str(exc)}, or {e}
    leak_re = re.compile(
        r"HTTPException\([^)]*(?:500|503|HTTP_500|HTTP_503)[^)]*(?:\{str\((?:e|exc|err)\)\}|\{(?:e|exc|err)\})",
        re.DOTALL,
    )
    assert leak_re.search(src_text) is None, f"Found raw 5xx exception leak in {route_path.name}"

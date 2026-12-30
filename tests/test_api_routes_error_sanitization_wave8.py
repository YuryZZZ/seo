"""Wave 8 (final sweep) route 500 error-detail sanitization tests (TASK-194).

Verifies that all remaining unsanitized 5xx route modules in ``src/api/routes/``:
  - src/api/routes/competitors.py (POST /api/v1/competitors/diff)
  - src/api/routes/internal_links.py (POST /api/v1/links/recommendations)
  - src/api/routes/news_seo.py (GET /api/v1/news/standards)
  - src/api/routes/podcast_seo.py (GET /api/v1/podcast/standards)
  - src/api/routes/visual_search.py (GET /api/v1/visual-search/standards)
log unexpected internal exceptions server-side with ``exc_info=True`` and return
generic sanitized HTTP 500 details (never leaking raw exception strings,
credentials, or internal file paths), while preserving 4xx HTTPException
pass-through and validation behavior.

Also includes a full-directory AST + regex invariant verifying 0 remaining raw
exception leaks in 5xx ``HTTPException`` calls across all of ``src/api/routes/``.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
import logging
import re
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.competitor_diff_engine import CompetitorDiffEngine
from src.api.internal_link_engine import InternalLinkEngine
from src.api.main import app as api_app
from src.middleware_security import RateLimitingMiddleware
from src.news_seo import EnterpriseNewsSEOEngine
from src.podcast_seo import EnterprisePodcastAudioSEOEngine
from src.visual_search import EnterpriseVisualSearchEngine

LEAK_SENTINEL = "sqlalchemy.OperationalError: token=sk-live-secret888 /var/secrets/db.key"
LEAK_FRAGMENTS = ("sk-live-secret888", "/var/secrets/db.key", "sqlalchemy.OperationalError")

REPO_ROOT = Path(__file__).resolve().parents[1]
ROUTES_DIR = REPO_ROOT / "src" / "api" / "routes"
SANITIZED_ROUTE_FILES = (
    ROUTES_DIR / "competitors.py",
    ROUTES_DIR / "internal_links.py",
    ROUTES_DIR / "news_seo.py",
    ROUTES_DIR / "podcast_seo.py",
    ROUTES_DIR / "visual_search.py",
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


def _assert_sanitized_500(response: Any, expected_detail: str, caplog: Any) -> None:
    assert response.status_code == 500, response.text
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


class TestCompetitorsRouteSanitization:
    _VALID_PAYLOAD = {
        "target": {
            "title": "How to Automate Technical SEO Audits",
            "focus_keyword": "technical seo audits",
            "word_count": 1800,
            "headings": ["What is a Technical SEO Audit?", "Crawl Budget Optimization"],
            "schema_types": ["TechArticle"],
            "has_faq": True,
            "has_bluf": True,
            "has_tables": True,
        },
        "competitors": [
            {
                "url": "https://competitor.example/technical-audit",
                "title": "Complete Technical SEO Audit Guide",
                "rank_position": 1,
                "word_count": 2200,
                "headings": ["What is a Technical SEO Audit?", "Crawl Budget & Server Logs"],
                "schema_types": ["TechArticle", "FAQPage"],
                "has_faq": True,
                "has_bluf": True,
                "has_tables": True,
            }
        ],
    }

    def test_diff_500_sanitized_and_4xx_preserved(self, client: TestClient, caplog: Any) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            CompetitorDiffEngine, "diff_competitors", side_effect=RuntimeError(LEAK_SENTINEL)
        ):
            resp = client.post("/api/v1/competitors/diff", json=self._VALID_PAYLOAD)
        _assert_sanitized_500(resp, "Failed to execute competitor diff analysis.", caplog)

        with patch.object(
            CompetitorDiffEngine,
            "diff_competitors",
            side_effect=HTTPException(status_code=400, detail="Bad competitor snapshot"),
        ):
            resp_400 = client.post("/api/v1/competitors/diff", json=self._VALID_PAYLOAD)
        assert resp_400.status_code == 400
        assert resp_400.json()["detail"] == "Bad competitor snapshot"


class TestInternalLinksRouteSanitization:
    _VALID_PAYLOAD = {
        "target_page": {
            "id": "pg-101",
            "url": "https://example.com/blog/core-web-vitals",
            "title": "Optimizing Core Web Vitals for Modern Websites",
            "focus_keyword": "core web vitals",
            "headings": ["LCP Optimization", "INP Latency"],
            "secondary_keywords": ["page speed"],
        },
        "corpus": [
            {
                "id": "pg-102",
                "url": "https://example.com/blog/page-speed",
                "title": "Top 10 Page Speed Optimization Strategies",
                "focus_keyword": "page speed",
                "headings": ["Image Compression"],
            }
        ],
        "target_content": "Enhancing page speed directly stabilizes core web vitals.",
        "target_word_count": 1600,
        "max_outgoing": 5,
        "max_incoming": 5,
    }

    def test_recommendations_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            InternalLinkEngine, "recommend_links", side_effect=RuntimeError(LEAK_SENTINEL)
        ):
            resp = client.post("/api/v1/links/recommendations", json=self._VALID_PAYLOAD)
        _assert_sanitized_500(resp, "Internal link analysis failed.", caplog)

        with patch.object(
            InternalLinkEngine,
            "recommend_links",
            side_effect=HTTPException(status_code=400, detail="Invalid link corpus"),
        ):
            resp_400 = client.post("/api/v1/links/recommendations", json=self._VALID_PAYLOAD)
        assert resp_400.status_code == 400
        assert resp_400.json()["detail"] == "Invalid link corpus"


class TestStandardsRoutesSanitization:
    def test_news_standards_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            EnterpriseNewsSEOEngine,
            "get_standards_catalog",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            resp = client.get("/api/v1/news/standards")
        _assert_sanitized_500(resp, "Failed to retrieve news SEO standards.", caplog)

        with patch.object(
            EnterpriseNewsSEOEngine,
            "get_standards_catalog",
            side_effect=HTTPException(status_code=404, detail="Standards profile not found"),
        ):
            resp_404 = client.get("/api/v1/news/standards")
        assert resp_404.status_code == 404
        assert resp_404.json()["detail"] == "Standards profile not found"

    def test_podcast_standards_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            EnterprisePodcastAudioSEOEngine,
            "get_standards",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            resp = client.get("/api/v1/podcast/standards")
        _assert_sanitized_500(resp, "Failed to retrieve podcast SEO standards.", caplog)

        with patch.object(
            EnterprisePodcastAudioSEOEngine,
            "get_standards",
            side_effect=HTTPException(status_code=404, detail="Podcast standards missing"),
        ):
            resp_404 = client.get("/api/v1/podcast/standards")
        assert resp_404.status_code == 404
        assert resp_404.json()["detail"] == "Podcast standards missing"

    def test_visual_search_standards_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            EnterpriseVisualSearchEngine,
            "get_standards_catalog",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            resp = client.get("/api/v1/visual-search/standards")
        _assert_sanitized_500(resp, "Failed to retrieve visual search standards.", caplog)

        with patch.object(
            EnterpriseVisualSearchEngine,
            "get_standards_catalog",
            side_effect=HTTPException(status_code=404, detail="Visual standards missing"),
        ):
            resp_404 = client.get("/api/v1/visual-search/standards")
        assert resp_404.status_code == 404
        assert resp_404.json()["detail"] == "Visual standards missing"


class TestAllRoutesZero5xxExceptionLeakStaticGuard:
    _RAW_EXC_DETAIL_PAT = re.compile(
        r"\{(?:str\()?(?:e|exc|err|ve)\)?\}|detail\s*=\s*(?:str\()?(?:e|exc|err|ve)\b"
    )

    def test_wave8_route_files_contain_no_raw_5xx_exception_details(self) -> None:
        for path in SANITIZED_ROUTE_FILES:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                fname = (
                    fn.id
                    if isinstance(fn, ast.Name)
                    else (fn.attr if isinstance(fn, ast.Attribute) else "")
                )
                if fname != "HTTPException":
                    continue
                segment = ast.get_source_segment(source, node) or ""
                if any(tok in segment for tok in ("500", "501", "502", "503", "504", "HTTP_5")):
                    assert not self._RAW_EXC_DETAIL_PAT.search(segment), (
                        f"Raw exception detail found in 5xx HTTPException in {path.name}:{node.lineno}: {segment}"
                    )

    def test_entire_routes_directory_has_zero_raw_5xx_exception_leaks(self) -> None:
        leaks: list[str] = []
        for path in sorted(ROUTES_DIR.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                fname = (
                    fn.id
                    if isinstance(fn, ast.Name)
                    else (fn.attr if isinstance(fn, ast.Attribute) else "")
                )
                if fname != "HTTPException":
                    continue
                segment = ast.get_source_segment(source, node) or ""
                if any(tok in segment for tok in ("500", "501", "502", "503", "504", "HTTP_5")):
                    if self._RAW_EXC_DETAIL_PAT.search(segment):
                        leaks.append(f"{path.name}:{node.lineno}: {segment.strip()}")
        assert not leaks, f"Found unsanitized 5xx HTTPException leaks: {leaks}"

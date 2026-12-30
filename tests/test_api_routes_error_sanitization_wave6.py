"""Wave 6 route 500 error-detail sanitization tests (TASK-184).

Verifies that all 18 endpoints across:
  - src/api/routes/crawler_logs.py (3 endpoints)
  - src/api/routes/canonical.py (3 endpoints)
  - src/api/routes/eeat.py (3 endpoints)
  - src/api/routes/hreflang.py (3 endpoints)
  - src/api/routes/indexnow.py (3 endpoints)
  - src/api/routes/cannibalization.py (3 endpoints)
log unexpected internal exceptions server-side with `exc_info=True` and return
generic sanitized HTTP 500 details (never leaking raw exception strings,
credentials, or internal file paths), while preserving 4xx validation errors.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.api.cannibalization_engine import KeywordCannibalizationEngine
from src.api.canonical_engine import CanonicalEngine
from src.api.crawler_log_engine import CrawlerLogEngine
from src.api.eeat_engine import EEATEngine
from src.api.hreflang_engine import HreflangEngine
from src.api.indexnow_engine import IndexNowEngine
from src.api.main import app as api_app
from src.middleware_security import RateLimitingMiddleware

LEAK_SENTINEL = "sqlite3.OperationalError: token=sk-live-secret666 /srv/internal/creds.json"
LEAK_FRAGMENTS = ("sk-live-secret666", "/srv/internal/creds.json", "sqlite3")

REPO_ROOT = Path(__file__).resolve().parents[1]
SANITIZED_ROUTE_FILES = (
    REPO_ROOT / "src" / "api" / "routes" / "crawler_logs.py",
    REPO_ROOT / "src" / "api" / "routes" / "canonical.py",
    REPO_ROOT / "src" / "api" / "routes" / "eeat.py",
    REPO_ROOT / "src" / "api" / "routes" / "hreflang.py",
    REPO_ROOT / "src" / "api" / "routes" / "indexnow.py",
    REPO_ROOT / "src" / "api" / "routes" / "cannibalization.py",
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


class TestCrawlerLogsRoutesSanitization:
    def test_all_three_crawler_logs_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        log_payload = {"raw_logs": ['66.249.66.1 - - [01/Dec/2026:12:00:00 +0000] "GET / HTTP/1.1" 200 1234 "-" "Googlebot/2.1"']}
        with patch.object(CrawlerLogEngine, "analyze_logs", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/crawler-logs/analyze", json=log_payload)
        _assert_sanitized_500(r1, "Failed to analyze crawler logs.", caplog)
        assert client.post("/api/v1/crawler-logs/analyze", json={}).status_code == 400

        caplog.clear()
        with patch.object(CrawlerLogEngine, "verify_bot_authenticity", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post(
                "/api/v1/crawler-logs/verify-ip",
                json={"ip": "66.249.66.1", "user_agent": "Googlebot/2.1"},
            )
        _assert_sanitized_500(r2, "Failed to verify bot IP.", caplog)
        assert client.post("/api/v1/crawler-logs/verify-ip", json={"ip": "  ", "user_agent": "Googlebot"}).status_code == 400

        caplog.clear()
        with patch.object(CrawlerLogEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/crawler-logs/bots")
        _assert_sanitized_500(r3, "Failed to fetch crawler catalog.", caplog)


class TestCanonicalRoutesSanitization:
    def test_all_three_canonical_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(CanonicalEngine, "canonicalize_url", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/canonical/canonicalize", json={"url": "https://acme.example/items?utm_source=x"})
        _assert_sanitized_500(r1, "Failed to canonicalize URL.", caplog)
        with patch.object(CanonicalEngine, "canonicalize_url", side_effect=ValueError("bad url")):
            assert client.post("/api/v1/canonical/canonicalize", json={"url": "https://acme.example/"}).status_code == 400

        caplog.clear()
        cluster_body = {"urls": ["https://acme.example/a?color=red", "https://acme.example/a?color=blue"]}
        with patch.object(CanonicalEngine, "audit_faceted_cluster", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post("/api/v1/canonical/audit-cluster", json=cluster_body)
        _assert_sanitized_500(r2, "Failed to audit cluster.", caplog)
        with patch.object(CanonicalEngine, "audit_faceted_cluster", side_effect=ValueError("bad cluster")):
            assert client.post("/api/v1/canonical/audit-cluster", json=cluster_body).status_code == 400

        caplog.clear()
        with patch.object(CanonicalEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/canonical/policies")
        _assert_sanitized_500(r3, "Failed to retrieve parameter policies.", caplog)


class TestEeatRoutesSanitization:
    def test_all_three_eeat_endpoints_500_sanitized(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(EEATEngine, "evaluate_content", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/eeat/evaluate",
                json={"content_text": "Comprehensive verified guide for technical SEO audits and architecture."},
            )
        _assert_sanitized_500(r1, "Failed to evaluate E-E-A-T content.", caplog)

        caplog.clear()
        with patch.object(EEATEngine, "audit_author", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post("/api/v1/eeat/author-audit", json={"author_name": "Dr. Jane Doe"})
        _assert_sanitized_500(r2, "Failed to audit author entity.", caplog)

        caplog.clear()
        with patch.object(EEATEngine, "get_benchmarks", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/eeat/benchmarks")
        _assert_sanitized_500(r3, "Failed to retrieve E-E-A-T benchmarks.", caplog)


class TestHreflangRoutesSanitization:
    def test_all_three_hreflang_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        cluster_body = {
            "cluster": [
                {
                    "url": "https://acme.example/en-us",
                    "tags": [{"lang_code": "en-US", "url": "https://acme.example/en-us"}],
                }
            ]
        }
        with patch.object(HreflangEngine, "audit_cluster", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/hreflang/audit", json=cluster_body)
        _assert_sanitized_500(r1, "Failed to audit hreflang cluster.", caplog)
        with patch.object(HreflangEngine, "audit_cluster", side_effect=ValueError("invalid cluster")):
            assert client.post("/api/v1/hreflang/audit", json=cluster_body).status_code == 400

        caplog.clear()
        gen_body = {"url_map": {"en": "https://acme.example/"}}
        with patch.object(HreflangEngine, "generate_tags", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post("/api/v1/hreflang/generate", json=gen_body)
        _assert_sanitized_500(r2, "Failed to generate hreflang tags.", caplog)
        with patch.object(HreflangEngine, "generate_tags", side_effect=ValueError("invalid map")):
            assert client.post("/api/v1/hreflang/generate", json=gen_body).status_code == 400

        caplog.clear()
        with patch.object(HreflangEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/hreflang/catalog")
        _assert_sanitized_500(r3, "Failed to retrieve hreflang catalog.", caplog)


class TestIndexNowRoutesSanitization:
    def test_all_three_indexnow_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        submit_body = {
            "host": "acme.example",
            "key": "a1b2c3d4e5f6a7b8",
            "url_list": ["https://acme.example/page"],
        }
        with patch.object(IndexNowEngine, "submit", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/indexnow/submit", json=submit_body)
        _assert_sanitized_500(r1, "Failed to submit to IndexNow.", caplog)
        with patch.object(IndexNowEngine, "submit", side_effect=ValueError("mismatched host")):
            assert client.post("/api/v1/indexnow/submit", json=submit_body).status_code == 400

        caplog.clear()
        key_body = {"host": "acme.example"}
        with patch.object(IndexNowEngine, "generate_verification_artifacts", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post("/api/v1/indexnow/generate-key", json=key_body)
        _assert_sanitized_500(r2, "Failed to generate IndexNow key.", caplog)
        with patch.object(IndexNowEngine, "generate_verification_artifacts", side_effect=ValueError("bad host")):
            assert client.post("/api/v1/indexnow/generate-key", json=key_body).status_code == 400

        caplog.clear()
        with patch.object(IndexNowEngine, "get_specifications", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/indexnow/endpoints")
        _assert_sanitized_500(r3, "Failed to retrieve IndexNow specifications.", caplog)


class TestCannibalizationRoutesSanitization:
    def test_all_three_cannibalization_endpoints_500_sanitized(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        page_item = {
            "id": "p-1",
            "title": "Enterprise SEO Strategy Guide",
            "focus_keyword": "enterprise seo strategy",
            "headings": ["Technical Foundations", "Content Architecture"],
        }
        with patch.object(KeywordCannibalizationEngine, "check_candidate", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/cannibalization/check",
                json={"candidate": page_item, "existing_corpus": [page_item]},
            )
        _assert_sanitized_500(r1, "Failed to check keyword cannibalization.", caplog)

        caplog.clear()
        with patch.object(KeywordCannibalizationEngine, "audit_corpus", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post("/api/v1/cannibalization/audit-corpus", json={"pages": [page_item]})
        _assert_sanitized_500(r2, "Failed to audit corpus for cannibalization.", caplog)

        caplog.clear()
        with patch.object(
            KeywordCannibalizationEngine, "classify_search_intent", side_effect=RuntimeError(LEAK_SENTINEL)
        ):
            r3 = client.post("/api/v1/cannibalization/classify-intent", json={"query": "best seo tools"})
        _assert_sanitized_500(r3, "Failed to classify search intent.", caplog)


@pytest.mark.parametrize("route_path", SANITIZED_ROUTE_FILES, ids=lambda p: p.name)
def test_no_raw_exception_interpolation_in_5xx_http_exceptions(route_path: Path) -> None:
    src_text = route_path.read_text(encoding="utf-8")
    leak_re = re.compile(
        r"HTTPException\([^)]*(?:500|503|HTTP_500|HTTP_503)[^)]*(?:\{str\((?:e|exc|err|ve)\)\}|\{(?:e|exc|err|ve)\})",
        re.DOTALL,
    )
    assert leak_re.search(src_text) is None, f"Found raw 5xx exception leak in {route_path.name}"

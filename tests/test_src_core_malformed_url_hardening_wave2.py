"""Offline malformed-URL hardening tests for 6 remaining non-API src/ modules — Wave 2 (TASK-219).

Covers:
  1. src/apis/google_analytics.py (_validate_https_url)
  2. src/backlinks/analyzer.py (BacklinkAnalyzer.get_linking_domains)
  3. src/competitor_analyzer.py (CompetitorAnalyzer.analyze_competitor)
  4. src/log_analyzer.py (LogAnalyzer.detect_crawl_traps)
  5. src/orchestrator.py (SEOOrchestrator._phase_7_backlink_analysis)
  6. src/research_service.py (ResearchService._safe_domain / SERP fetchers)

Verifies resilience against malformed IPv6 URLs (`http://[::1`), out-of-range
and non-numeric ports (`https://example.com:99999`, `https://example.com:abc`),
control chars / null bytes, empty strings, and non-string inputs — plus an AST
guard proving 0 unguarded `urlparse()`/`urlsplit()` calls remain in all 6 files.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.apis.google_analytics import GoogleAnalyticsValidationError, _validate_https_url
from src.backlinks.analyzer import Backlink, BacklinkAnalyzer
from src.competitor_analyzer import CompetitorAnalyzer
from src.log_analyzer import LogAnalyzer
from src.orchestrator import SEOGEOOrchestrator
from src.research_service import ResearchService

REPO_ROOT = Path(__file__).resolve().parents[1]
HARDENED_WAVE2_MODULES = (
    REPO_ROOT / "src" / "apis" / "google_analytics.py",
    REPO_ROOT / "src" / "backlinks" / "analyzer.py",
    REPO_ROOT / "src" / "competitor_analyzer.py",
    REPO_ROOT / "src" / "log_analyzer.py",
    REPO_ROOT / "src" / "orchestrator.py",
    REPO_ROOT / "src" / "research_service.py",
)

MALFORMED_URLS: tuple[Any, ...] = (
    "http://[::1",
    "https://[::1",
    "https://[::1:99999/path",
    "https://example.com:99999/api",
    "https://example.com:abc/api",
    "https://example.com/\x00evil",
    "https://example.com/\r\nheader",
    "https://example.com/\x7fdel",
    "",
    "   ",
    None,
    12345,
    ["https://example.com"],
)


class TestGoogleAnalyticsValidateHttpsUrl:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_malformed_urls_raise_validation_error(self, bad_url: Any) -> None:
        with pytest.raises(GoogleAnalyticsValidationError):
            _validate_https_url(bad_url, "base_url")

    def test_valid_https_url_accepted_and_http_rejected(self) -> None:
        assert (
            _validate_https_url("https://analyticsdata.googleapis.com/", "base_url")
            == "https://analyticsdata.googleapis.com"
        )
        with pytest.raises(GoogleAnalyticsValidationError):
            _validate_https_url("http://analyticsdata.googleapis.com", "base_url")


class TestBacklinkAnalyzerMalformedUrls:
    def test_get_linking_domains_ignores_malformed_source_urls(self) -> None:
        analyzer = BacklinkAnalyzer()
        for idx, bad in enumerate(MALFORMED_URLS):
            analyzer.add_backlink(
                Backlink(source_url=bad, target_url="https://target.example", anchor_text=f"a-{idx}")
            )
        analyzer.add_backlink(
            Backlink(source_url="https://good.example/p1", target_url="https://target.example", anchor_text="ok1")
        )
        analyzer.add_backlink(
            Backlink(source_url="https://good.example/p2", target_url="https://target.example", anchor_text="ok2")
        )

        counts = analyzer.get_linking_domains()
        assert counts == {"good.example": 2}


class TestCompetitorAnalyzerMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_analyze_competitor_handles_malformed_url_offline(self, bad_url: Any) -> None:
        analyzer = CompetitorAnalyzer()
        sample_html = (
            "<html><head><title>Sample</title></head><body>"
            "<h1>Heading</h1>"
            '<a href="/internal-guide">Internal</a>'
            '<a href="https://external.example/ref">External</a>'
            "</body></html>"
        )
        with patch.object(analyzer, "_fetch_html", return_value=sample_html):
            res = analyzer.analyze_competitor(bad_url)

        assert res["title"] == "Sample"
        assert res["internal_links_count"] == 1
        assert res["external_links_count"] == 1


class TestLogAnalyzerMalformedUrls:
    def test_detect_crawl_traps_skips_malformed_urls_and_detects_valid_traps(self) -> None:
        analyzer = LogAnalyzer()
        analyzer.googlebot_hits = [
            {"url": bad, "status": "200"} for bad in MALFORMED_URLS
        ] + [
            {"url": "/shop?a=1&b=2&c=3", "status": "200"},
            {"url": "/a/b/c/d/e/deep-page", "status": "200"},
        ]
        traps = analyzer.detect_crawl_traps()
        assert traps["excessive_params"] == ["/shop?a=1&b=2&c=3"]
        assert traps["deep_paths"] == ["/a/b/c/d/e/deep-page"]


class TestOrchestratorPhase7MalformedTargetUrl:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_phase_7_falls_back_to_default_domain_on_malformed_target_url(
        self, bad_url: Any
    ) -> None:
        orch = SEOGEOOrchestrator.__new__(SEOGEOOrchestrator)
        captured_domains: list[str] = []

        class _FakeBacklinkAgent:
            def analyze_domain(self, domain: str) -> dict[str, Any]:
                captured_domains.append(domain)
                return {"metrics": {"referring_domains": 1}, "recommendations": []}

        orch.agents = {"backlink_analyzer": _FakeBacklinkAgent()}
        result = asyncio.run(orch._phase_7_backlink_analysis({"target_url": bad_url}))
        assert result["status"] == "completed"
        assert captured_domains == ["red.builders"]

    def test_phase_7_extracts_valid_domain(self) -> None:
        orch = SEOGEOOrchestrator.__new__(SEOGEOOrchestrator)
        captured_domains: list[str] = []

        class _FakeBacklinkAgent:
            def analyze_domain(self, domain: str) -> dict[str, Any]:
                captured_domains.append(domain)
                return {"metrics": {"referring_domains": 5}, "recommendations": []}

        orch.agents = {"backlink_analyzer": _FakeBacklinkAgent()}
        result = asyncio.run(orch._phase_7_backlink_analysis({"target_url": "https://acme.example/page"}))
        assert result["status"] == "completed"
        assert captured_domains == ["acme.example"]


class TestResearchServiceMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_safe_domain_returns_empty_for_malformed_urls(self, bad_url: Any) -> None:
        assert ResearchService._safe_domain(bad_url) == ""

    def test_fetchers_handle_malformed_serp_urls_offline(self) -> None:
        svc = ResearchService.__new__(ResearchService)
        svc.google_api_key = "test"
        svc.google_cx = "cx"
        svc.brave_api_key = "test"
        svc._session = MagicMock()

        # Google Custom Search mocked response with malformed & valid URLs
        google_resp = MagicMock()
        google_resp.json.return_value = {
            "items": [
                {"link": "http://[::1", "title": "Bad IPv6", "snippet": "s1"},
                {"link": "https://good.example/post", "title": "Good", "snippet": "s2"},
            ]
        }
        svc.session.get.return_value = google_resp
        g_results = svc._fetch_google_custom_search("seo", 5)
        assert [r.domain for r in g_results] == ["", "good.example"]

        # Brave Search mocked response with malformed & valid URLs
        brave_resp = MagicMock()
        brave_resp.json.return_value = {
            "web": {
                "results": [
                    {"url": "https://example.com:99999/x", "title": "Bad Port", "description": "d1"},
                    {"url": "https://brave.example/doc", "title": "Valid", "description": "d2"},
                ]
            }
        }
        svc.session.get.return_value = brave_resp
        b_results = svc._fetch_brave_search("seo", 5, "US")
        assert [r.domain for r in b_results] == ["", "brave.example"]

        # Scrape fallback mocked HTML with malformed & valid URLs
        scrape_resp = MagicMock()
        scrape_resp.text = (
            '<h3>Bad</h3><a href="/url?q=http://[::1">x</a>'
            '<h3>Good</h3><a href="/url?q=https://scraped.example/p">y</a>'
        )
        svc.session.get.return_value = scrape_resp
        s_results = svc._scrape_serp("seo", 5)
        assert [r.domain for r in s_results] == ["", "scraped.example"]


class TestWave2ModulesAstGuard:
    def test_zero_unguarded_urlparse_or_urlsplit_in_all_six_wave2_modules(self) -> None:
        def _find_unguarded(node: ast.AST, in_try: bool = False) -> list[int]:
            found: list[int] = []
            if isinstance(node, ast.Try):
                catches_val = any(
                    h.type is None
                    or (isinstance(h.type, ast.Name) and h.type.id in ("ValueError", "Exception"))
                    or (
                        isinstance(h.type, ast.Tuple)
                        and any(
                            isinstance(elt, ast.Name) and elt.id in ("ValueError", "Exception")
                            for elt in h.type.elts
                        )
                    )
                    for h in node.handlers
                )
                for child in node.body:
                    found.extend(_find_unguarded(child, in_try or catches_val))
                for handler in node.handlers:
                    for child in handler.body:
                        found.extend(_find_unguarded(child, in_try))
                for child in node.orelse + node.finalbody:
                    found.extend(_find_unguarded(child, in_try))
                return found

            if isinstance(node, ast.Call):
                fn = node.func
                fname = (
                    fn.id
                    if isinstance(fn, ast.Name)
                    else (fn.attr if isinstance(fn, ast.Attribute) else "")
                )
                if fname in ("urlparse", "urlsplit") and not in_try:
                    found.append(node.lineno)

            for child in ast.iter_child_nodes(node):
                found.extend(_find_unguarded(child, in_try))
            return found

        violations: list[str] = []
        for path in HARDENED_WAVE2_MODULES:
            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=str(path))
            for lineno in _find_unguarded(tree):
                violations.append(f"{path.name}:{lineno}")

        assert not violations, f"Unguarded urlparse/urlsplit calls remain: {violations}"

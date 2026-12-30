"""Offline malformed-URL hardening tests for 6 core non-API src/ modules (TASK-214).

Covers:
  1. src/technical_seo.py (TechnicalSEOAnalyzer)
  2. src/link_analyzer.py (LinkAnalyzer)
  3. src/technical_seo_auditor.py (TechnicalSEOAuditor)
  4. src/auditor.py (SEOAuditor)
  5. src/schema_engineer.py (SchemaEngineer)
  6. src/image_seo.py (ImageSEOAnalyzer)

Verifies resilience against malformed IPv6 URLs (`http://[::1`), out-of-range
and non-numeric ports (`http://example.com:99999`, `http://example.com:abc`),
control chars / null bytes, empty strings, and non-string inputs — plus an AST
guard proving 0 unguarded `urlparse()`/`urlsplit()` calls remain in all 6 files.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from src.auditor import SEOAuditor
from src.image_seo import ImageSEOAnalyzer
from src.link_analyzer import LinkAnalyzer
from src.schema_engineer import SchemaEngineer
from src.technical_seo import TechnicalSEOAnalyzer
from src.technical_seo_auditor import AuditResult, BrokenLink, TechnicalSEOAuditor

REPO_ROOT = Path(__file__).resolve().parents[1]
HARDENED_MODULES = (
    REPO_ROOT / "src" / "technical_seo.py",
    REPO_ROOT / "src" / "link_analyzer.py",
    REPO_ROOT / "src" / "technical_seo_auditor.py",
    REPO_ROOT / "src" / "auditor.py",
    REPO_ROOT / "src" / "schema_engineer.py",
    REPO_ROOT / "src" / "image_seo.py",
)

MALFORMED_URLS: tuple[Any, ...] = (
    "http://[::1",
    "https://[::1:99999/path",
    "http://example.com:99999/page",
    "http://example.com:abc/page",
    "https://example.com/\x00evil",
    "https://example.com/\r\nheader",
    "https://example.com/\x7fdel",
    "",
    "   ",
    None,
    12345,
    ["https://example.com"],
)


class TestTechnicalSEOAnalyzerMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_analyze_https_sitemap_and_robots_handle_malformed_urls_offline(
        self, bad_url: Any
    ) -> None:
        analyzer = TechnicalSEOAnalyzer()

        https_res = analyzer.analyze_https(bad_url)
        assert https_res["is_https"] is False
        assert https_res["issues"]

        with patch("src.technical_seo.requests.head", side_effect=AssertionError("Network forbidden")), patch(
            "src.technical_seo.requests.get", side_effect=AssertionError("Network forbidden")
        ):
            sitemap_res = analyzer.analyze_xml_sitemap(bad_url)
            assert sitemap_res == {"found": False, "urls": []}

            robots_res = analyzer.analyze_robots_txt(bad_url)
            assert robots_res["exists"] is False
            assert robots_res["error"] == "Invalid URL"

    def test_analyze_links_skips_malformed_hrefs_and_base_url(self) -> None:
        analyzer = TechnicalSEOAnalyzer()
        html = (
            '<a href="http://[::1">Bad IPv6</a>'
            '<a href="http://example.com:99999/bad">Bad Port</a>'
            '<a href="https://example.com/\x00bad">Null</a>'
            '<a href="/about">About</a>'
            '<a href="https://other.example/ref">External</a>'
        )
        res = analyzer.analyze_links(html, base_url="https://example.com")
        assert res["total_links"] == 5
        assert res["internal_count"] == 1
        assert res["external_count"] == 1

        # Malformed base_url must not crash
        res_bad_base = analyzer.analyze_links(html, base_url="http://[::1")
        assert res_bad_base["total_links"] == 5


class TestLinkAnalyzerMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_is_internal_returns_false_for_malformed_urls(self, bad_url: Any) -> None:
        analyzer = LinkAnalyzer("https://example.com")
        assert analyzer._is_internal(bad_url, "https://example.com") is False
        assert analyzer._is_internal("https://example.com/page", bad_url) is False

    def test_extract_internal_and_external_links_skip_malformed_urls(self) -> None:
        analyzer = LinkAnalyzer("https://example.com")
        html = (
            '<a href="http://[::1">Bad IPv6</a>'
            '<a href="http://example.com:99999/a">Bad Port</a>'
            '<a href="https://example.com/\x00null">Null</a>'
            '<a href="/guide">Guide</a>'
            '<a href="https://partner.example/doc">Partner</a>'
        )
        internal = analyzer.extract_internal_links(html)
        external = analyzer.extract_external_links(html)
        assert [item["url"] for item in internal] == ["https://example.com/guide"]
        assert [item["url"] for item in external] == ["https://partner.example/doc"]

        # Malformed base_url returns empty list instead of raising ValueError
        assert analyzer.extract_internal_links(html, base_url="http://[::1") == []


class TestTechnicalSEOAuditorMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_internal_check_normalize_and_404_redirect_handle_malformed_urls(
        self, bad_url: Any
    ) -> None:
        auditor = TechnicalSEOAuditor("https://example.com")
        auditor.crawled_pages["https://example.com/guides/seo"] = AuditResult(
            url="https://example.com/guides/seo", status_code=200
        )

        assert auditor._is_internal_url(bad_url) is False
        assert isinstance(auditor._normalize_url(bad_url), str)
        assert auditor._find_similar_page(bad_url) == "https://example.com"

        fixes = auditor.auto_fix_404(
            [BrokenLink(source_url="https://example.com", target_url=bad_url, status_code=404)]
        )
        assert len(fixes) == 1
        assert fixes[0]["suggested_redirect"] == "https://example.com"

    def test_auditor_with_malformed_site_url_never_crashes(self) -> None:
        auditor = TechnicalSEOAuditor("http://[::1")
        assert auditor._is_internal_url("https://example.com/page") is False
        assert auditor._normalize_url("/relative") == ""


class TestSEOAuditorMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_is_internal_handles_malformed_target_and_base(self, bad_url: Any) -> None:
        auditor = SEOAuditor("https://example.com")
        assert auditor._is_internal(bad_url) is False

        bad_base_auditor = SEOAuditor(bad_url)
        assert bad_base_auditor._is_internal("https://example.com/about") is False

    def test_is_internal_preserves_valid_behavior(self) -> None:
        auditor = SEOAuditor("https://example.com/start")
        assert auditor._is_internal("https://example.com/other") is True
        assert auditor._is_internal("/relative-path") is True
        assert auditor._is_internal("https://other.example/page") is False


class TestSchemaEngineerMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_init_with_malformed_url_sets_empty_base_url(self, bad_url: Any) -> None:
        eng = SchemaEngineer(dom_content="<h1>Hello</h1>", url=bad_url)
        assert eng.base_url == ""

        eng_cfg = SchemaEngineer({"url": bad_url})
        assert eng_cfg.base_url == ""

    def test_init_with_valid_url_preserves_base_url(self) -> None:
        eng = SchemaEngineer(dom_content="<h1>Hello</h1>", url="https://example.com/blog/post")
        assert eng.base_url == "https://example.com"


class TestImageSEOAnalyzerMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_generate_image_metadata_handles_malformed_urls(self, bad_url: Any) -> None:
        analyzer = ImageSEOAnalyzer()
        meta = analyzer.generate_image_metadata(
            {"keyword": "technical seo", "primary_heading": "Core Web Vitals"},
            bad_url,
        )
        assert meta["seo_filename"].endswith(".webp")
        assert meta["alt_text"]
        assert meta["title"]
        assert meta["caption"]

        # Also handle empty context with malformed URL
        fallback = analyzer.generate_image_metadata({}, bad_url)
        assert fallback["seo_filename"].endswith(".webp")


class TestHardenedCoreModulesAstGuard:
    def test_zero_unguarded_urlparse_or_urlsplit_in_all_six_hardened_modules(self) -> None:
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
        for path in HARDENED_MODULES:
            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=str(path))
            for lineno in _find_unguarded(tree):
                violations.append(f"{path.name}:{lineno}")

        assert not violations, f"Unguarded urlparse/urlsplit calls remain: {violations}"

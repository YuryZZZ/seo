"""Unit and Integration Tests for XML Sitemap Index & Multi-Type Extension Deep Audit Engine (TASK-107).

Validates:
1. XML parsing of <urlset> and <sitemapindex> documents.
2. Extension parsing: Google Image, Google Video, Google News, and XHTML Hreflang.
3. Schema constraint validation (50k URLs, 50MB, W3C Datetime, 48h News, 1k images).
4. Parity audit: non-canonical URLs, 404/500/301 status codes, noindex, robots blocks, duplicates, orphan pages.
5. Programmatic generation of compliant XML sitemaps and indexes with gzip recommendations.
6. Authoritative standards endpoint.
7. FastAPI route error handling and negative-path validation.
"""

import datetime
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schemas import (
    SitemapAuditGenerateRequest,
    SitemapAuditUrlEntry,
    SitemapHreflangEntry,
    SitemapImageEntry,
    SitemapIndexEntry,
    SitemapNewsEntry,
    SitemapParityAuditRequest,
    SitemapParityItem,
    SitemapParseRequest,
    SitemapType,
    SitemapVideoEntry,
)
from src.api.sitemap_engine import SitemapEngine

client = TestClient(app)


# ==============================================================================
# Unit Tests: Sitemap Parsing & Extensions
# ==============================================================================


def test_parse_valid_standard_urlset():
    """Verify parsing standard <urlset> with core Sitemaps 0.9 elements."""
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        <url>
            <loc>https://example.com/about</loc>
            <lastmod>2026-03-01</lastmod>
            <changefreq>weekly</changefreq>
            <priority>0.8</priority>
        </url>
        <url>
            <loc>https://example.com/pricing</loc>
            <lastmod>2026-03-02T10:00:00+00:00</lastmod>
            <changefreq>monthly</changefreq>
            <priority>0.9</priority>
        </url>
    </urlset>
    """
    engine = SitemapEngine()
    req = SitemapParseRequest(xml_content=xml)
    resp = engine.parse_sitemap(req)

    assert resp.is_valid_xml is True
    assert resp.sitemap_type == SitemapType.URLSET
    assert resp.total_urls_or_sitemaps == 2
    assert len(resp.urls) == 2
    assert resp.urls[0].loc == "https://example.com/about"
    assert resp.urls[0].lastmod == "2026-03-01"
    assert resp.urls[0].changefreq == "weekly"
    assert resp.urls[0].priority == 0.8
    assert resp.urls[0].issues == []
    assert resp.health_status in ("OPTIMAL", "ACCEPTABLE")
    assert resp.health_score >= 90.0


def test_parse_sitemap_with_all_extensions():
    """Verify parsing Google Image, Google Video, Google News, and XHTML Hreflang."""
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
            xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"
            xmlns:video="http://www.google.com/schemas/sitemap-video/1.1"
            xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"
            xmlns:xhtml="http://www.w3.org/1999/xhtml">
        <url>
            <loc>https://example.com/article-1</loc>
            <lastmod>2026-03-01</lastmod>
            <image:image>
                <image:loc>https://example.com/img1.jpg</image:loc>
                <image:title>Product Shot</image:title>
                <image:caption>Front view</image:caption>
                <image:geo_location>San Francisco, CA</image:geo_location>
                <image:license>https://creativecommons.org/licenses/by/4.0/</image:license>
            </image:image>
            <video:video>
                <video:thumbnail_loc>https://example.com/thumb.jpg</video:thumbnail_loc>
                <video:title>How to Guide</video:title>
                <video:description>Complete walkthrough</video:description>
                <video:content_loc>https://example.com/video.mp4</video:content_loc>
                <video:duration>600</video:duration>
                <video:family_friendly>yes</video:family_friendly>
                <video:live>no</video:live>
            </video:video>
            <news:news>
                <news:publication>
                    <news:name>Tech Chronicle</news:name>
                    <news:language>en</news:language>
                </news:publication>
                <news:publication_date>2026-03-01T12:00:00+00:00</news:publication_date>
                <news:title>Major Breakthrough in SEO</news:title>
            </news:news>
            <xhtml:link rel="alternate" hreflang="es" href="https://example.com/es/article-1" />
            <xhtml:link rel="alternate" hreflang="fr" href="https://example.com/fr/article-1" />
        </url>
    </urlset>
    """
    engine = SitemapEngine()
    req = SitemapParseRequest(xml_content=xml)
    resp = engine.parse_sitemap(req)

    assert resp.is_valid_xml is True
    assert len(resp.urls) == 1
    url = resp.urls[0]

    # Check images
    assert len(url.images) == 1
    assert url.images[0].loc == "https://example.com/img1.jpg"
    assert url.images[0].title == "Product Shot"
    assert url.images[0].caption == "Front view"
    assert url.images[0].geo_location == "San Francisco, CA"
    assert url.images[0].license == "https://creativecommons.org/licenses/by/4.0/"

    # Check videos
    assert len(url.videos) == 1
    assert url.videos[0].thumbnail_loc == "https://example.com/thumb.jpg"
    assert url.videos[0].title == "How to Guide"
    assert url.videos[0].duration_seconds == 600
    assert url.videos[0].family_friendly is True

    # Check news
    assert url.news is not None
    assert url.news.publication_name == "Tech Chronicle"
    assert url.news.publication_language == "en"
    assert url.news.title == "Major Breakthrough in SEO"

    # Check hreflang
    assert len(url.hreflang_alternates) == 2
    assert url.hreflang_alternates[0].hreflang == "es"
    assert url.hreflang_alternates[0].href == "https://example.com/es/article-1"
    assert url.hreflang_alternates[1].hreflang == "fr"


def test_parse_sitemap_index():
    """Verify parsing <sitemapindex> documents."""
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        <sitemap>
            <loc>https://example.com/sitemap-posts.xml</loc>
            <lastmod>2026-03-01</lastmod>
        </sitemap>
        <sitemap>
            <loc>https://example.com/sitemap-products.xml</loc>
            <lastmod>2026-03-02</lastmod>
        </sitemap>
    </sitemapindex>
    """
    engine = SitemapEngine()
    req = SitemapParseRequest(xml_content=xml)
    resp = engine.parse_sitemap(req)

    assert resp.is_valid_xml is True
    assert resp.sitemap_type == SitemapType.SITEMAP_INDEX
    assert resp.total_urls_or_sitemaps == 2
    assert len(resp.sitemaps) == 2
    assert resp.sitemaps[0].loc == "https://example.com/sitemap-posts.xml"
    assert resp.sitemaps[1].loc == "https://example.com/sitemap-products.xml"
    assert resp.health_status == "OPTIMAL"


def test_parse_invalid_xml_syntax():
    """Verify error reporting on malformed XML."""
    bad_xml = "<urlset><url><loc>https://example.com/unterminated></urlset>"
    engine = SitemapEngine()
    req = SitemapParseRequest(xml_content=bad_xml)
    resp = engine.parse_sitemap(req)

    assert resp.is_valid_xml is False
    assert len(resp.syntax_errors) > 0
    assert resp.health_status == "CRITICAL"
    assert resp.health_score == 0.0


def test_parse_invalid_root_element():
    """Verify error reporting on non-standard root tag."""
    xml = "<feed><title>Feed</title></feed>"
    engine = SitemapEngine()
    req = SitemapParseRequest(xml_content=xml)
    resp = engine.parse_sitemap(req)

    assert resp.is_valid_xml is True
    assert any("Root tag must be <urlset> or <sitemapindex>" in v for v in resp.schema_violations)
    assert resp.health_status == "CRITICAL"


def test_parse_schema_violations_and_entry_issues():
    """Verify detection of invalid changefreq, invalid priority, relative URL, future lastmod."""
    future_date = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=10)).strftime("%Y-%m-%d")
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        <url>
            <loc>/relative-url</loc>
            <lastmod>{future_date}</lastmod>
            <changefreq>sometimes</changefreq>
            <priority>2.5</priority>
        </url>
        <url>
            <loc>https://example.com/missing-video-fields</loc>
            <video:video xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">
                <video:thumbnail_loc>https://example.com/t.jpg</video:thumbnail_loc>
            </video:video>
        </url>
    </urlset>
    """
    engine = SitemapEngine()
    req = SitemapParseRequest(xml_content=xml)
    resp = engine.parse_sitemap(req)

    assert resp.is_valid_xml is True
    assert len(resp.urls) == 2
    u1_issues = resp.urls[0].issues
    assert any("must be absolute" in i for i in u1_issues)
    assert any("future" in i for i in u1_issues)
    assert any("Invalid changefreq" in i for i in u1_issues)
    assert any("must be between 0.0 and 1.0" in i for i in u1_issues)

    u2_issues = resp.urls[1].issues
    assert any("Video extension is missing required" in i for i in u2_issues)
    assert resp.health_score < 100.0


def test_w3c_datetime_validation():
    """Verify W3C datetime parsing rules."""
    engine = SitemapEngine()

    # Valid
    ok, err = engine.validate_w3c_datetime("2026-03-01")
    assert ok is True and err is None

    ok, err = engine.validate_w3c_datetime("2026-03-01T15:30:00+00:00")
    assert ok is True and err is None

    ok, err = engine.validate_w3c_datetime("2026-03-01T15:30:00Z")
    assert ok is True and err is None

    # Invalid format
    ok, err = engine.validate_w3c_datetime("01/03/2026")
    assert ok is False and "does not match" in err

    # Empty
    ok, err = engine.validate_w3c_datetime("")
    assert ok is False and "empty" in err

    # Invalid calendar date
    ok, err = engine.validate_w3c_datetime("2026-02-31")
    assert ok is False and "Invalid calendar date" in err


# ==============================================================================
# Unit Tests: Canonical & Indexability Parity Audit
# ==============================================================================


def test_parity_audit_all_valid():
    """Verify parity audit when all URLs are 200, self-canonical, and indexable."""
    engine = SitemapEngine()
    req = SitemapParityAuditRequest(
        sitemap_urls=[
            "https://example.com/page-1",
            "https://example.com/page-2",
        ],
        crawled_pages=[
            SitemapParityItem(
                url="https://example.com/page-1",
                status_code=200,
                canonical_url="https://example.com/page-1",
                meta_robots="index, follow",
                is_robots_allowed=True,
            ),
            SitemapParityItem(
                url="https://example.com/page-2",
                status_code=200,
                canonical_url="https://example.com/page-2",
                meta_robots="index, follow",
                is_robots_allowed=True,
            ),
        ],
    )
    resp = engine.audit_parity(req)

    assert resp.total_sitemap_urls == 2
    assert resp.valid_canonical_indexable_urls == 2
    assert resp.non_canonical_urls == []
    assert resp.non_200_urls == {}
    assert resp.noindex_urls == []
    assert resp.robots_blocked_urls == []
    assert resp.duplicate_urls == []
    assert resp.orphan_urls == []
    assert resp.health_score == 100.0
    assert resp.health_status == "OPTIMAL"


def test_parity_audit_detects_waste_and_orphans():
    """Verify parity audit detects 404, non-canonical, noindex, robots blocks, and orphans."""
    engine = SitemapEngine()
    req = SitemapParityAuditRequest(
        sitemap_urls=[
            "https://example.com/good",
            "https://example.com/duplicate",
            "https://example.com/duplicate",
            "https://example.com/not-found",
            "https://example.com/canonical-mismatch",
            "https://example.com/noindex-page",
            "https://example.com/robots-blocked",
        ],
        crawled_pages=[
            SitemapParityItem(
                url="https://example.com/good",
                status_code=200,
                canonical_url="https://example.com/good",
            ),
            SitemapParityItem(
                url="https://example.com/duplicate",
                status_code=200,
                canonical_url="https://example.com/duplicate",
            ),
            SitemapParityItem(
                url="https://example.com/not-found",
                status_code=404,
            ),
            SitemapParityItem(
                url="https://example.com/canonical-mismatch",
                status_code=200,
                canonical_url="https://example.com/authoritative-target",
            ),
            SitemapParityItem(
                url="https://example.com/noindex-page",
                status_code=200,
                meta_robots="noindex, follow",
            ),
            SitemapParityItem(
                url="https://example.com/robots-blocked",
                status_code=200,
                is_robots_allowed=False,
            ),
            SitemapParityItem(
                url="https://example.com/orphan-discovered",
                status_code=200,
                canonical_url="https://example.com/orphan-discovered",
                is_robots_allowed=True,
            ),
        ],
    )
    resp = engine.audit_parity(req)

    assert resp.total_sitemap_urls == 7
    assert resp.valid_canonical_indexable_urls == 2  # good and first duplicate
    assert "https://example.com/duplicate" in resp.duplicate_urls
    assert "404" in resp.non_200_urls
    assert "https://example.com/not-found" in resp.non_200_urls["404"]
    assert "https://example.com/canonical-mismatch" in resp.non_canonical_urls
    assert "https://example.com/noindex-page" in resp.noindex_urls
    assert "https://example.com/robots-blocked" in resp.robots_blocked_urls
    assert "https://example.com/orphan-discovered" in resp.orphan_urls
    assert resp.health_score <= 75.0
    assert len(resp.recommendations) >= 5


def test_news_older_than_48h_warning():
    """Verify detection of news article older than 48 hours."""
    old_date = "2020-01-01T00:00:00+00:00"
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
            xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
        <url>
            <loc>https://example.com/ancient-news</loc>
            <news:news>
                <news:publication>
                    <news:name>Old News</news:name>
                    <news:language>en</news:language>
                </news:publication>
                <news:publication_date>{old_date}</news:publication_date>
                <news:title>Ancient Story</news:title>
            </news:news>
        </url>
    </urlset>
    """
    engine = SitemapEngine()
    resp = engine.parse_sitemap(SitemapParseRequest(xml_content=xml))
    assert resp.is_valid_xml is True
    assert len(resp.urls) == 1
    assert any("older than 48 hours" in issue for issue in resp.urls[0].issues)


def test_generate_sitemap_gzip_recommendation():
    """Verify is_gzip_recommended is True when entries exceed threshold."""
    engine = SitemapEngine()
    large_entries = [
        SitemapAuditUrlEntry(loc=f"https://example.com/p/{i}") for i in range(10_005)
    ]
    resp = engine.generate_sitemap(SitemapAuditGenerateRequest(urls=large_entries))
    assert resp.is_gzip_recommended is True
    assert resp.total_entries == 10005


def test_generate_sitemap_validation_errors():
    """Verify ValueError when generating empty urlset or sitemapindex."""
    engine = SitemapEngine()
    with pytest.raises(ValueError, match="urls list cannot be empty"):
        engine.generate_sitemap(SitemapAuditGenerateRequest(is_index=False, urls=[]))

    with pytest.raises(ValueError, match="sitemaps list cannot be empty"):
        engine.generate_sitemap(SitemapAuditGenerateRequest(is_index=True, sitemaps=[]))


# ==============================================================================
# Unit Tests: Sitemap Generation & Standards
# ==============================================================================


def test_generate_audit_urlset_with_extensions():
    """Verify serialization of XML urlset with extensions."""
    engine = SitemapEngine()
    req = SitemapAuditGenerateRequest(
        urls=[
            SitemapAuditUrlEntry(
                loc="https://example.com/article",
                lastmod="2026-03-01",
                changefreq="weekly",
                priority=0.8,
                images=[SitemapImageEntry(loc="https://example.com/img.jpg", title="Img")],
                videos=[
                    SitemapVideoEntry(
                        thumbnail_loc="https://example.com/t.jpg",
                        title="Vid",
                        description="Desc",
                        content_loc="https://example.com/v.mp4",
                    )
                ],
                news=SitemapNewsEntry(
                    publication_name="News",
                    publication_language="en",
                    publication_date="2026-03-01T10:00:00+00:00",
                    title="Breaking",
                ),
                hreflang_alternates=[
                    SitemapHreflangEntry(hreflang="es", href="https://example.com/es/article")
                ],
            )
        ]
    )
    resp = engine.generate_sitemap(req)

    assert resp.total_entries == 1
    assert resp.estimated_size_bytes > 0
    assert "xmlns:image=" in resp.xml_content
    assert "xmlns:video=" in resp.xml_content
    assert "xmlns:news=" in resp.xml_content
    assert "xmlns:xhtml=" in resp.xml_content
    assert "<image:loc>https://example.com/img.jpg</image:loc>" in resp.xml_content
    assert "<video:title>Vid</video:title>" in resp.xml_content
    assert "<news:title>Breaking</news:title>" in resp.xml_content
    assert 'hreflang="es"' in resp.xml_content
    assert "Sitemap: https://example.com/sitemap.xml" in resp.robots_txt_directive


def test_generate_audit_sitemap_index():
    """Verify serialization of XML sitemapindex."""
    engine = SitemapEngine()
    req = SitemapAuditGenerateRequest(
        is_index=True,
        sitemaps=[
            SitemapIndexEntry(loc="https://example.com/sitemap-1.xml", lastmod="2026-03-01"),
            SitemapIndexEntry(loc="https://example.com/sitemap-2.xml", lastmod="2026-03-02"),
        ],
    )
    resp = engine.generate_sitemap(req)

    assert resp.total_entries == 2
    assert "<sitemapindex" in resp.xml_content
    assert "<loc>https://example.com/sitemap-1.xml</loc>" in resp.xml_content
    assert "<lastmod>2026-03-01</lastmod>" in resp.xml_content
    assert "Sitemap: https://example.com/sitemap_index.xml" in resp.robots_txt_directive


def test_get_standards():
    """Verify reference standards payload."""
    engine = SitemapEngine()
    resp = engine.get_standards()

    assert resp.protocol_limits["max_urls_per_sitemap"] == 50000
    assert resp.protocol_limits["max_uncompressed_file_size_mb"] == 50.0
    assert "image_namespace" in resp.extension_schemas
    assert "YYYY-MM-DD" in resp.w3c_datetime_rules["valid_formats"]
    assert len(resp.canonical_guidelines) >= 4


# ==============================================================================
# Integration Tests: FastAPI Endpoints
# ==============================================================================


def test_api_sitemap_parse():
    """Test POST /api/v1/sitemap/parse endpoint."""
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        <url>
            <loc>https://example.com/home</loc>
            <lastmod>2026-03-01</lastmod>
        </url>
    </urlset>
    """
    res = client.post("/api/v1/sitemap/parse", json={"xml_content": xml})
    assert res.status_code == 200
    data = res.json()
    assert data["sitemap_type"] == "urlset"
    assert data["total_urls_or_sitemaps"] == 1
    assert data["urls"][0]["loc"] == "https://example.com/home"


def test_api_sitemap_parse_validation_error():
    """Test POST /api/v1/sitemap/parse with empty content."""
    res = client.post("/api/v1/sitemap/parse", json={"xml_content": "   "})
    assert res.status_code == 400
    assert "cannot be empty" in res.json()["detail"].lower()


def test_api_sitemap_audit_parity():
    """Test POST /api/v1/sitemap/audit-parity endpoint."""
    payload = {
        "sitemap_urls": ["https://example.com/a", "https://example.com/b"],
        "crawled_pages": [
            {"url": "https://example.com/a", "status_code": 200, "canonical_url": "https://example.com/a"},
            {"url": "https://example.com/b", "status_code": 404},
        ],
    }
    res = client.post("/api/v1/sitemap/audit-parity", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["total_sitemap_urls"] == 2
    assert data["valid_canonical_indexable_urls"] == 1
    assert "404" in data["non_200_urls"]


def test_api_sitemap_audit_parity_validation_error():
    """Test POST /api/v1/sitemap/audit-parity with empty arrays."""
    res = client.post("/api/v1/sitemap/audit-parity", json={"sitemap_urls": [], "crawled_pages": []})
    assert res.status_code == 422  # Pydantic min_length validation


def test_api_sitemap_generate():
    """Test POST /api/v1/sitemap/generate endpoint."""
    payload = {
        "is_index": False,
        "urls": [
            {
                "loc": "https://example.com/prod",
                "lastmod": "2026-03-01",
                "changefreq": "daily",
                "priority": 0.9,
            }
        ],
    }
    res = client.post("/api/v1/sitemap/generate", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert "<loc>https://example.com/prod</loc>" in data["xml_content"]
    assert data["total_entries"] == 1


def test_api_sitemap_standards():
    """Test GET /api/v1/sitemap/standards endpoint."""
    res = client.get("/api/v1/sitemap/standards")
    assert res.status_code == 200
    data = res.json()
    assert "protocol_limits" in data
    assert "extension_schemas" in data
    assert "w3c_datetime_rules" in data


def test_api_sitemap_exception_handling():
    """Test 500 error handling when unexpected exception occurs."""
    with patch.object(SitemapEngine, "parse_sitemap", side_effect=RuntimeError("Engine failure")):
        res = client.post("/api/v1/sitemap/parse", json={"xml_content": "<urlset></urlset>"})
        assert res.status_code == 500
        assert "Internal server error" in res.json()["detail"]

    with patch.object(SitemapEngine, "audit_parity", side_effect=RuntimeError("Parity failure")):
        res = client.post(
            "/api/v1/sitemap/audit-parity",
            json={
                "sitemap_urls": ["https://example.com"],
                "crawled_pages": [{"url": "https://example.com", "status_code": 200}],
            },
        )
        assert res.status_code == 500
        assert "Internal server error" in res.json()["detail"]

    with patch.object(SitemapEngine, "generate_sitemap", side_effect=RuntimeError("Generate failure")):
        res = client.post(
            "/api/v1/sitemap/generate",
            json={"is_index": False, "urls": [{"loc": "https://example.com"}]},
        )
        assert res.status_code == 500
        assert "Internal server error" in res.json()["detail"]

"""
Comprehensive Unit & Integration Test Suite for XML Sitemaps,
Index Partitioning & Robots.txt Directives (TASK-085).
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schemas import (
    RobotsPathTestRequest,
    RobotsRuleDirective,
    RobotsTxtGenerateRequest,
    SitemapChangeFreq,
    SitemapGenerateRequest,
    SitemapImageItem,
    SitemapNewsItem,
    SitemapNewsPublication,
    SitemapUrlEntry,
)
from src.api.sitemap_engine import SitemapEngine


@pytest.fixture
def client():
    return TestClient(app)


# ===========================================================================
# 1. SitemapEngine Unit Tests
# ===========================================================================

def test_generate_standard_sitemap_xml():
    entries = [
        SitemapUrlEntry(
            loc="https://example.com/page-1",
            lastmod="2026-03-01",
            changefreq=SitemapChangeFreq.DAILY,
            priority=0.8,
        ),
        SitemapUrlEntry(
            loc="https://example.com/page-2",
        ),
    ]
    xml = SitemapEngine.generate_sitemap_xml(entries)

    assert '<?xml version="1.0" encoding="UTF-8"?>' in xml
    assert '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"' in xml
    assert "<loc>https://example.com/page-1</loc>" in xml
    assert "<lastmod>2026-03-01</lastmod>" in xml
    assert "<changefreq>daily</changefreq>" in xml
    assert "<priority>0.8</priority>" in xml
    assert "<loc>https://example.com/page-2</loc>" in xml


def test_generate_sitemap_xml_with_images_and_news():
    entries = [
        SitemapUrlEntry(
            loc="https://example.com/article-with-media",
            lastmod="2026-03-05T12:00:00Z",
            images=[
                SitemapImageItem(
                    loc="https://example.com/images/hero.jpg",
                    title="Hero Visual",
                    caption="Comprehensive graph of search signals",
                ),
            ],
            news=SitemapNewsItem(
                publication=SitemapNewsPublication(name="Tech Tribune", language="en"),
                publication_date="2026-03-05T12:00:00Z",
                title="Major Search Engine Algorithm Update",
            ),
        )
    ]
    xml = SitemapEngine.generate_sitemap_xml(entries)

    assert "xmlns:image=" in xml
    assert "xmlns:news=" in xml
    assert "<image:loc>https://example.com/images/hero.jpg</image:loc>" in xml
    assert "<image:title>Hero Visual</image:title>" in xml
    assert "<image:caption>Comprehensive graph of search signals</image:caption>" in xml
    assert "<news:name>Tech Tribune</news:name>" in xml
    assert "<news:language>en</news:language>" in xml
    assert "<news:publication_date>2026-03-05T12:00:00Z</news:publication_date>" in xml
    assert "<news:title>Major Search Engine Algorithm Update</news:title>" in xml


def test_generate_sitemap_index_xml():
    sitemaps = [
        {"loc": "https://example.com/sitemap-1.xml", "lastmod": "2026-03-01"},
        {"loc": "https://example.com/sitemap-2.xml"},
    ]
    xml = SitemapEngine.generate_sitemap_index_xml(sitemaps)

    assert '<?xml version="1.0" encoding="UTF-8"?>' in xml
    assert "<sitemapindex" in xml
    assert "<sitemap>" in xml
    assert "<loc>https://example.com/sitemap-1.xml</loc>" in xml
    assert "<lastmod>2026-03-01</lastmod>" in xml
    assert "<loc>https://example.com/sitemap-2.xml</loc>" in xml


def test_generate_partitioned_sitemaps_under_limit():
    entries = [
        SitemapUrlEntry(loc=f"https://example.com/p-{i}", lastmod="2026-03-01")
        for i in range(5)
    ]
    req = SitemapGenerateRequest(
        entries=entries,
        base_sitemap_url="https://example.com/sitemaps",
        partition_limit=10,
    )
    resp = SitemapEngine.generate_partitioned_sitemaps(req)

    assert resp.is_partitioned is False
    assert resp.total_urls == 5
    assert resp.partition_count == 1
    assert resp.index_xml is None
    assert len(resp.partitions) == 1
    assert resp.partitions[0].filename == "sitemap.xml"
    assert resp.partitions[0].url_count == 5


def test_generate_partitioned_sitemaps_exceeding_limit():
    entries = [
        SitemapUrlEntry(loc=f"https://example.com/post-{i}", lastmod=f"2026-03-0{i+1}")
        for i in range(7)
    ]
    req = SitemapGenerateRequest(
        entries=entries,
        base_sitemap_url="https://example.com/sitemaps",
        partition_limit=3,
    )
    resp = SitemapEngine.generate_partitioned_sitemaps(req)

    assert resp.is_partitioned is True
    assert resp.total_urls == 7
    assert resp.partition_count == 3
    assert resp.index_xml is not None
    assert "https://example.com/sitemaps/sitemap-1.xml" in resp.index_xml
    assert "https://example.com/sitemaps/sitemap-2.xml" in resp.index_xml
    assert "https://example.com/sitemaps/sitemap-3.xml" in resp.index_xml
    assert len(resp.partitions) == 3
    assert resp.partitions[0].filename == "sitemap-1.xml"
    assert resp.partitions[0].url_count == 3
    assert resp.partitions[1].filename == "sitemap-2.xml"
    assert resp.partitions[1].url_count == 3
    assert resp.partitions[2].filename == "sitemap-3.xml"
    assert resp.partitions[2].url_count == 1


def test_format_robots_txt():
    req = RobotsTxtGenerateRequest(
        rules=[
            RobotsRuleDirective(
                user_agent="Googlebot",
                allow=["/public/", "/articles/"],
                disallow=["/private/", "/tmp/"],
                crawl_delay=2,
            ),
            RobotsRuleDirective(
                user_agent="*",
                allow=["/"],
                disallow=["/admin/"],
            ),
        ],
        sitemaps=["https://example.com/sitemap.xml", "https://example.com/sitemap-news.xml"],
        host="example.com",
    )
    txt = SitemapEngine.format_robots_txt(req)

    assert "User-agent: Googlebot" in txt
    assert "Allow: /public/" in txt
    assert "Disallow: /private/" in txt
    assert "Crawl-delay: 2" in txt
    assert "User-agent: *" in txt
    assert "Disallow: /admin/" in txt
    assert "Sitemap: https://example.com/sitemap.xml" in txt
    assert "Sitemap: https://example.com/sitemap-news.xml" in txt
    assert "Host: example.com" in txt


def test_robots_path_matching_precedence_and_patterns():
    robots_content = """
User-agent: *
Disallow: /admin/
Allow: /admin/public/
Disallow: /*.pdf$
Allow: /downloads/special.pdf
Disallow: /temp*

User-agent: BadBot
Disallow: /
"""
    # 1. Allowed by default on root
    r1 = SitemapEngine.test_robots_path(
        RobotsPathTestRequest(robots_txt=robots_content, user_agent="Googlebot", path="/")
    )
    assert r1.is_allowed is True

    # 2. Disallowed by /admin/
    r2 = SitemapEngine.test_robots_path(
        RobotsPathTestRequest(robots_txt=robots_content, user_agent="Googlebot", path="/admin/dashboard")
    )
    assert r2.is_allowed is False
    assert r2.matched_rule == "Disallow: /admin/"

    # 3. Longest rule precedence: /admin/public/ (Allow length 14) beats /admin/ (Disallow length 7)
    r3 = SitemapEngine.test_robots_path(
        RobotsPathTestRequest(robots_txt=robots_content, user_agent="Googlebot", path="/admin/public/info")
    )
    assert r3.is_allowed is True
    assert r3.matched_rule == "Allow: /admin/public/"

    # 4. End-of-string anchor pattern /*.pdf$
    r4 = SitemapEngine.test_robots_path(
        RobotsPathTestRequest(robots_txt=robots_content, user_agent="Googlebot", path="/files/document.pdf")
    )
    assert r4.is_allowed is False
    assert r4.matched_rule == "Disallow: /*.pdf$"

    # 5. Longest rule beats wildcard: /downloads/special.pdf
    r5 = SitemapEngine.test_robots_path(
        RobotsPathTestRequest(robots_txt=robots_content, user_agent="Googlebot", path="/downloads/special.pdf")
    )
    assert r5.is_allowed is True
    assert r5.matched_rule == "Allow: /downloads/special.pdf"

    # 6. Specific user-agent BadBot disallows everything
    r6 = SitemapEngine.test_robots_path(
        RobotsPathTestRequest(robots_txt=robots_content, user_agent="BadBot", path="/blog/post")
    )
    assert r6.is_allowed is False
    assert r6.matched_rule == "Disallow: /"


def test_robots_path_empty_disallow_and_no_rules():
    robots_content = """
User-agent: Googlebot
Disallow:
"""
    # Empty disallow allows everything
    res = SitemapEngine.test_robots_path(
        RobotsPathTestRequest(robots_txt=robots_content, user_agent="Googlebot", path="/anything")
    )
    assert res.is_allowed is True

    # Unknown bot with no * rule
    res_unknown = SitemapEngine.test_robots_path(
        RobotsPathTestRequest(robots_txt=robots_content, user_agent="UnknownCrawler", path="/anything")
    )
    assert res_unknown.is_allowed is True
    assert "allowed by default" in res_unknown.reason.lower()


# ===========================================================================
# 2. REST API Integration Tests
# ===========================================================================

def test_api_sitemaps_generate(client):
    payload = {
        "entries": [
            {
                "loc": "https://example.com/blog/seo-guide",
                "priority": 0.8,
                "changefreq": "weekly",
            }
        ],
        "partition_limit": 50000,
    }
    resp = client.post("/api/v1/sitemaps/generate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_partitioned"] is False
    assert data["total_urls"] == 1
    assert "https://example.com/blog/seo-guide" in data["partitions"][0]["xml_content"]


def test_api_sitemaps_generate_validation_error(client):
    # Empty entries list returns 422
    payload = {"entries": []}
    resp = client.post("/api/v1/sitemaps/generate", json=payload)
    assert resp.status_code == 422


def test_api_robots_generate(client):
    payload = {
        "rules": [
            {
                "user_agent": "*",
                "allow": ["/public/"],
                "disallow": ["/private/"],
            }
        ],
        "sitemaps": ["https://example.com/sitemap.xml"],
    }
    resp = client.post("/api/v1/robots/generate", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["rule_count"] == 1
    assert data["sitemap_count"] == 1
    assert "User-agent: *" in data["content"]


def test_api_robots_test(client):
    payload = {
        "robots_txt": "User-agent: *\nDisallow: /admin/\n",
        "user_agent": "Googlebot",
        "path": "/admin/dashboard",
    }
    resp = client.post("/api/v1/robots/test", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_allowed"] is False
    assert data["matched_rule"] == "Disallow: /admin/"


def test_api_sitemaps_exception_handling(client):
    with patch.object(SitemapEngine, "partition_sitemap", side_effect=RuntimeError("Sitemap failure")):
        payload = {
            "entries": [{"loc": "https://example.com/test"}],
        }
        resp = client.post("/api/v1/sitemaps/generate", json=payload)
        assert resp.status_code == 500
        assert "Failed to generate XML sitemap" in resp.json()["detail"]


def test_api_robots_generate_exception_handling(client):
    with patch.object(SitemapEngine, "generate_robots_txt", side_effect=RuntimeError("Robots format failure")):
        payload = {
            "rules": [{"user_agent": "*", "allow": ["/"], "disallow": []}],
        }
        resp = client.post("/api/v1/robots/generate", json=payload)
        assert resp.status_code == 500


def test_api_robots_test_exception_handling(client):
    with patch.object(SitemapEngine, "test_robots_path", side_effect=RuntimeError("Robots path test failure")):
        payload = {
            "robots_txt": "User-agent: *\nDisallow: /admin/",
            "user_agent": "Googlebot",
            "path": "/admin",
        }
        resp = client.post("/api/v1/robots/test", json=payload)
        assert resp.status_code == 500
        assert "Failed to evaluate robots.txt path" in resp.json()["detail"]

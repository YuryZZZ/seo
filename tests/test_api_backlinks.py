"""Tests for Backlink Toxicity, Anchor Diversity & Automated Google Disavow Engine (TASK-093)."""

from unittest.mock import patch
from fastapi.testclient import TestClient
import pytest

from src.api.app import app
from src.api.backlink_toxicity_engine import BacklinkToxicityEngine
from src.api.schemas import (
    AnchorCategory,
    BacklinkAuditRequest,
    BacklinkItem,
    DisavowGenerateRequest,
    ToxicityRiskLevel,
    ToxicSignalType,
)

client = TestClient(app)


class TestBacklinkToxicityEngineUnit:
    """Unit tests for backlink toxicity evaluation, anchor classification, and disavow generation."""

    def test_extract_root_domain(self):
        """Should accurately extract normalized root domains across varying formats."""
        assert BacklinkToxicityEngine.extract_root_domain("https://www.example.com/page/1") == "example.com"
        assert BacklinkToxicityEngine.extract_root_domain("http://sub.domain.org:8080/path") == "sub.domain.org"
        assert BacklinkToxicityEngine.extract_root_domain("spamlink.xyz") == "spamlink.xyz"
        assert BacklinkToxicityEngine.extract_root_domain("www.blog.net/article") == "blog.net"
        assert BacklinkToxicityEngine.extract_root_domain("") == ""

    def test_categorize_anchor(self):
        """Should classify anchor texts into proper categorical taxonomy."""
        brands = ["Acme", "AcmeSEO"]
        keywords = ["rank tracker", "seo audit tool", "keyword research"]

        # Empty / Whitespace
        assert BacklinkToxicityEngine.categorize_anchor("", brands, keywords) == AnchorCategory.EMPTY
        assert BacklinkToxicityEngine.categorize_anchor("   ", brands, keywords) == AnchorCategory.EMPTY
        assert BacklinkToxicityEngine.categorize_anchor(None, brands, keywords) == AnchorCategory.EMPTY

        # Naked URL
        assert BacklinkToxicityEngine.categorize_anchor("https://acme.com", brands, keywords) == AnchorCategory.NAKED_URL
        assert BacklinkToxicityEngine.categorize_anchor("www.acme.com/tool", brands, keywords) == AnchorCategory.NAKED_URL
        assert BacklinkToxicityEngine.categorize_anchor("acme.com", brands, keywords) == AnchorCategory.NAKED_URL

        # Branded
        assert BacklinkToxicityEngine.categorize_anchor("Acme platform", brands, keywords) == AnchorCategory.BRANDED
        assert BacklinkToxicityEngine.categorize_anchor("powered by acmeseo", brands, keywords) == AnchorCategory.BRANDED

        # Exact Match
        assert BacklinkToxicityEngine.categorize_anchor("rank tracker", brands, keywords) == AnchorCategory.EXACT_MATCH
        assert BacklinkToxicityEngine.categorize_anchor("SEO Audit Tool", brands, keywords) == AnchorCategory.EXACT_MATCH

        # Partial Match
        assert BacklinkToxicityEngine.categorize_anchor("the best rank tracker in 2026", brands, keywords) == AnchorCategory.PARTIAL_MATCH

        # Generic
        assert BacklinkToxicityEngine.categorize_anchor("click here", brands, keywords) == AnchorCategory.GENERIC
        assert BacklinkToxicityEngine.categorize_anchor("visit website", brands, keywords) == AnchorCategory.GENERIC
        assert BacklinkToxicityEngine.categorize_anchor("read more", brands, keywords) == AnchorCategory.GENERIC

    def test_evaluate_link_toxicity_clean(self):
        """Clean link with high DA, low spam score, and natural anchor should not be flagged."""
        link = BacklinkItem(
            source_url="https://reputable-tech.com/review",
            target_url="https://example.com/guide",
            anchor_text="according to this technical guide",
            domain_authority=68,
            spam_score=2,
            is_dofollow=True,
        )
        flag = BacklinkToxicityEngine.evaluate_link_toxicity(link, spam_threshold=50)
        assert flag is None

    def test_evaluate_link_toxicity_suspicious_tld(self):
        """Link originating from spam TLD (.xyz, .top) should be flagged with domain scope."""
        link = BacklinkItem(
            source_url="https://cheap-links.xyz/page1",
            target_url="https://example.com/",
            anchor_text="useful tool",
            domain_authority=12,
            spam_score=15,
            is_dofollow=True,
        )
        flag = BacklinkToxicityEngine.evaluate_link_toxicity(link, spam_threshold=50)
        assert flag is not None
        assert ToxicSignalType.SUSPICIOUS_TLD in flag.signals
        assert flag.recommended_disavow_scope == "domain"
        assert flag.source_domain == "cheap-links.xyz"

    def test_evaluate_link_toxicity_toxic_anchor(self):
        """Link with casino/pharma anchor pattern should be flagged."""
        link = BacklinkItem(
            source_url="https://random-forum.net/thread-99",
            target_url="https://example.com/blog",
            anchor_text="best online casino bonus",
            domain_authority=25,
            spam_score=10,
            is_dofollow=True,
        )
        flag = BacklinkToxicityEngine.evaluate_link_toxicity(link, spam_threshold=50)
        assert flag is not None
        assert ToxicSignalType.TOXIC_ANCHOR_PATTERN in flag.signals
        assert flag.toxicity_score >= 45.0

    def test_evaluate_link_toxicity_high_spam_score(self):
        """Link exceeding third-party spam score threshold should be flagged."""
        link = BacklinkItem(
            source_url="https://shady-aggregator.com/links",
            target_url="https://example.com/",
            anchor_text="website",
            domain_authority=8,
            spam_score=78,
            is_dofollow=True,
        )
        flag = BacklinkToxicityEngine.evaluate_link_toxicity(link, spam_threshold=50)
        assert flag is not None
        assert ToxicSignalType.HIGH_SPAM_SCORE in flag.signals
        assert flag.recommended_disavow_scope == "domain"

    def test_evaluate_link_toxicity_zero_authority_farm(self):
        """Near-zero authority domain with spam signals should trigger ZERO_AUTHORITY_FARM."""
        link = BacklinkItem(
            source_url="https://linkfarm001.info/p",
            target_url="https://example.com/",
            anchor_text="seo tool",
            domain_authority=2,
            spam_score=35,
            is_dofollow=True,
        )
        flag = BacklinkToxicityEngine.evaluate_link_toxicity(link, spam_threshold=50)
        assert flag is not None
        assert ToxicSignalType.ZERO_AUTHORITY_FARM in flag.signals

    def test_evaluate_link_toxicity_sitewide_blast(self):
        """High-frequency link blast from single domain should trigger SITEWIDE_BLAST."""
        link = BacklinkItem(
            source_url="https://footer-spammer.org/subpage-12",
            target_url="https://example.com/",
            anchor_text="keyword",
            domain_authority=15,
            spam_score=40,
            is_dofollow=True,
        )
        domain_counts = {"footer-spammer.org": 25}
        flag = BacklinkToxicityEngine.evaluate_link_toxicity(link, spam_threshold=50, domain_link_counts=domain_counts)
        assert flag is not None
        assert ToxicSignalType.SITEWIDE_BLAST in flag.signals

    def test_evaluate_link_toxicity_dofollow_vs_nofollow(self):
        """Dofollow links should receive higher toxicity multiplier than nofollow."""
        link_do = BacklinkItem(
            source_url="https://moderatespam.org/link1",
            target_url="https://example.com/",
            anchor_text="generic link",
            domain_authority=20,
            spam_score=60,
            is_dofollow=True,
        )
        link_no = BacklinkItem(
            source_url="https://moderatespam.org/link1",
            target_url="https://example.com/",
            anchor_text="generic link",
            domain_authority=20,
            spam_score=60,
            is_dofollow=False,
        )
        flag_do = BacklinkToxicityEngine.evaluate_link_toxicity(link_do, spam_threshold=50)
        flag_no = BacklinkToxicityEngine.evaluate_link_toxicity(link_no, spam_threshold=50)
        assert flag_do is not None and flag_no is not None
        assert flag_do.toxicity_score > flag_no.toxicity_score

    def test_audit_backlinks_empty(self):
        """Empty backlink request should return pristine baseline score."""
        req = BacklinkAuditRequest(domain="clean-site.com", backlinks=[])
        res = BacklinkToxicityEngine.audit_backlinks(req)
        assert res.total_backlinks_analyzed == 0
        assert res.backlink_health_score == 100.0
        assert res.risk_level == ToxicityRiskLevel.LOW
        assert res.toxic_links_count == 0

    def test_audit_backlinks_healthy_profile(self):
        """Healthy backlink profile should score above 80 and have LOW risk."""
        backlinks = [
            BacklinkItem(
                source_url=f"https://authority-{i}.com/article",
                target_url="https://example.com/",
                anchor_text="ExampleBrand",
                domain_authority=50 + i,
                spam_score=1,
                is_dofollow=True,
            )
            for i in range(10)
        ]
        req = BacklinkAuditRequest(
            domain="example.com",
            brand_names=["ExampleBrand"],
            target_keywords=["best tool"],
            backlinks=backlinks,
        )
        res = BacklinkToxicityEngine.audit_backlinks(req)
        assert res.total_backlinks_analyzed == 10
        assert res.backlink_health_score >= 80.0
        assert res.risk_level == ToxicityRiskLevel.LOW
        assert not res.exact_match_overoptimized

    def test_audit_backlinks_overoptimized_commercial(self):
        """Heavy exact-match anchor text concentration should flag over-optimization."""
        backlinks = [
            BacklinkItem(
                source_url=f"https://source-{i}.org/post",
                target_url="https://example.com/tool",
                anchor_text="best seo software",
                domain_authority=30,
                spam_score=5,
                is_dofollow=True,
            )
            for i in range(8)
        ] + [
            BacklinkItem(
                source_url="https://source-9.org/post",
                target_url="https://example.com/tool",
                anchor_text="brand",
                domain_authority=30,
                spam_score=5,
                is_dofollow=True,
            ),
            BacklinkItem(
                source_url="https://source-10.org/post",
                target_url="https://example.com/tool",
                anchor_text="click here",
                domain_authority=30,
                spam_score=5,
                is_dofollow=True,
            ),
        ]
        req = BacklinkAuditRequest(
            domain="example.com",
            brand_names=["brand"],
            target_keywords=["best seo software"],
            backlinks=backlinks,
        )
        res = BacklinkToxicityEngine.audit_backlinks(req)
        assert res.exact_match_overoptimized is True
        assert res.anchor_distribution["exact_match"] == 80.0

    def test_audit_backlinks_severe_toxic_blast(self):
        """Severe link spam with high spam score, toxic TLDs, and spam anchors should trigger SEVERE/HIGH risk."""
        backlinks = [
            BacklinkItem(
                source_url=f"https://spam-farm-{i}.xyz/link",
                target_url="https://example.com/",
                anchor_text="online casino slots",
                domain_authority=1,
                spam_score=85,
                is_dofollow=True,
            )
            for i in range(10)
        ]
        req = BacklinkAuditRequest(
            domain="example.com",
            brand_names=["brand"],
            target_keywords=["seo tool"],
            backlinks=backlinks,
        )
        res = BacklinkToxicityEngine.audit_backlinks(req)
        assert res.risk_level in [ToxicityRiskLevel.SEVERE, ToxicityRiskLevel.HIGH]
        assert res.toxic_links_count == 10
        assert len(res.disavow_candidate_domains) == 10

    def test_generate_disavow_file(self):
        """Should generate RFC-compliant Google Search Console disavow.txt."""
        req = DisavowGenerateRequest(
            domain="example.com",
            disavow_domains=["spamfarm.xyz", "badlinks.top", "www.linknetwork.biz"],
            disavow_urls=["https://hackedblog.com/pharma-page", "http://toxic.net/bad-link"],
            comments="Quarterly link audit cleanup",
        )
        res = BacklinkToxicityEngine.generate_disavow_file(req)
        assert "domain:spamfarm.xyz" in res.disavow_content
        assert "domain:badlinks.top" in res.disavow_content
        assert "domain:linknetwork.biz" in res.disavow_content
        assert "https://hackedblog.com/pharma-page" in res.disavow_content
        assert "http://toxic.net/bad-link" in res.disavow_content
        assert "# Notes: Quarterly link audit cleanup" in res.disavow_content
        assert res.domain_rules_count == 3
        assert res.url_rules_count == 2
        assert res.total_rules == 5
        assert res.filename.startswith("disavow-example-com-")

    def test_get_catalog(self):
        """Should return reference catalog with high-risk TLDs and patterns."""
        catalog = BacklinkToxicityEngine.get_catalog()
        assert ".xyz" in catalog.high_risk_tlds
        assert "casino" in catalog.toxic_anchor_patterns
        assert "branded" in catalog.recommended_anchor_ratios
        assert "severe" in catalog.health_score_bands


class TestBacklinkApiIntegration:
    """Integration tests for FastAPI /api/v1/backlinks endpoints."""

    def test_audit_route_success(self):
        """POST /api/v1/backlinks/audit should return 200 OK with full audit response."""
        payload = {
            "domain": "example.com",
            "brand_names": ["ExampleBrand"],
            "target_keywords": ["seo software", "rank tracker"],
            "backlinks": [
                {
                    "source_url": "https://tech-site.com/review",
                    "target_url": "https://example.com/features",
                    "anchor_text": "ExampleBrand software",
                    "domain_authority": 65,
                    "spam_score": 1,
                    "is_dofollow": True,
                },
                {
                    "source_url": "https://bad-farm.xyz/links",
                    "target_url": "https://example.com/pricing",
                    "anchor_text": "online casino poker",
                    "domain_authority": 3,
                    "spam_score": 90,
                    "is_dofollow": True,
                },
            ],
            "spam_score_threshold": 50,
        }
        response = client.post("/api/v1/backlinks/audit", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["domain"] == "example.com"
        assert data["total_backlinks_analyzed"] == 2
        assert data["toxic_links_count"] == 1
        assert "bad-farm.xyz" in data["disavow_candidate_domains"]
        assert len(data["recommendations"]) > 0

    def test_audit_route_empty_domain(self):
        """POST /api/v1/backlinks/audit should reject empty domain with 400."""
        payload = {"domain": "   ", "backlinks": []}
        response = client.post("/api/v1/backlinks/audit", json=payload)
        assert response.status_code == 400
        assert "Domain must not be empty" in response.json()["detail"]

    def test_generate_disavow_route_success(self):
        """POST /api/v1/backlinks/generate-disavow should return 200 OK with text content."""
        payload = {
            "domain": "example.com",
            "disavow_domains": ["spam.xyz", "toxic.top"],
            "disavow_urls": ["https://badsite.com/toxic-page"],
            "comments": "Automated audit run",
        }
        response = client.post("/api/v1/backlinks/generate-disavow", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["total_rules"] == 3
        assert "domain:spam.xyz" in data["disavow_content"]
        assert "domain:toxic.top" in data["disavow_content"]
        assert "https://badsite.com/toxic-page" in data["disavow_content"]

    def test_generate_disavow_empty_domain(self):
        """POST /api/v1/backlinks/generate-disavow should reject empty domain with 400."""
        payload = {"domain": "", "disavow_domains": ["spam.xyz"]}
        response = client.post("/api/v1/backlinks/generate-disavow", json=payload)
        assert response.status_code == 400
        assert "Target domain must not be empty" in response.json()["detail"]

    def test_generate_disavow_empty_targets(self):
        """POST /api/v1/backlinks/generate-disavow should reject empty rules with 400."""
        payload = {"domain": "example.com", "disavow_domains": [], "disavow_urls": []}
        response = client.post("/api/v1/backlinks/generate-disavow", json=payload)
        assert response.status_code == 400
        assert "At least one domain or URL must be provided" in response.json()["detail"]

    def test_catalog_route_success(self):
        """GET /api/v1/backlinks/toxic-patterns should return 200 OK with catalog."""
        response = client.get("/api/v1/backlinks/toxic-patterns")
        assert response.status_code == 200
        data = response.json()
        assert ".xyz" in data["high_risk_tlds"]
        assert "casino" in data["toxic_anchor_patterns"]

    def test_audit_route_value_error_handling(self):
        """POST /api/v1/backlinks/audit should handle ValueError with 400."""
        with patch.object(BacklinkToxicityEngine, "audit_backlinks", side_effect=ValueError("Invalid backlink format")):
            payload = {"domain": "example.com", "backlinks": []}
            response = client.post("/api/v1/backlinks/audit", json=payload)
            assert response.status_code == 400
            assert "Invalid backlink format" in response.json()["detail"]

    def test_audit_route_error_handling(self):
        """POST /api/v1/backlinks/audit should handle unexpected exceptions with 500."""
        with patch.object(BacklinkToxicityEngine, "audit_backlinks", side_effect=Exception("Database failure")):
            payload = {"domain": "example.com", "backlinks": []}
            response = client.post("/api/v1/backlinks/audit", json=payload)
            assert response.status_code == 500
            assert "Failed to audit backlink profile" in response.json()["detail"]

    def test_generate_disavow_route_value_error_handling(self):
        """POST /api/v1/backlinks/generate-disavow should handle ValueError with 400."""
        with patch.object(BacklinkToxicityEngine, "generate_disavow_file", side_effect=ValueError("Invalid domain name")):
            payload = {"domain": "example.com", "disavow_domains": ["spam.xyz"]}
            response = client.post("/api/v1/backlinks/generate-disavow", json=payload)
            assert response.status_code == 400
            assert "Invalid domain name" in response.json()["detail"]

    def test_generate_disavow_route_error_handling(self):
        """POST /api/v1/backlinks/generate-disavow should handle unexpected exceptions with 500."""
        with patch.object(BacklinkToxicityEngine, "generate_disavow_file", side_effect=Exception("File generation failure")):
            payload = {"domain": "example.com", "disavow_domains": ["spam.xyz"]}
            response = client.post("/api/v1/backlinks/generate-disavow", json=payload)
            assert response.status_code == 500
            assert "Failed to generate disavow file" in response.json()["detail"]

    def test_catalog_route_error_handling(self):
        """GET /api/v1/backlinks/toxic-patterns should handle unexpected exceptions with 500."""
        with patch.object(BacklinkToxicityEngine, "get_catalog", side_effect=Exception("Disk error")):
            response = client.get("/api/v1/backlinks/toxic-patterns")
            assert response.status_code == 500
            assert "Failed to fetch backlink pattern catalog" in response.json()["detail"]

"""Tests for Search Engine Bot Log File & Crawl Budget Intelligence Engine (TASK-091)."""

import socket
from unittest.mock import patch
from fastapi.testclient import TestClient
import pytest

from src.api.app import app
from src.api.crawler_log_engine import CrawlerLogEngine
from src.api.schemas import (
    BotCategory,
    BotVerificationRequest,
    CrawlerLogAnalyzeRequest,
    CrawlerLogEntry,
    LogFormatType,
)

client = TestClient(app)


class TestCrawlerLogEngineUnit:
    """Unit tests for CrawlerLogEngine parsing, bot identification, and crawl analysis."""

    def test_parse_log_line_combined_format(self):
        """Should parse standard Nginx/Apache Combined Log Format line."""
        line = '66.249.66.1 - - [06/Sep/2026:14:32:10 +0000] "GET /products/seo-audit HTTP/1.1" 200 4520 "https://example.com" "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)" 120.5'
        entry = CrawlerLogEngine.parse_log_line(line, format_type=LogFormatType.COMBINED)
        assert entry is not None
        assert entry.ip == "66.249.66.1"
        assert entry.timestamp == "06/Sep/2026:14:32:10 +0000"
        assert entry.method == "GET"
        assert entry.path == "/products/seo-audit"
        assert entry.status_code == 200
        assert entry.bytes_sent == 4520
        assert "Googlebot" in entry.user_agent
        assert entry.response_time_ms == 120.5

    def test_parse_log_line_common_format(self):
        """Should parse Common Log Format line with missing referer and user-agent."""
        line = '157.55.39.1 - - [06/Sep/2026:14:35:00 +0000] "GET /blog/page-2 HTTP/1.1" 404 152'
        entry = CrawlerLogEngine.parse_log_line(line, format_type=LogFormatType.COMMON)
        assert entry is not None
        assert entry.ip == "157.55.39.1"
        assert entry.path == "/blog/page-2"
        assert entry.status_code == 404
        assert entry.bytes_sent == 152
        assert entry.user_agent == "Unknown"

    def test_parse_log_line_json_format(self):
        """Should parse JSON structured log lines with alternate key conventions."""
        json_line = '{"remote_addr": "40.77.167.1", "request_method": "get", "request_uri": "/sitemap.xml", "status": "200", "body_bytes_sent": "1024", "request_time": "0.45", "http_user_agent": "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)"}'
        entry = CrawlerLogEngine.parse_log_line(json_line, format_type=LogFormatType.JSON)
        assert entry is not None
        assert entry.ip == "40.77.167.1"
        assert entry.method == "GET"
        assert entry.path == "/sitemap.xml"
        assert entry.status_code == 200
        assert entry.bytes_sent == 1024
        assert entry.response_time_ms == 450.0  # 0.45 sec converted to ms
        assert "bingbot" in entry.user_agent

    def test_parse_log_line_invalid_or_empty(self):
        """Should return None for empty or unparseable lines."""
        assert CrawlerLogEngine.parse_log_line("") is None
        assert CrawlerLogEngine.parse_log_line("   ") is None
        assert CrawlerLogEngine.parse_log_line("INVALID CORRUPT LOG LINE") is None
        assert CrawlerLogEngine.parse_log_line("{not: a valid json", format_type=LogFormatType.JSON) is None

    def test_identify_bot_search_engines(self):
        """Should recognize major web search engine spiders."""
        bots = [
            ("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", "Googlebot", BotCategory.SEARCH_ENGINE),
            ("Mozilla/5.0 (compatible; Google-InspectionTool/1.0;)", "Googlebot", BotCategory.SEARCH_ENGINE),
            ("Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)", "Bingbot", BotCategory.SEARCH_ENGINE),
            ("Mozilla/5.0 (compatible; YandexBot/3.0; +http://yandex.com/bots)", "YandexBot", BotCategory.SEARCH_ENGINE),
            ("Baiduspider+(+http://www.baidu.com/search/spider.htm)", "Baiduspider", BotCategory.SEARCH_ENGINE),
            ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Applebot/0.1", "Applebot", BotCategory.SEARCH_ENGINE),
            ("DuckDuckBot/1.0; (+http://duckduckgo.com/duckduckbot.html)", "DuckDuckBot", BotCategory.SEARCH_ENGINE),
            ("Yeti/1.1 (NHN Corp.; http://help.naver.com/robots/)", "NaverYeti", BotCategory.SEARCH_ENGINE),
            ("SeznamBot/3.2 (+http://napoveda.seznam.cz/en/seznambot-intro/)", "SeznamBot", BotCategory.SEARCH_ENGINE),
        ]
        for ua, expected_name, expected_cat in bots:
            name, cat = CrawlerLogEngine.identify_bot(ua)
            assert name == expected_name
            assert cat == expected_cat

    def test_identify_bot_ai_crawlers(self):
        """Should classify LLM training bots and conversational scrapers as AI crawlers."""
        bots = [
            ("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2; +https://openai.com/gptbot)", "GPTBot", BotCategory.AI_CRAWLER),
            ("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ChatGPT-User/1.0; +https://openai.com/bot)", "ChatGPT-User", BotCategory.AI_CRAWLER),
            ("Mozilla/5.0 (compatible; ClaudeBot/1.0; +claudebot@anthropic.com)", "ClaudeBot", BotCategory.AI_CRAWLER),
            ("Mozilla/5.0 (compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)", "PerplexityBot", BotCategory.AI_CRAWLER),
            ("Mozilla/5.0 (compatible; Applebot-Extended/0.1; +http://www.apple.com/go/applebot)", "Applebot-Extended", BotCategory.AI_CRAWLER),
            ("Bytespider; spider-feedback@bytedance.com", "Bytespider", BotCategory.AI_CRAWLER),
            ("CCBot/2.0 (https://commoncrawl.org/faq/)", "CCBot", BotCategory.AI_CRAWLER),
            ("Google-Extended (https://developers.google.com/search/docs/crawling-indexing/overview-google-crawlers)", "Google-Extended", BotCategory.AI_CRAWLER),
        ]
        for ua, expected_name, expected_cat in bots:
            name, cat = CrawlerLogEngine.identify_bot(ua)
            assert name == expected_name
            assert cat == expected_cat

    def test_identify_bot_seo_tools(self):
        """Should classify SEO auditing and backlink crawlers."""
        bots = [
            ("Mozilla/5.0 (compatible; AhrefsBot/7.0; +http://ahrefs.com/robot/)", "AhrefsBot", BotCategory.SEO_TOOL),
            ("Mozilla/5.0 (compatible; SemrushBot/7~bl; +http://www.semrush.com/bot.html)", "SemrushBot", BotCategory.SEO_TOOL),
            ("Mozilla/5.0 (compatible; DotBot/1.2; +https://opensiteexplorer.org/dotbot)", "MozDotCom", BotCategory.SEO_TOOL),
            ("Screaming Frog SEO Spider/19.0", "ScreamingFrog", BotCategory.SEO_TOOL),
        ]
        for ua, expected_name, expected_cat in bots:
            name, cat = CrawlerLogEngine.identify_bot(ua)
            assert name == expected_name
            assert cat == expected_cat

    def test_identify_bot_generic_and_unknown(self):
        """Should detect generic crawlers vs human browsers."""
        # Generic scraper
        name, cat = CrawlerLogEngine.identify_bot("Python-urllib/3.10 scraper-bot")
        assert name == "GenericCrawler"
        assert cat == BotCategory.COMMERCIAL_BOT

        # Human user agent
        name, cat = CrawlerLogEngine.identify_bot("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36")
        assert name is None
        assert cat == BotCategory.UNKNOWN

        # Empty / Unknown
        name, cat = CrawlerLogEngine.identify_bot("Unknown")
        assert name is None
        assert cat == BotCategory.UNKNOWN

    def test_verify_bot_authenticity_verified_googlebot(self):
        """Should confirm genuine Googlebot originating from Google IP."""
        resp = CrawlerLogEngine.verify_bot_authenticity(
            "66.249.66.1",
            "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        )
        assert resp.is_verified is True
        assert resp.bot_name == "Googlebot"
        assert resp.bot_category == BotCategory.SEARCH_ENGINE
        assert resp.reverse_dns_hostname is not None
        assert resp.reverse_dns_hostname.endswith(".googlebot.com")

    def test_verify_bot_authenticity_spoofed_googlebot(self):
        """Should catch spoofed bot claiming Googlebot from unverified IP."""
        resp = CrawlerLogEngine.verify_bot_authenticity(
            "192.168.1.50",
            "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        )
        assert resp.is_verified is False
        assert resp.bot_category == BotCategory.SPOOFED_BOT
        assert "Spoofed" in resp.notes

    def test_verify_bot_authenticity_unrecognized(self):
        """Should return unverified for unrecognized User-Agent."""
        resp = CrawlerLogEngine.verify_bot_authenticity("1.2.3.4", "Mozilla/5.0 Chrome/120.0")
        assert resp.is_verified is False
        assert resp.bot_name == "Unknown"
        assert resp.bot_category == BotCategory.UNKNOWN

    def test_verify_bot_authenticity_no_dns_needed(self):
        """Should handle tool bots like Screaming Frog without DNS verification."""
        resp = CrawlerLogEngine.verify_bot_authenticity("1.2.3.4", "Screaming Frog SEO Spider/19.0")
        assert resp.is_verified is True
        assert resp.bot_name == "ScreamingFrog"
        assert resp.bot_category == BotCategory.SEO_TOOL

    def test_verify_bot_authenticity_live_lookup_mocked(self):
        """Should test live reverse DNS lookup path with mock."""
        with patch("socket.gethostbyaddr", return_value=("crawl-66-249-90-5.googlebot.com", [], ["66.249.90.5"])):
            resp = CrawlerLogEngine.verify_bot_authenticity(
                "8.8.8.8",
                "Googlebot/2.1",
                execute_network_lookup=True,
            )
            assert resp.is_verified is True
            assert resp.verification_method == "reverse_dns_live"

        with patch("socket.gethostbyaddr", side_effect=socket.herror):
            resp = CrawlerLogEngine.verify_bot_authenticity(
                "8.8.8.8",
                "Googlebot/2.1",
                execute_network_lookup=True,
            )
            assert resp.is_verified is False
            assert resp.verification_method == "reverse_dns_lookup_failed"

    def test_analyze_logs_empty(self):
        """Should handle empty logs gracefully with perfect score."""
        req = CrawlerLogAnalyzeRequest(raw_logs=[])
        res = CrawlerLogEngine.analyze_logs(req)
        assert res.total_requests_analyzed == 0
        assert res.crawl_budget_health_score == 100.0
        assert "No valid log entries" in res.recommendations[0]

    def test_analyze_logs_mixed_traffic(self):
        """Should accurately profile mixed bot traffic, calculate waste ratio, and generate recommendations."""
        raw_logs = [
            # Googlebot 200 OK fast
            '66.249.66.1 - - [06/Sep/2026:12:00:00 +0000] "GET /home HTTP/1.1" 200 5000 "-" "Googlebot/2.1" 150',
            '66.249.66.2 - - [06/Sep/2026:12:01:00 +0000] "GET /about HTTP/1.1" 200 4000 "-" "Googlebot/2.1" 200',
            # Googlebot 404 Not Found (Waste)
            '66.249.66.3 - - [06/Sep/2026:12:02:00 +0000] "GET /broken-url HTTP/1.1" 404 150 "-" "Googlebot/2.1" 80',
            # Bingbot 301 Redirect (Waste)
            '40.77.167.1 - - [06/Sep/2026:12:03:00 +0000] "GET /old-page HTTP/1.1" 301 0 "-" "bingbot/2.0" 120',
            # GPTBot 200 with query parameter
            '20.171.1.1 - - [06/Sep/2026:12:04:00 +0000] "GET /search?sort=desc HTTP/1.1" 200 3000 "-" "GPTBot/1.2" 1400',  # slow > 1000ms
        ]

        req = CrawlerLogAnalyzeRequest(raw_logs=raw_logs)
        res = CrawlerLogEngine.analyze_logs(req)

        assert res.total_requests_analyzed == 5
        assert res.total_bot_requests == 5
        assert "Googlebot" in res.bot_metrics
        assert "Bingbot" in res.bot_metrics
        assert "GPTBot" in res.bot_metrics

        gb = res.bot_metrics["Googlebot"]
        assert gb.total_requests == 3
        assert gb.unique_urls == 3
        assert gb.status_distribution["2xx"] == 2
        assert gb.status_distribution["4xx"] == 1

        # Waste ratio: 2 wasted out of 5 (1 404, 1 301) = 0.40
        assert res.crawl_waste_ratio == 0.4
        # Query parameter ratio: 1 with ? out of 5 = 0.2
        assert res.query_param_url_ratio == 0.2

        # Health score < 100 due to penalties
        assert res.crawl_budget_health_score < 90.0

        # Recommendations should mention crawl waste and AI crawler
        recs_text = " ".join(res.recommendations)
        assert "Crawl waste is critical" in recs_text
        assert "AI crawlers" in recs_text

    def test_analyze_logs_with_spoofed_detection(self):
        """Should detect and count spoofed bots when verify_reverse_dns is True."""
        raw_logs = [
            '66.249.66.1 - - [06/Sep/2026:12:00:00 +0000] "GET /real HTTP/1.1" 200 1000 "-" "Googlebot/2.1" 100',
            '192.168.1.1 - - [06/Sep/2026:12:00:00 +0000] "GET /fake HTTP/1.1" 200 1000 "-" "Googlebot/2.1" 100',
        ]
        req = CrawlerLogAnalyzeRequest(raw_logs=raw_logs, verify_reverse_dns=True)
        res = CrawlerLogEngine.analyze_logs(req)

        assert res.total_bot_requests == 2
        assert res.spoofed_requests_count == 1
        assert "Spoofed-Googlebot" in res.bot_metrics
        assert any("spoofed bot requests" in r for r in res.recommendations)

    def test_parse_json_no_response_time_and_invalid(self):
        """Should handle JSON entries without response time, and corrupted values gracefully."""
        # JSON without response time
        json_line = '{"ip": "66.249.66.1", "path": "/test", "status_code": 200, "user_agent": "Googlebot/2.1"}'
        entry = CrawlerLogEngine.parse_log_line(json_line, format_type=LogFormatType.JSON)
        assert entry is not None
        assert entry.response_time_ms is None

        # Corrupted JSON value (non-int status)
        corrupted = '{"ip": "66.249.66.1", "path": "/test", "status_code": "not_an_int", "user_agent": "Googlebot/2.1"}'
        entry_bad = CrawlerLogEngine.parse_log_line(corrupted, format_type=LogFormatType.JSON)
        assert entry_bad is None

    def test_verify_bot_authenticity_bing_and_openai_ip(self):
        """Should verify Bingbot and OpenAI crawlers using simulated IP prefixes."""
        bing_res = CrawlerLogEngine.verify_bot_authenticity("40.77.167.1", "bingbot/2.0")
        assert bing_res.is_verified is True
        assert bing_res.reverse_dns_hostname.endswith(".search.msn.com")

        gpt_res = CrawlerLogEngine.verify_bot_authenticity("20.171.1.1", "GPTBot/1.2")
        assert gpt_res.is_verified is True
        assert gpt_res.reverse_dns_hostname.endswith(".openai.com")

    def test_analyze_logs_with_human_traffic_and_5xx_and_parameters(self):
        """Should skip human traffic, track 5xx errors, and flag high faceted parameter ratios."""
        raw_logs = [
            # Human traffic (ignored for bot metrics)
            '1.2.3.4 - - [06/Sep/2026:12:00:00 +0000] "GET /about HTTP/1.1" 200 4000 "-" "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0" 50',
            # Bot 500 error on parameterized URL
            '66.249.66.1 - - [06/Sep/2026:12:01:00 +0000] "GET /shop?page=1&sort=price HTTP/1.1" 500 500 "-" "Googlebot/2.1" 150',
            # Bot 200 on another parameterized URL
            '66.249.66.2 - - [06/Sep/2026:12:02:00 +0000] "GET /shop?filter=red HTTP/1.1" 200 4500 "-" "Googlebot/2.1" 120',
        ]
        req = CrawlerLogAnalyzeRequest(raw_logs=raw_logs)
        res = CrawlerLogEngine.analyze_logs(req)

        assert res.total_requests_analyzed == 3
        assert res.total_bot_requests == 2
        assert res.bot_metrics["Googlebot"].status_distribution["5xx"] == 1
        assert res.query_param_url_ratio == 1.0  # 2 out of 2 bot requests have params
        assert any("faceted parameter crawl ratio" in r for r in res.recommendations)

    def test_get_catalog(self):
        """Should return complete bots registry and recommended robots.txt rules."""
        catalog = CrawlerLogEngine.get_catalog()
        assert "Googlebot" in catalog.recognized_bots
        assert "GPTBot" in catalog.recognized_bots
        assert "search_engines" in catalog.recommended_robots_txt_rules
        assert "ai_crawlers_block" in catalog.recommended_robots_txt_rules


class TestCrawlerLogApiIntegration:
    """Integration tests for FastAPI /api/v1/crawler-logs endpoints."""

    def test_analyze_route_success(self):
        """POST /api/v1/crawler-logs/analyze should return 200 OK with valid metrics."""
        payload = {
            "raw_logs": [
                '66.249.66.1 - - [06/Sep/2026:14:00:00 +0000] "GET /seo/guide HTTP/1.1" 200 5000 "-" "Googlebot/2.1" 120.0',
            ],
            "format": "combined",
            "verify_reverse_dns": False,
        }
        response = client.post("/api/v1/crawler-logs/analyze", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["total_requests_analyzed"] == 1
        assert data["total_bot_requests"] == 1
        assert "Googlebot" in data["bot_metrics"]
        assert data["crawl_budget_health_score"] == 100.0

    def test_analyze_route_with_structured_entries(self):
        """POST /api/v1/crawler-logs/analyze should accept structured CrawlerLogEntry objects."""
        payload = {
            "entries": [
                {
                    "ip": "40.77.167.1",
                    "path": "/products/widget",
                    "status_code": 200,
                    "user_agent": "bingbot/2.0",
                    "response_time_ms": 350.0,
                    "bytes_sent": 2048,
                }
            ]
        }
        response = client.post("/api/v1/crawler-logs/analyze", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["total_requests_analyzed"] == 1
        assert "Bingbot" in data["bot_metrics"]

    def test_analyze_route_empty_request_validation(self):
        """POST /api/v1/crawler-logs/analyze should reject requests with neither raw_logs nor entries."""
        payload = {}
        response = client.post("/api/v1/crawler-logs/analyze", json=payload)
        assert response.status_code == 400
        assert "At least one of 'raw_logs' or 'entries' must be provided" in response.json()["detail"]

    def test_verify_ip_route_verified(self):
        """POST /api/v1/crawler-logs/verify-ip should confirm authentic Googlebot."""
        payload = {
            "ip": "66.249.66.1",
            "user_agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        }
        response = client.post("/api/v1/crawler-logs/verify-ip", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["is_verified"] is True
        assert data["bot_name"] == "Googlebot"
        assert data["bot_category"] == "search_engine"

    def test_verify_ip_route_spoofed(self):
        """POST /api/v1/crawler-logs/verify-ip should catch spoofed bot."""
        payload = {
            "ip": "10.0.0.1",
            "user_agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        }
        response = client.post("/api/v1/crawler-logs/verify-ip", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["is_verified"] is False
        assert data["bot_category"] == "spoofed_bot"

    def test_verify_ip_route_empty_fields(self):
        """POST /api/v1/crawler-logs/verify-ip should return 400 on empty fields."""
        payload = {"ip": "   ", "user_agent": ""}
        response = client.post("/api/v1/crawler-logs/verify-ip", json=payload)
        assert response.status_code == 400
        assert "Both 'ip' and 'user_agent' are required" in response.json()["detail"]

    def test_bots_catalog_route_success(self):
        """GET /api/v1/crawler-logs/bots should return recognized crawlers and rules."""
        response = client.get("/api/v1/crawler-logs/bots")
        assert response.status_code == 200
        data = response.json()
        assert "recognized_bots" in data
        assert "recommended_robots_txt_rules" in data
        assert "Googlebot" in data["recognized_bots"]

    def test_analyze_route_value_error_handling(self):
        """POST /api/v1/crawler-logs/analyze should handle ValueError with 400."""
        with patch.object(CrawlerLogEngine, "analyze_logs", side_effect=ValueError("Invalid date format in logs")):
            payload = {"raw_logs": ["invalid line"]}
            response = client.post("/api/v1/crawler-logs/analyze", json=payload)
            assert response.status_code == 400
            assert "Invalid date format in logs" in response.json()["detail"]

    def test_analyze_route_error_handling(self):
        """POST /api/v1/crawler-logs/analyze should handle unexpected exceptions with 500."""
        with patch.object(CrawlerLogEngine, "analyze_logs", side_effect=Exception("Database connection error")):
            payload = {"raw_logs": ["invalid line"]}
            response = client.post("/api/v1/crawler-logs/analyze", json=payload)
            assert response.status_code == 500
            assert "Failed to analyze crawler logs" in response.json()["detail"]

    def test_verify_ip_route_value_error_handling(self):
        """POST /api/v1/crawler-logs/verify-ip should handle ValueError with 400."""
        with patch.object(CrawlerLogEngine, "verify_bot_authenticity", side_effect=ValueError("Malformed IP address")):
            payload = {"ip": "999.999.999.999", "user_agent": "bot"}
            response = client.post("/api/v1/crawler-logs/verify-ip", json=payload)
            assert response.status_code == 400
            assert "Malformed IP address" in response.json()["detail"]

    def test_verify_ip_route_error_handling(self):
        """POST /api/v1/crawler-logs/verify-ip should handle unexpected exceptions with 500."""
        with patch.object(CrawlerLogEngine, "verify_bot_authenticity", side_effect=Exception("Socket lookup error")):
            payload = {"ip": "1.2.3.4", "user_agent": "bot"}
            response = client.post("/api/v1/crawler-logs/verify-ip", json=payload)
            assert response.status_code == 500
            assert "Failed to verify bot IP" in response.json()["detail"]

    def test_catalog_route_error_handling(self):
        """GET /api/v1/crawler-logs/bots should handle unexpected exceptions with 500."""
        with patch.object(CrawlerLogEngine, "get_catalog", side_effect=Exception("Disk read error")):
            response = client.get("/api/v1/crawler-logs/bots")
            assert response.status_code == 500
            assert "Failed to fetch crawler catalog" in response.json()["detail"]

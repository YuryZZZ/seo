"""Regression tests for the independent review findings. Offline."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import tempfile
import unittest

from search_silo import ai_visibility, export_brief, http, page_audit, report_html, site_audit
from search_silo.errors import ProviderError
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.providers.ai_answers import PerplexitySonar
from search_silo.providers.serp import SerpApi
from search_silo.providers.serp_features import SerpApiFeatures
from search_silo.store import Store

ENV = ["SERPAPI_KEY", "PERPLEXITY_API_KEY", "SEARCH_SILO_API_TOKEN"]


class Base(unittest.TestCase):
    def setUp(self):
        self.saved_env = {k: os.environ.pop(k, None) for k in ENV}
        self.hooks = (http.TRANSPORT, http.SLEEP, page_audit.FETCH, page_audit.RESOLVE,
                      page_audit.allowed_by_robots, page_audit._default_fetch, site_audit.SLEEP)
        http.SLEEP = lambda s: None
        site_audit.SLEEP = lambda s: None
        page_audit._robots.clear()
        self.tmp = tempfile.mkdtemp()
        self.calls = []

    def tearDown(self):
        (http.TRANSPORT, http.SLEEP, page_audit.FETCH, page_audit.RESOLVE,
         page_audit.allowed_by_robots, page_audit._default_fetch, site_audit.SLEEP) = self.hooks
        page_audit._robots.clear()
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def transport(self, status, payload):
        def t(method, url, headers, body, timeout):
            self.calls.append((method, url))
            return status, json.dumps(payload).encode()
        http.TRANSPORT = t


class TestUrlSafety(Base):
    def test_non_http_schemes_rejected(self):
        for url in ["file:///etc/passwd", "ftp://example.com/x", "gopher://example.com", "//no-scheme"]:
            with self.assertRaises(page_audit.UnsafeUrl):
                page_audit.validate_public_url(url)

    def test_private_and_metadata_addresses_rejected(self):
        for addr in ["127.0.0.1", "10.1.2.3", "172.16.5.5", "192.168.1.10", "169.254.169.254", "::1", "0.0.0.0", "fd00::1"]:
            page_audit.RESOLVE = lambda host, port, a=addr: [a]
            with self.assertRaises(page_audit.UnsafeUrl, msg=addr):
                page_audit.validate_public_url("http://looks-public.example/")

    def test_public_address_allowed_and_any_private_record_blocks(self):
        page_audit.RESOLVE = lambda host, port: ["93.184.216.34"]
        page_audit.validate_public_url("https://example.com/")
        page_audit.RESOLVE = lambda host, port: ["93.184.216.34", "10.0.0.1"]
        with self.assertRaises(page_audit.UnsafeUrl):
            page_audit.validate_public_url("https://example.com/")

    def test_redirect_hops_are_validated(self):
        page_audit.RESOLVE = lambda host, port: ["169.254.169.254"]
        with self.assertRaises(page_audit.UnsafeUrl):
            page_audit._CheckedRedirect().redirect_request(None, None, 302, "Found", {}, "http://metadata.example/latest")

    def test_audit_reports_unsafe_url_instead_of_fetching(self):
        page_audit.RESOLVE = lambda host, port: ["127.0.0.1"]
        out = page_audit.audit_url("http://internal.example/admin")
        self.assertEqual(out["status"], "blocked_unsafe_url")
        self.assertNotIn("title", out)

    def test_unreachable_robots_means_do_not_fetch(self):
        def boom(url, timeout=20.0):
            raise OSError("connection timed out")
        page_audit._default_fetch = boom
        self.assertFalse(page_audit.allowed_by_robots("https://slow.example/page"))
        page_audit._robots.clear()
        page_audit._default_fetch = lambda url, timeout=20.0: (503, "", url)
        self.assertFalse(page_audit.allowed_by_robots("https://slow.example/page"))
        page_audit._robots.clear()
        page_audit._default_fetch = lambda url, timeout=20.0: (404, "", url)
        self.assertTrue(page_audit.allowed_by_robots("https://slow.example/page"))

    def test_x_robots_tag_header_counts_as_noindex(self):
        page_audit.allowed_by_robots = lambda url: True

        def fetch(url):
            page_audit.X_ROBOTS[url] = "noindex, nosnippet"
            return 200, "<html><head><title>T</title></head><body><h1>T</h1><p>" + "w " * 400 + "</p></body></html>", url
        page_audit.FETCH = fetch
        checks = {c["check"]: c["passed"] for c in ai_visibility.ai_readiness("https://example.com/p")["checks"]}
        self.assertFalse(checks["indexable"])
        self.assertFalse(checks["snippets_allowed"])

    def test_sitemap_on_another_host_is_never_fetched(self):
        fetched = []

        def fetch(url):
            fetched.append(url)
            if url.endswith("/robots.txt"):
                return 200, "Sitemap: http://169.254.169.254/latest/meta-data/\nSitemap: https://example.com/sitemap.xml\n", url
            if url == "https://example.com/sitemap.xml":
                return 200, ('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                             '<sitemap><loc>https://evil.example/s.xml</loc></sitemap>'
                             '<sitemap><loc>https://example.com/pages.xml</loc></sitemap></sitemapindex>'), url
            if url == "https://example.com/pages.xml":
                return 200, '<urlset><url><loc>https://example.com/a</loc></url></urlset>', url
            return 404, "", url
        page_audit.FETCH = fetch
        out = site_audit.discover_urls("example.com")
        self.assertEqual(out["urls"], ["https://example.com/a"])
        self.assertFalse(any("169.254" in u or "evil.example" in u for u in fetched))
        self.assertEqual(len(out["errors"]), 2, out["errors"])
        self.assertTrue(
            any("169.254.169.254" in e and "invalid or unsafe sitemap URL skipped" in e for e in out["errors"]),
            out["errors"],
        )
        self.assertTrue(
            any("evil.example" in e and "sitemap on another host skipped" in e for e in out["errors"]),
            out["errors"],
        )


class TestHttpHardening(Base):
    def test_redaction(self):
        text = http.redact("GET https://x.example/a?api_key=SECRET123&q=1 apikey=ABCDEF key=ZZZ9 "
                           "Authorization: Bearer abcdefghijklmnop sk-proj-abcdefgh12345678")
        for secret in ["SECRET123", "ABCDEF", "ZZZ9", "abcdefghijklmnop", "abcdefgh12345678"]:
            self.assertNotIn(secret, text)
        self.assertIn("q=1", text)

    def test_error_body_is_redacted(self):
        self.transport(401, {"error": "Incorrect API key provided: sk-live-abcdefgh12345678"})
        with self.assertRaises(ProviderError) as ctx:
            http.request_json("p", "GET", "https://x.example/a")
        self.assertNotIn("abcdefgh12345678", str(ctx.exception))

    def test_transport_exception_never_leaks_url(self):
        def t(method, url, headers, body, timeout):
            raise ValueError(f"bad url {url}")
        http.TRANSPORT = t
        with self.assertRaises(ProviderError) as ctx:
            http.request_json("p", "GET", "https://x.example/a", params={"key": "TOPSECRET"})
        self.assertNotIn("TOPSECRET", str(ctx.exception))

    def test_post_not_retried_on_5xx_but_get_is(self):
        self.transport(503, {})
        with self.assertRaises(ProviderError):
            http.request_json("p", "POST", "https://x.example/a", json_body={"a": 1})
        self.assertEqual(len(self.calls), 1)
        self.calls.clear()
        with self.assertRaises(ProviderError):
            http.request_json("p", "GET", "https://x.example/a")
        self.assertEqual(len(self.calls), 3)

    def test_post_is_retried_on_429(self):
        self.transport(429, {})
        with self.assertRaises(ProviderError):
            http.request_json("p", "POST", "https://x.example/a", json_body={})
        self.assertEqual(len(self.calls), 3)

    def test_api_calls_do_not_follow_redirects(self):
        self.assertIsNone(http._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://other.example/"))


class TestDataCorrectness(Base):
    def test_overlapping_search_console_windows_are_not_summed(self):
        store = Store(os.path.join(self.tmp, "a.db"))
        store.save_serp(SerpResponse("google", "serper", "kw", items=[SerpItem(1, "t", "https://example.com/p")]), "gb")
        row = [MetricRow({"query": "kw", "page": "https://example.com/p"}, 100, 1000, 0.1, 4.0)]
        store.save_owned("sc-domain:example.com", "gsc", row, "2026-09-01", "2026-11-29")
        store.save_owned("sc-domain:example.com", "gsc", row, "2026-09-02", "2026-11-30")
        brief = export_brief.keyword_brief(store, "kw", "example.com")
        self.assertEqual(brief["own"]["search_console"]["clicks"], 100)

    def test_report_matches_site_by_exact_host(self):
        store = Store(os.path.join(self.tmp, "b.db"))
        store.save_owned("sc-domain:myexample.com", "gsc", [MetricRow({"query": "q"}, 999, 9999, 0.1, 2.0)], "2026-11-01", "2026-11-30")
        self.assertIsNone(report_html._latest_window(store, "example.com", "gsc"))
        store.save_owned("https://www.example.com/", "gsc", [MetricRow({"query": "q"}, 5, 50, 0.1, 2.0)], "2026-11-01", "2026-11-30")
        self.assertEqual(report_html._latest_window(store, "example.com", "gsc")["site"], "https://www.example.com/")

    def test_ai_overview_token_without_content_is_not_present(self):
        os.environ["SERPAPI_KEY"] = "k"

        def t(method, url, headers, body, timeout):
            self.calls.append(url)
            if "google_ai_overview" in url:
                return 200, b"{}"
            return 200, json.dumps({"ai_overview": {"page_token": "tok"}, "organic_results": []}).encode()
        http.TRANSPORT = t
        f = SerpApiFeatures().features("kw", own_domain="example.com")
        self.assertFalse(f["ai_overview"]["present"])
        self.assertTrue(f["ai_overview"]["needed_second_request"])
        self.assertEqual(len(self.calls), 2)

    def test_serpapi_error_payload_is_an_error_not_empty_results(self):
        os.environ["SERPAPI_KEY"] = "k"
        self.transport(200, {"error": "Invalid API key. Your API key should be here: https://serpapi.com/manage-api-key"})
        with self.assertRaises(ProviderError):
            SerpApi().search("kw", "bing")
        self.transport(200, {"error": "Google hasn't returned any results for this query."})
        self.assertEqual(SerpApi().search("kw", "google").items, [])

    def test_perplexity_null_content(self):
        os.environ["PERPLEXITY_API_KEY"] = "p"
        self.transport(200, {"choices": [{"message": {"content": None}}], "citations": []})
        self.assertEqual(PerplexitySonar().ask("q"), {"answer": "", "citations": []})


class TestApiAuth(Base):
    def test_api_requires_token(self):
        try:
            import httpx  # noqa: F401 - required by fastapi.testclient.TestClient
            from fastapi.testclient import TestClient
        except ImportError as exc:
            if (getattr(exc, "name", "") or "").split(".")[0] not in ("fastapi", "httpx", "starlette"):
                raise
            self.skipTest(f"fastapi/httpx not installed: {exc}")
        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmp, "api.db")
        self.addCleanup(os.environ.pop, "SEARCH_SILO_DB", None)
        from search_silo.api import app
        c = TestClient(app)
        self.assertEqual(c.get("/health").status_code, 200)
        self.assertEqual(c.get("/providers").status_code, 503)          # no token configured: disabled
        os.environ["SEARCH_SILO_API_TOKEN"] = "s3cret"
        self.assertEqual(c.get("/providers").status_code, 401)
        self.assertEqual(c.get("/providers", headers={"Authorization": "Bearer wrong"}).status_code, 401)
        ok = {"Authorization": "Bearer s3cret"}
        self.assertEqual(c.get("/providers", headers=ok).status_code, 200)
        self.assertEqual(c.get("/audit", params={"url": "https://example.com"}).status_code, 401)
        too_many = {"own_domain": "example.com", "keywords": ["k"] * 201}
        self.assertEqual(c.post("/research", json=too_many, headers=ok).status_code, 422)
        self.assertEqual(c.post("/research", json={"own_domain": "e.com", "keywords": ["k"], "top_n": 500}, headers=ok).status_code, 422)


if __name__ == "__main__":
    unittest.main()

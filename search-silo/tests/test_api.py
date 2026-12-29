"""HTTP API tests. Offline: every upstream call goes through a faked hook, and every database
and briefs folder lives in a temp dir that is removed afterwards."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import shutil
import sqlite3
import tempfile
import unittest

try:
    from fastapi.testclient import TestClient
    from search_silo import api as api_module
except ImportError as exc:  # fastapi / httpx not installed: skip the module cleanly
    raise unittest.SkipTest(f"fastapi not installed: {exc}")

from search_silo import competitors, http, page_audit, site_audit
from search_silo.providers import gsc as gsc_mod

TOKEN = "test-token-abc123"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
OWN = "acme.example.com"
OTHER = "beta.example.org"
SITE = "https://acme.example.com/"

PROVIDER_KEYS = ["SERPER_API_KEY", "SERPAPI_KEY", "BRAVE_SEARCH_API_KEY", "BING_WEBMASTER_API_KEY",
                 "GOOGLE_API_KEY", "INDEXNOW_KEY", "OPEN_PAGERANK_API_KEY", "PERPLEXITY_API_KEY",
                 "OPENAI_API_KEY", "GEMINI_API_KEY", "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD",
                 "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID"]
ENV_KEYS = PROVIDER_KEYS + ["SEARCH_SILO_DB", "SEARCH_SILO_API_TOKEN", "SEARCH_SILO_BRIEFS_DIR"]

PAGE = """<html><head><title>Loft Conversions London | Acme</title>
<meta name="description" content="Loft conversion specialists."></head>
<body><h1>Loft conversions</h1><h2>Cost</h2><p>one two three four five six</p>
<a href="/contact">c</a></body></html>"""

SERPER_RESULTS = {"organic": [
    {"position": 1, "title": "Loft Conversions London", "link": "https://rival.example.net/loft", "snippet": "Rival"},
    {"position": 2, "title": "Acme loft", "link": "https://acme.example.com/loft", "snippet": "Acme"},
]}


class Upstream:
    """Fake HTTP transport: the first route whose needle appears in the URL answers."""

    def __init__(self):
        self.routes = []
        self.calls = []

    def add(self, needle, status, payload):
        self.routes.append((needle, status, payload))

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url))
        for needle, status, payload in self.routes:
            if needle in url:
                raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                return status, raw
        return 404, b"{}"


def _rows(path, table):
    con = sqlite3.connect(path)
    try:
        return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        con.close()


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmp, "silo.db")
        os.environ["SEARCH_SILO_API_TOKEN"] = TOKEN
        os.environ["SEARCH_SILO_BRIEFS_DIR"] = os.path.join(self.tmp, "briefs")
        self.upstream = Upstream()
        self.hooks = (http.TRANSPORT, http.SLEEP, page_audit.FETCH, page_audit.allowed_by_robots,
                      competitors.SLEEP, site_audit.SLEEP, gsc_mod.google_access_token)
        http.TRANSPORT = self.upstream
        http.SLEEP = competitors.SLEEP = site_audit.SLEEP = lambda s: None
        page_audit.FETCH = lambda url: (200, PAGE, url)
        page_audit.allowed_by_robots = lambda url: True
        gsc_mod.google_access_token = lambda scopes: "test-token"
        self.client = TestClient(api_module.app)

    def tearDown(self):
        (http.TRANSPORT, http.SLEEP, page_audit.FETCH, page_audit.allowed_by_robots,
         competitors.SLEEP, site_audit.SLEEP, gsc_mod.google_access_token) = self.hooks
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def db(self, domain):
        return os.path.join(self.tmp, f"silo.{domain}.db")


class TestAuth(ApiTestCase):
    def test_every_new_and_existing_data_route_needs_the_token(self):
        cases = [
            ("get", "/site-audit", {"params": {"site": OWN}}),
            ("post", "/import/gsc", {"json": {"own_domain": OWN, "site": SITE}}),
            ("post", "/import/bing", {"json": {"own_domain": OWN, "site": SITE}}),
            ("post", "/volumes", {"json": {"own_domain": OWN}}),
            ("post", "/serp-features", {"json": {"own_domain": OWN}}),
            ("post", "/backlinks", {"json": {"own_domain": OWN}}),
            ("get", "/trends", {"params": {"own_domain": OWN}}),
            ("get", "/report.html", {"params": {"own_domain": OWN}}),
            ("post", "/briefs", {"json": {"own_domain": OWN}}),
            ("get", "/brief", {"params": {"own_domain": OWN, "keyword": "loft"}}),
            ("post", "/research", {"json": {"own_domain": OWN, "keywords": ["loft"]}}),
            ("get", "/report", {"params": {"own_domain": OWN}}),
            ("post", "/ai/citations", {"json": {"own_domain": OWN, "queries": ["loft"]}}),
            ("get", "/ai/report", {"params": {"own_domain": OWN}}),
            ("get", "/serp", {"params": {"q": "loft"}}),
        ]
        for method, path, kwargs in cases:
            with self.subTest(method=method, path=path):
                self.assertEqual(getattr(self.client, method)(path, **kwargs).status_code, 401)
                wrong = {"Authorization": "Bearer not-the-token"}
                self.assertEqual(getattr(self.client, method)(path, headers=wrong, **kwargs).status_code, 401)
        self.assertEqual(self.upstream.calls, [])
        self.assertEqual(os.listdir(self.tmp), [])

    def test_health_is_open_and_touches_no_database(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})
        self.assertEqual(os.listdir(self.tmp), [])


class TestPerSiteDatabases(ApiTestCase):
    def test_two_sites_write_two_database_files(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key"
        self.upstream.add("serper.dev", 200, SERPER_RESULTS)
        r = self.client.post("/research", headers=AUTH,
                             json={"own_domain": OWN, "keywords": ["loft conversion london"], "engines": ["google"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.client.get("/report", params={"own_domain": OTHER}, headers=AUTH).status_code, 200)

        self.assertTrue(os.path.exists(self.db(OWN)))
        self.assertTrue(os.path.exists(self.db(OTHER)))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "silo.db")))
        self.assertGreater(_rows(self.db(OWN), "serp_snapshots"), 0)
        self.assertEqual(_rows(self.db(OTHER), "serp_snapshots"), 0)

    def test_serp_save_writes_into_the_named_site_only(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key"
        self.upstream.add("serper.dev", 200, SERPER_RESULTS)
        r = self.client.get("/serp", headers=AUTH,
                            params={"q": "loft conversion", "engines": "google", "save": "true", "own_domain": OWN})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(_rows(self.db(OWN), "serp_snapshots"), 1)
        self.assertFalse(os.path.exists(self.db(OTHER)))

    def test_serp_save_without_own_domain_is_422(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key"
        r = self.client.get("/serp", headers=AUTH, params={"q": "loft", "engines": "google", "save": "true"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.upstream.calls, [])

    def test_site_audit_save_without_own_domain_is_422(self):
        r = self.client.get("/site-audit", headers=AUTH, params={"site": OWN, "save": "true"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.upstream.calls, [])


class TestValidation(ApiTestCase):
    def test_invalid_own_domain_is_422(self):
        bad = ["../x", "a/b", "", ".hidden.com", "-x.com", "a..b.com", "x" * 254 + ".com",
               "https://acme.example.com", "acme example.com"]
        for value in bad:
            with self.subTest(value=value):
                self.assertEqual(self.client.get("/report", params={"own_domain": value}, headers=AUTH).status_code, 422)
                r = self.client.post("/research", headers=AUTH, json={"own_domain": value, "keywords": ["k"]})
                self.assertEqual(r.status_code, 422)
        self.assertEqual(self.upstream.calls, [])
        self.assertEqual(os.listdir(self.tmp), [])

    def test_bounds_are_422_before_any_spend(self):
        D, S = OWN, SITE
        cases = [
            ("post", "/research", {"json": {"own_domain": D, "keywords": ["k"] * 201}}),
            ("post", "/research", {"json": {"own_domain": D, "keywords": ["k"], "top_n": 500}}),
            ("post", "/volumes", {"json": {"own_domain": D, "keywords": ["k"] * 201}}),
            ("post", "/volumes", {"json": {"own_domain": D, "keywords": ["k" * 201]}}),
            ("post", "/serp-features", {"json": {"own_domain": D, "keywords": ["k"] * 201}}),
            ("post", "/ai/citations", {"json": {"own_domain": D, "queries": ["k"] * 201}}),
            ("get", "/brief", {"params": {"own_domain": D, "keyword": "k" * 201}}),
            ("post", "/backlinks", {"json": {"own_domain": D, "top": 500}}),
            ("post", "/briefs", {"json": {"own_domain": D, "top_n": 0}}),
            ("get", "/trends", {"params": {"own_domain": D, "top_n": 500}}),
            ("get", "/report", {"params": {"own_domain": D, "top_n": 500}}),
            ("get", "/site-audit", {"params": {"site": D, "limit": 0}}),
            ("get", "/site-audit", {"params": {"site": D, "limit": 1001}}),
            ("post", "/import/gsc", {"json": {"own_domain": D, "site": S, "days": 481}}),
            ("post", "/import/gsc", {"json": {"own_domain": D, "site": S, "days": 0}}),
            ("get", "/serp", {"params": {"q": "x", "engines": ",".join(["google"] * 9)}}),
        ]
        for method, path, kwargs in cases:
            with self.subTest(method=method, path=path, kwargs=kwargs):
                self.assertEqual(getattr(self.client, method)(path, headers=AUTH, **kwargs).status_code, 422)
        self.assertEqual(self.upstream.calls, [])
        self.assertEqual(os.listdir(self.tmp), [])


class TestErrorMapping(ApiTestCase):
    def test_not_configured_maps_to_503(self):
        r = self.client.post("/backlinks", headers=AUTH, json={"own_domain": OWN, "top": 5})
        self.assertEqual(r.status_code, 503)
        body = r.json()
        self.assertEqual(body["status"], "not_configured")
        self.assertIn("DATAFORSEO_LOGIN", body["detail"])
        self.assertNotIn(TOKEN, r.text)

    def test_upstream_http_500_maps_to_502_without_leaking_the_key(self):
        secret = "bing-secret-key-987"
        os.environ["BING_WEBMASTER_API_KEY"] = secret
        self.upstream.add("bing", 500, b"upstream exploded")
        r = self.client.post("/import/bing", headers=AUTH, json={"own_domain": OWN, "site": SITE})
        self.assertEqual(r.status_code, 502, r.text)
        self.assertEqual(r.json()["status"], "error")
        self.assertNotIn(secret, r.text)
        self.assertNotIn(TOKEN, r.text)


class TestSiteWorkflow(ApiTestCase):
    def test_research_then_reports_and_briefs_for_one_domain(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key"
        self.upstream.add("serper.dev", 200, SERPER_RESULTS)
        r = self.client.post("/research", headers=AUTH, json={
            "own_domain": OWN, "keywords": ["loft conversion london"], "engines": ["google"], "top_n": 5})
        self.assertEqual(r.status_code, 200, r.text)

        r = self.client.get("/report", headers=AUTH, params={"own_domain": OWN})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("leaderboard", r.json())

        r = self.client.get("/trends", headers=AUTH, params={"own_domain": OWN, "top_n": 5})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["own_domain"], OWN)

        r = self.client.get("/report.html", headers=AUTH, params={"own_domain": OWN, "top_n": 5})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.headers["content-type"].startswith("text/html"))
        self.assertIn(OWN, r.text)

        r = self.client.get("/brief", headers=AUTH, params={"own_domain": OWN, "keyword": "loft conversion london"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsInstance(r.json(), dict)

        r = self.client.post("/briefs", headers=AUTH, json={"own_domain": OWN, "top_n": 5})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertGreaterEqual(r.json()["briefs"], 1)
        briefs_dir = os.path.join(self.tmp, "briefs", OWN)
        self.assertTrue(os.path.exists(os.path.join(briefs_dir, "index.json")))

    def test_providers_without_credentials_report_not_configured_not_data(self):
        r = self.client.post("/volumes", headers=AUTH, json={"own_domain": OWN, "keywords": ["loft"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "not_configured")
        r = self.client.post("/serp-features", headers=AUTH, json={"own_domain": OWN, "keywords": ["loft"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "not_configured")
        self.assertEqual(self.upstream.calls, [])

    def test_site_audit_drops_per_page_results(self):
        r = self.client.get("/site-audit", headers=AUTH, params={"site": OWN, "limit": 5})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("results", r.json())


if __name__ == "__main__":
    unittest.main()

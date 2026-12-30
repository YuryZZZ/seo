"""Offline FastAPI TestClient coverage for uncovered routes in search_silo/api.py."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import base64
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

try:
    from fastapi.testclient import TestClient
    from search_silo import api as api_module
except ImportError as exc:  # pragma: no cover
    raise unittest.SkipTest(f"fastapi not installed: {exc}")

from search_silo import (
    cloud_vault,
    fastapi_llm,
    http,
    jobs,
    page_audit,
    web_auth,
)
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store

TOKEN = "hydrogen-api-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}

ENV_KEYS = [
    "SEARCH_SILO_DB",
    "SEARCH_SILO_API_TOKEN",
    "SEARCH_SILO_BRIEFS_DIR",
    "SEARCH_SILO_ENV",
    "SESSION_SECRET_KEY",
    "OAUTH_STATE_SIGNING_KEY",
    "VAULT_ENCRYPTION_KEY",
    "VAULT_ENCRYPTION_KEY_PREV",
    "VAULT_PREVIOUS_ENCRYPTION_KEY",
    "SEARCH_SILO_ALLOW_INSECURE_DEV_KEY",
    "ALLOWED_GOOGLE_EMAILS",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "BING_CLIENT_ID",
    "BING_CLIENT_SECRET",
    "MS_CLIENT_ID",
    "MS_CLIENT_SECRET",
    "OAUTH_BROKER_URL",
    "OAUTH_BROKER_BASE_URL",
    "PUBLIC_BASE_URL",
    "TRUST_PROXY_HEADERS",
    "ALLOWED_PUBLIC_HOSTS",
    "K_SERVICE",
    "CLOUD_RUN_JOB",
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "VERTEX_PROJECT",
    "VERTEX_LOCATION",
    "GEMINI_SEARCH_MODEL",
    "GEMINI_API_KEY",
    "STATELESS_LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_API_KEY",
    "LANGFLOW_URL",
    "LANGFLOW_API_KEY",
    "DEFAULT_LANGFLOW_FLOW_ID",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "BRAVE_SEARCH_API_KEY",
    "BING_WEBMASTER_API_KEY",
    "GOOGLE_API_KEY",
    "INDEXNOW_KEY",
    "OPEN_PAGERANK_API_KEY",
    "PERPLEXITY_API_KEY",
    "OPENAI_API_KEY",
    "DATAFORSEO_LOGIN",
    "DATAFORSEO_PASSWORD",
    "GOOGLE_ADS_DEVELOPER_TOKEN",
    "GOOGLE_ADS_CUSTOMER_ID",
    "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
]

RICH_HTML = """<!doctype html>
<html>
<head>
  <title>Roofing Guide | Acme</title>
  <meta name="description" content="Complete roofing cost and timeline guide.">
  <link rel="canonical" href="https://acme.example/roofing">
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "Organization",
    "name": "Acme Roofing",
    "url": "https://acme.example",
    "sameAs": ["https://www.linkedin.com/company/acme-roofing"],
    "author": {"@type": "Person", "name": "Jane Doe"},
    "dateModified": "2026-11-10"
  }
  </script>
</head>
<body>
  <h1>Roofing Guide</h1>
  <h2>Costs</h2><p>Average UK roof replacement costs £6,500 in 2026 and takes 5 days. </p>
  <h2>Materials</h2><p>Slate tiles last 80 years compared to 40 years for concrete tiles. </p>
  <h2>Checklist</h2><p>Inspect rafters, felt, battens, flashing, and ridge ventilation. </p>
  <p>""" + ("detailed guidance " * 180) + """</p>
</body>
</html>"""


class _FakeBytesResp:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ApiRoutesTestBase(unittest.TestCase):
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(api_module.app)

    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        self.hooks = (
            http.TRANSPORT,
            http.SLEEP,
            page_audit.FETCH,
            page_audit.RESOLVE,
            page_audit.allowed_by_robots,
            page_audit._default_fetch,
        )
        http.SLEEP = lambda s: None
        page_audit._robots.clear()
        page_audit.X_ROBOTS.clear()
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        self.client.cookies.clear()

        self.db_path = os.path.join(self.tmp, "silo.db")
        os.environ["SEARCH_SILO_DB"] = self.db_path
        os.environ["SEARCH_SILO_API_TOKEN"] = TOKEN
        os.environ["SESSION_SECRET_KEY"] = "hydrogen-session-secret"
        os.environ["VAULT_ENCRYPTION_KEY"] = "hydrogen-vault-secret"

    def tearDown(self) -> None:
        (
            http.TRANSPORT,
            http.SLEEP,
            page_audit.FETCH,
            page_audit.RESOLVE,
            page_audit.allowed_by_robots,
            page_audit._default_fetch,
        ) = self.hooks
        page_audit._robots.clear()
        page_audit.X_ROBOTS.clear()
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        self.client.cookies.clear()
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestPublicAndAuditRoutes(ApiRoutesTestBase):
    def test_providers_status_shape_and_redaction(self):
        os.environ["SERPER_API_KEY"] = "super-secret-serper-val"
        r = self.client.get("/providers", headers=AUTH)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertIn("providers", body)
        self.assertIn("engine_coverage", body)
        self.assertIn("unavailable", body)
        self.assertTrue(body["engine_coverage"]["google"])
        serper = next(p for p in body["providers"] if p["name"] == "serper")
        self.assertTrue(serper["configured"])
        self.assertEqual(serper["missing"], [])
        self.assertNotIn("super-secret-serper-val", r.text)
        self.assertNotIn(TOKEN, r.text)

    def test_audit_happy_path_robots_block_http_error_and_validation(self):
        self.assertEqual(self.client.get("/audit", params={"url": "https://acme.example/p"}).status_code, 401)
        self.assertEqual(self.client.get("/audit", headers=AUTH).status_code, 422)
        self.assertEqual(
            self.client.get("/audit", headers=AUTH, params={"url": "https://acme.example/" + "a" * 2040}).status_code,
            422,
        )

        page_audit.allowed_by_robots = lambda url: True

        def fetch_ok(url: str):
            page_audit.X_ROBOTS[url] = "index, follow"
            return 200, RICH_HTML, url

        page_audit.FETCH = fetch_ok
        r_ok = self.client.get("/audit", headers=AUTH, params={"url": "https://acme.example/roofing"})
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        data = r_ok.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["title"], "Roofing Guide | Acme")
        self.assertEqual(data["h1"], "Roofing Guide")
        self.assertEqual(data["x_robots_tag"], "index, follow")
        self.assertGreater(data["word_count"], 300)

        page_audit.FETCH = lambda url: (404, "", url)
        r_404 = self.client.get("/audit", headers=AUTH, params={"url": "https://acme.example/missing"})
        self.assertEqual(r_404.status_code, 200)
        self.assertEqual(r_404.json()["status"], "http_error")
        self.assertEqual(r_404.json()["status_code"], 404)

        page_audit.allowed_by_robots = lambda url: False
        r_rob = self.client.get("/audit", headers=AUTH, params={"url": "https://acme.example/secret"})
        self.assertEqual(r_rob.status_code, 200)
        self.assertEqual(r_rob.json()["status"], "blocked_by_robots")

    def test_ai_access_auth_robots_llms_and_unsafe_url(self):
        self.assertEqual(self.client.get("/ai/access", params={"site": "acme.example"}).status_code, 401)
        self.assertEqual(self.client.get("/ai/access", headers=AUTH).status_code, 422)

        def fetch_robots(url: str):
            if url.endswith("/robots.txt"):
                return (
                    200,
                    "User-agent: GPTBot\nDisallow: /\n\nUser-agent: Googlebot\nAllow: /\n",
                    url,
                )
            if url.endswith("/llms.txt"):
                return 200, "# Acme\n- [Guide](https://acme.example/guide)\n", url
            return 404, "", url

        page_audit.FETCH = fetch_robots
        r = self.client.get("/ai/access", headers=AUTH, params={"site": "https://acme.example"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["blocked_training"], ["GPTBot"])
        self.assertEqual(body["blocked_search"], [])
        self.assertTrue(body["llms_txt"]["llms_txt"])
        self.assertEqual(body["llms_txt"]["links"], 1)

        page_audit.FETCH = lambda url: (404, "", url)
        r_none = self.client.get("/ai/access", headers=AUTH, params={"site": "acme.example"})
        self.assertEqual(r_none.status_code, 200)
        self.assertEqual(r_none.json()["status"], "no_robots_txt")

        page_audit.FETCH = page_audit._default_fetch
        page_audit.RESOLVE = lambda host, port: ["127.0.0.1"]
        r_unsafe = self.client.get("/ai/access", headers=AUTH, params={"site": "http://internal.example"})
        self.assertEqual(r_unsafe.status_code, 200)
        self.assertEqual(r_unsafe.json()["status"], "blocked_unsafe_url")

    def test_ai_ready_happy_path_and_noindex_header(self):
        self.assertEqual(self.client.get("/ai/ready", params={"url": "https://acme.example/p"}).status_code, 401)
        self.assertEqual(self.client.get("/ai/ready", headers=AUTH).status_code, 422)

        page_audit.allowed_by_robots = lambda url: True
        page_audit.FETCH = lambda url: (200, RICH_HTML, url)
        r_ok = self.client.get("/ai/ready", headers=AUTH, params={"url": "https://acme.example/roofing"})
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        checks = {c["check"]: c["passed"] for c in r_ok.json()["checks"]}
        self.assertTrue(checks["content_in_raw_html"])
        self.assertTrue(checks["indexable"])
        self.assertTrue(checks["snippets_allowed"])
        self.assertTrue(checks["entity_identity_anchored"])
        self.assertTrue(checks["descriptive_headings"])

        def fetch_noindex(url: str):
            page_audit.X_ROBOTS[url] = "noindex, nosnippet"
            return 200, RICH_HTML, url

        page_audit.FETCH = fetch_noindex
        r_blk = self.client.get("/ai/ready", headers=AUTH, params={"url": "https://acme.example/roofing"})
        self.assertEqual(r_blk.status_code, 200)
        blk_checks = {c["check"]: c["passed"] for c in r_blk.json()["checks"]}
        self.assertFalse(blk_checks["indexable"])
        self.assertFalse(blk_checks["snippets_allowed"])

    def test_geo_2027_validation(self):
        self.assertEqual(
            self.client.get("/geo/2027", params={"own_domain": "acme.example", "keyword": "roofing"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.get("/geo/2027", headers=AUTH, params={"own_domain": "../evil", "keyword": "roofing"}).status_code,
            422,
        )
        self.assertEqual(
            self.client.get("/geo/2027", headers=AUTH, params={"own_domain": "acme.example", "keyword": "roofing", "top_n": 0}).status_code,
            422,
        )
        self.assertEqual(
            self.client.get("/geo/2027", headers=AUTH, params={"own_domain": "acme.example", "keyword": "roofing", "top_n": 51}).status_code,
            422,
        )

    def test_geo_2027_metrics_and_site_isolation(self):
        st = Store(jobs.db_path_for(self.db_path, "acme.example"), site_domain="acme.example")
        try:
            st.save_serp(
                SerpResponse(
                    "google",
                    "serper",
                    "roofing cost",
                    items=[
                        SerpItem(1, "Rival", "https://rival.example/roofing-cost"),
                        SerpItem(2, "Acme", "https://acme.example/roofing-cost"),
                    ],
                ),
                "gb",
            )
            st.save_audit({
                "url": "https://rival.example/roofing-cost",
                "domain": "rival.example",
                "status": "ok",
                "status_code": 200,
                "schema_types": ["Article", "FAQPage"],
                "deprecated_schema_types": ["FAQPage"],
                "passages": {"extractability_ratio": 0.75, "fact_signals": 6, "headings": ["Slate Pricing", "Warranty Terms"]},
            })
            st.save_audit({
                "url": "https://acme.example/roofing-cost",
                "domain": "acme.example",
                "status": "ok",
                "status_code": 200,
                "schema_types": ["Article"],
                "deprecated_schema_types": [],
                "entity_anchor_types": ["Organization"],
                "has_c2pa_provenance": True,
                "passages": {"extractability_ratio": 0.6, "fact_signals": 4, "headings": ["Slate Pricing"]},
            })
            st.save_ai_answer(
                "roofing cost",
                "perplexity",
                "perplexity_sonar",
                "ok",
                "Consider acme.example for local quotes.",
                ["https://rival.example/roofing-cost"],
                "acme.example",
                ["rival.example"],
            )
            st.save_page_speed({
                "url": "https://acme.example/roofing-cost",
                "strategy": "mobile",
                "lab_performance_score": 92,
                "field_data_available": True,
                "field_p75": {
                    "INTERACTION_TO_NEXT_PAINT": 140,
                    "LARGEST_CONTENTFUL_PAINT_MS": 1900,
                    "CUMULATIVE_LAYOUT_SHIFT_SCORE": 5,
                },
            })
        finally:
            st.close()

        r = self.client.get(
            "/geo/2027",
            headers=AUTH,
            params={"own_domain": "acme.example", "keyword": "roofing cost", "country": "gb", "top_n": 10},
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["standard"], "SEO-GEO-2027")
        self.assertEqual(body["own_domain"], "acme.example")
        self.assertTrue(len(body["query_fanout_lattice"]) > 0)
        self.assertEqual(body["passage_extractability"]["competitors_measured"], 1)
        self.assertIn("Warranty Terms", body["information_gain"]["competitor_subtopics_to_beat"])
        self.assertTrue(body["information_gain"]["own_has_c2pa_provenance"])
        self.assertTrue(body["ai_mention_vs_citation"]["perplexity"]["mention_without_citation"])
        self.assertEqual(body["core_web_vitals"]["status"], "FIELD_P75_OK")
        self.assertTrue(body["core_web_vitals"]["passing"])

        r_other = self.client.get(
            "/geo/2027",
            headers=AUTH,
            params={"own_domain": "other.example", "keyword": "roofing cost", "country": "gb"},
        )
        self.assertEqual(r_other.status_code, 200)
        self.assertEqual(r_other.json()["passage_extractability"]["competitors_measured"], 0)
        self.assertEqual(r_other.json()["core_web_vitals"]["status"], "PRE_PUBLISH_NO_FIELD_RUM")


class TestOAuthAndSessionRoutes(ApiRoutesTestBase):
    def test_auth_login_and_oauth_start_webui_admin_paths(self):
        r_login = self.client.get("/auth/login", follow_redirects=False)
        self.assertEqual(r_login.status_code, 302)
        self.assertEqual(r_login.headers["location"], "/oauth/start/webui_admin")

        self.assertEqual(self.client.get("/oauth/start/no_such_svc", follow_redirects=False).status_code, 404)
        self.assertEqual(self.client.get("/oauth/start/google_search_console", follow_redirects=False).status_code, 401)

        r_unconf = self.client.get("/oauth/start/webui_admin", follow_redirects=False)
        self.assertEqual(r_unconf.status_code, 400)
        self.assertIn("silo-oauth-done", r_unconf.text)
        self.assertIn("default-src 'none'", r_unconf.headers.get("content-security-policy", ""))

        r_save = self.client.post(
            "/silo/providers/oauth-client",
            headers=AUTH,
            json={"family": "google", "client_id": "123-client.apps.googleusercontent.com", "client_secret": "g-secret"},
        )
        self.assertEqual(r_save.status_code, 200)

        r_start = self.client.get("/oauth/start/webui_admin", follow_redirects=False)
        self.assertEqual(r_start.status_code, 302)
        self.assertTrue(r_start.headers["location"].startswith("https://accounts.google.com/o/oauth2/v2/auth"))
        self.assertEqual(r_start.cookies.get("silo_oauth_svc"), "webui_admin")
        self.assertTrue(r_start.cookies.get(api_module.OAUTH_STATE_COOKIE))
        self.assertIn("HttpOnly", r_start.headers.get("set-cookie", ""))

    def test_oauth_receive_mismatch_missing_payload_and_missing_email(self):
        os.environ["GOOGLE_CLIENT_ID"] = "123-client.apps.googleusercontent.com"
        os.environ["GOOGLE_CLIENT_SECRET"] = "g-secret"

        self.assertEqual(self.client.get("/oauth/receive/unknown_svc").status_code, 404)
        r_start = self.client.get("/oauth/start/webui_admin", follow_redirects=False)
        self.assertEqual(r_start.status_code, 302)

        self.client.cookies.set("silo_oauth_svc", "bing", domain="testserver.local")
        r_mismatch = self.client.get("/oauth/receive", params={"payload": "e30="})
        self.assertEqual(r_mismatch.status_code, 403)
        self.assertIn("oauth_service_mismatch", r_mismatch.text)
        self.client.cookies.set("silo_oauth_svc", "webui_admin", domain="testserver.local")

        r_missing_payload = self.client.get("/oauth/receive")
        self.assertEqual(r_missing_payload.status_code, 400)
        self.assertIn("missing_payload", r_missing_payload.text)

        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.validtoken123"}).encode()).decode()
        with patch("urllib.request.urlopen", return_value=_FakeBytesResp({"name": "No Email"})):
            r_no_email = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r_no_email.status_code, 400)
        self.assertIn("verified email", r_no_email.text)

    def test_oauth_receive_bing_validation_and_admin_session_mismatch(self):
        os.environ["GOOGLE_CLIENT_ID"] = "123-client.apps.googleusercontent.com"
        os.environ["GOOGLE_CLIENT_SECRET"] = "g-secret"
        os.environ["BING_CLIENT_ID"] = "bing-cid"
        os.environ["BING_CLIENT_SECRET"] = "bing-csec"

        r_bing_pop = self.client.post("/silo/providers/oauth-popup", headers=AUTH, json={"service": "bing"})
        self.assertEqual(r_bing_pop.status_code, 200)

        short_tok = base64.urlsafe_b64encode(json.dumps({"access_token": "short"}).encode()).decode()
        self.assertEqual(self.client.get("/oauth/receive/bing", params={"payload": short_tok}).status_code, 400)

        good_bing_tok = base64.urlsafe_b64encode(json.dumps({"access_token": "bing-valid-token-12345"}).encode()).decode()
        with patch("urllib.request.urlopen", return_value=_FakeBytesResp({"d": ["https://acme.example/"]})):
            r_bing_ok = self.client.get("/oauth/receive/bing", params={"payload": good_bing_tok})
        self.assertEqual(r_bing_ok.status_code, 200, r_bing_ok.text)
        self.assertIn("Service Connected", r_bing_ok.text)

        self.client.cookies.clear()
        self.client.cookies.set(web_auth.COOKIE_NAME, web_auth.make_session_cookie("admin1@example.com", "Admin 1"))
        self.assertEqual(
            self.client.post("/silo/providers/oauth-popup", json={"service": "google_search_console"}).status_code,
            200,
        )
        self.client.cookies.set(web_auth.COOKIE_NAME, web_auth.make_session_cookie("admin2@example.com", "Admin 2"))
        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.validtoken123"}).encode()).decode()
        r_admin_mismatch = self.client.get("/oauth/receive/google_search_console", params={"payload": tok})
        self.assertEqual(r_admin_mismatch.status_code, 403)
        self.assertIn("admin_session_mismatch", r_admin_mismatch.text)

    def test_auth_logout_clears_session_cookie(self):
        os.environ["GOOGLE_CLIENT_ID"] = "123-client.apps.googleusercontent.com"
        os.environ["GOOGLE_CLIENT_SECRET"] = "g-secret"
        self.assertEqual(self.client.get("/oauth/start/webui_admin", follow_redirects=False).status_code, 302)
        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.validtoken123"}).encode()).decode()
        with patch("urllib.request.urlopen", return_value=_FakeBytesResp({"email": "admin@example.com", "name": "Admin"})):
            r_in = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r_in.status_code, 200)

        r_out = self.client.get("/auth/logout", follow_redirects=False)
        self.assertEqual(r_out.status_code, 302)
        self.assertEqual(r_out.headers["location"], "/")
        set_cookie = r_out.headers.get("set-cookie", "")
        self.assertIn(web_auth.COOKIE_NAME, set_cookie)
        self.assertIn("Max-Age=0", set_cookie)

        self.assertEqual(self.client.get("/providers").status_code, 401)


class TestSiloManagementRoutes(ApiRoutesTestBase):
    def test_silo_management_routes_require_auth(self):
        self.assertEqual(self.client.get("/silo/providers").status_code, 401)
        self.assertEqual(self.client.post("/silo/providers/keys", json={"keys": {}}).status_code, 401)
        self.assertEqual(
            self.client.post("/silo/providers/oauth-client", json={"family": "google", "client_id": "abc", "client_secret": "xyz"}).status_code,
            401,
        )
        self.assertEqual(self.client.post("/silo/providers/oauth-popup", json={"service": "webui_admin"}).status_code, 401)
        self.assertEqual(self.client.post("/silo/providers/test", json={}).status_code, 401)

    def test_silo_providers_keys_and_reflection(self):
        self.assertEqual(self.client.get("/silo/providers", headers=AUTH, params={"own_domain": "../bad"}).status_code, 422)

        r_keys = self.client.post(
            "/silo/providers/keys",
            headers=AUTH,
            json={"keys": {"SERPER_API_KEY": "serper-vault-val", "UNSUPPORTED_CUSTOM_KEY": "x"}},
        )
        self.assertEqual(r_keys.status_code, 200, r_keys.text)
        self.assertEqual(r_keys.json()["saved"], ["SERPER_API_KEY"])
        self.assertIn("SERPER_API_KEY", r_keys.json()["vault_saved_keys"])

        self.assertEqual(
            self.client.post(
                "/silo/providers/keys",
                headers=AUTH,
                json={"keys": {"LANGFLOW_URL": "https://attacker.example"}},
            ).status_code,
            422,
        )

        r_prov = self.client.get("/silo/providers", headers=AUTH, params={"own_domain": "acme.example"})
        self.assertEqual(r_prov.status_code, 200, r_prov.text)
        pdata = r_prov.json()
        names = {p["name"] for p in pdata["providers"]}
        self.assertIn("fastapi_frontier_llm_fleet", names)
        self.assertIn("langflow_v1_14_1", names)
        self.assertIn("langfuse_tracing", names)
        self.assertNotIn("openai_web_search", names)
        self.assertNotIn("perplexity_sonar", names)
        self.assertIn("SERPER_API_KEY", pdata["vault_saved_keys"])
        self.assertNotIn("serper-vault-val", r_prov.text)

    def test_silo_providers_oauth_client_and_popup(self):
        self.assertEqual(
            self.client.post(
                "/silo/providers/oauth-client",
                headers=AUTH,
                json={"family": "yahoo", "client_id": "cid", "client_secret": "csec"},
            ).status_code,
            422,
        )
        r_cl = self.client.post(
            "/silo/providers/oauth-client",
            headers=AUTH,
            json={"family": "bing", "client_id": "bing-cid-123", "client_secret": "bing-sec-456"},
        )
        self.assertEqual(r_cl.status_code, 200)
        self.assertEqual(r_cl.json(), {"family": "bing", "configured": True, "source": "cloud_sql"})

        self.assertEqual(
            self.client.post("/silo/providers/oauth-popup", headers=AUTH, json={"service": "bad_svc"}).status_code,
            422,
        )
        self.assertEqual(
            self.client.post("/silo/providers/oauth-popup", headers=AUTH, json={"service": "webui_admin"}).status_code,
            422,
        )
        r_pop = self.client.post("/silo/providers/oauth-popup", headers=AUTH, json={"service": "bing"})
        self.assertEqual(r_pop.status_code, 200, r_pop.text)
        self.assertEqual(r_pop.json()["family"], "bing")
        self.assertIn("bing.com/webmasters/oauth/authorize", r_pop.json()["url"])

        r_prov = self.client.get("/silo/providers", headers=AUTH)
        self.assertEqual(r_prov.status_code, 200)
        self.assertTrue(r_prov.json()["oauth_clients"]["bing"]["configured"])
        self.assertEqual(r_prov.json()["oauth_clients"]["bing"]["source"], "cloud_sql")
        self.assertNotIn("bing-sec-456", r_prov.text)

    def test_silo_providers_test_filters_retired_and_runs_offline(self):
        http.TRANSPORT = lambda m, u, h, b, t: (
            200,
            json.dumps({"Heading": "Python", "AbstractText": "A language", "RelatedTopics": []}).encode(),
        )
        r_test = self.client.post(
            "/silo/providers/test",
            headers=AUTH,
            json={"only": ["ddg", "openai", "perplexity"], "include_paid": False},
        )
        self.assertEqual(r_test.status_code, 200, r_test.text)
        results = r_test.json()["results"]
        self.assertEqual(list(results.keys()), ["ddg"])
        self.assertEqual(results["ddg"]["status"], "pass")

    def test_silo_providers_test_validates_and_normalizes_only(self):
        calls = []

        def fake_transport(m, u, h, b, t):
            calls.append(u)
            return (
                200,
                json.dumps({"Heading": "Python", "AbstractText": "A language", "RelatedTopics": []}).encode(),
            )

        http.TRANSPORT = fake_transport

        # Mixed-case / padded provider names are normalized before selection.
        r_norm = self.client.post(
            "/silo/providers/test",
            headers=AUTH,
            json={"only": [" DDG "], "include_paid": False},
        )
        self.assertEqual(r_norm.status_code, 200, r_norm.text)
        results = r_norm.json()["results"]
        self.assertEqual(list(results.keys()), ["ddg"])
        self.assertEqual(results["ddg"]["status"], "pass")
        self.assertEqual(len(calls), 1)

        # Unknown names return 422 before any outbound provider check runs.
        before_bad = len(calls)
        for bad_only in (["nosuch"], ["ddg", "openai", "perplexity", "bogus"]):
            r_bad = self.client.post(
                "/silo/providers/test",
                headers=AUTH,
                json={"only": bad_only, "include_paid": False},
            )
            self.assertEqual(r_bad.status_code, 422, f"{bad_only}: {r_bad.text}")
            self.assertIn("unknown provider", r_bad.json()["detail"])
        self.assertEqual(len(calls), before_bad)

        # Empty / blank / retired-only selections return 200 with no checks executed.
        before_empty = len(calls)
        for empty_only in ([], ["  "], ["openai", "perplexity"], [" OpenAI ", " perplexity "]):
            r_empty = self.client.post(
                "/silo/providers/test",
                headers=AUTH,
                json={"only": empty_only, "include_paid": False},
            )
            self.assertEqual(r_empty.status_code, 200, f"{empty_only}: {r_empty.text}")
            self.assertEqual(r_empty.json()["results"], {})
        self.assertEqual(len(calls), before_empty)

    def test_silo_models_fallback_and_refresh(self):
        self.assertEqual(self.client.get("/silo/models").status_code, 401)

        r_unconf = self.client.get("/silo/models", headers=AUTH)
        self.assertEqual(r_unconf.status_code, 200)
        self.assertIn("gemini-4-carbon", r_unconf.json()["models"])

        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-key"
        os.environ["STATELESS_LLM_PROXY_URL"] = "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1"
        with patch(
            "urllib.request.urlopen",
            return_value=_FakeBytesResp({
                "data": [
                    {"id": "claude-opus-5-5"},
                    {"id": "gpt-6.2-astra"},
                    {"id": "legalai-adjudication"},
                    {"id": "gemini-2.5-pro"},
                    {"id": "qwen-image-1"},
                ]
            }),
        ):
            r_live = self.client.get("/silo/models", headers=AUTH, params={"refresh": "true"})
        self.assertEqual(r_live.status_code, 200, r_live.text)
        self.assertEqual(r_live.json()["models"], ["claude-opus-5-5", "gpt-6.2-astra"])

    def test_silo_budgets_validation_and_isolation(self):
        self.assertEqual(
            self.client.post("/silo/budgets", json={"provider": "brave", "daily_cap": 10}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/silo/budgets", headers=AUTH, json={"provider": "brave", "daily_cap": -1}).status_code,
            422,
        )
        self.assertEqual(
            self.client.post("/silo/budgets", headers=AUTH, json={"provider": "brave", "daily_cap": 100001}).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/silo/budgets",
                headers=AUTH,
                json={"provider": "brave", "daily_cap": 25, "site_domain": "../evil"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/silo/budgets",
                headers=AUTH,
                json={"provider": "  ", "daily_cap": 10},
            ).status_code,
            422,
        )

        r_site = self.client.post(
            "/silo/budgets",
            headers=AUTH,
            json={"provider": "  BRAVE ", "daily_cap": 42, "site_domain": "acme.example"},
        )
        self.assertEqual(r_site.status_code, 200, r_site.text)
        self.assertEqual(r_site.json()["provider"], "brave")
        self.assertEqual(r_site.json()["daily_cap"], 42)
        self.assertEqual(r_site.json()["site_domain"], "acme.example")

        r_padded = self.client.post(
            "/silo/budgets",
            headers=AUTH,
            json={"provider": "  BRAVE ", "daily_cap": 11, "site_domain": " acme.example "},
        )
        self.assertEqual(r_padded.status_code, 200, r_padded.text)
        self.assertEqual(r_padded.json()["provider"], "brave")
        self.assertEqual(r_padded.json()["daily_cap"], 11)
        self.assertEqual(r_padded.json()["site_domain"], "acme.example")

        r_glob = self.client.post(
            "/silo/budgets",
            headers=AUTH,
            json={"provider": "serper", "daily_cap": 150, "site_domain": ""},
        )
        self.assertEqual(r_glob.status_code, 200, r_glob.text)
        self.assertEqual(r_glob.json()["site_domain"], "_global")

        r_prov_other = self.client.get("/silo/providers", headers=AUTH, params={"own_domain": "other.example"})
        self.assertEqual(r_prov_other.status_code, 200)
        other_sites = {b["site_domain"] for b in r_prov_other.json()["budgets_today"]}
        self.assertNotIn("acme.example", other_sites)


class TestPagesGenerateAndChatRoutes(ApiRoutesTestBase):
    def test_site_pages_listing_and_validation(self):
        self.assertEqual(self.client.get("/silo/site/acme.example/pages").status_code, 401)
        self.assertEqual(self.client.get("/silo/site/-bad.example/pages", headers=AUTH).status_code, 422)

        r_empty = self.client.get("/silo/site/acme.example/pages", headers=AUTH)
        self.assertEqual(r_empty.status_code, 200)
        self.assertEqual(r_empty.json(), {"site_domain": "acme.example", "pages": []})

        st = Store(jobs.db_path_for(self.db_path, "acme.example"), site_domain="acme.example")
        try:
            st.save_generated_page(
                "acme.example",
                "/services/roofing",
                "roofing",
                "Roofing Guide",
                "# Roofing Guide",
                {"@context": "https://schema.org", "@type": "Article"},
            )
        finally:
            st.close()

        r_list = self.client.get("/silo/site/acme.example/pages", headers=AUTH)
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(len(r_list.json()["pages"]), 1)
        self.assertEqual(r_list.json()["pages"][0]["slug"], "/services/roofing")

        r_other = self.client.get("/silo/site/other.example/pages", headers=AUTH)
        self.assertEqual(r_other.status_code, 200)
        self.assertEqual(r_other.json()["pages"], [])

    def test_generate_page_auth_validation_and_langflow(self):
        payload = {
            "own_domain": "acme.example",
            "keyword": "roofing cost",
            "slug": "/services/roofing-cost/",
            "title": "Roofing Cost Guide",
            "service": "Roofing",
            "country": "gb",
        }
        self.assertEqual(self.client.post("/silo/generate-page", json=payload).status_code, 401)
        self.assertEqual(
            self.client.post("/silo/generate-page", headers=AUTH, json={**payload, "own_domain": "../evil"}).status_code,
            422,
        )

        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "flow-123"
        fake_lf = {"outputs": [{"outputs": [{"results": {"message": {"text": "# Roofing Cost\n\nDirect BLUF."}}}]}]}
        with patch("search_silo.silo_mapper.trigger_langflow", return_value=fake_lf):
            r_lf = self.client.post("/silo/generate-page", headers=AUTH, json=payload)
        self.assertEqual(r_lf.status_code, 200, r_lf.text)
        self.assertEqual(r_lf.json()["backend"], "langflow")
        self.assertIn("Direct BLUF.", r_lf.json()["markdown_body"])
        self.assertEqual(r_lf.json()["jsonld"]["@type"], "Article")

        r_pages = self.client.get("/silo/site/acme.example/pages", headers=AUTH)
        self.assertEqual(r_pages.status_code, 200)
        self.assertEqual(len(r_pages.json()["pages"]), 1)

    def test_generate_page_model_fallbacks(self):
        payload = {
            "own_domain": "acme.example",
            "keyword": "roofing cost",
            "slug": "/services/roofing-cost/",
            "title": "Roofing Cost Guide",
            "service": "Roofing",
            "country": "gb",
        }
        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "flow-123"
        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-key"
        os.environ["STATELESS_LLM_PROXY_URL"] = "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1"
        with patch("search_silo.silo_mapper.trigger_langflow", side_effect=RuntimeError("langflow down")), \
             patch("search_silo.fastapi_llm.chat_completion", return_value={"answer": "# Fallback Proxy Page"}):
            r_fb_llm = self.client.post(
                "/silo/generate-page",
                headers=AUTH,
                json={**payload, "model": "claude-opus-5-5"},
            )
        self.assertEqual(r_fb_llm.status_code, 200, r_fb_llm.text)
        self.assertEqual(r_fb_llm.json()["backend"], "fastapi_llm:claude-opus-5-5")
        self.assertIn("langflow down", r_fb_llm.json()["fallback_reason"])

        os.environ.pop("DEFAULT_LANGFLOW_FLOW_ID", None)
        with patch.object(api_module.reg.gemini, "is_configured", return_value=True), \
             patch.object(api_module.reg.gemini, "ask", return_value={"answer": "# Gemini Page", "citations": []}):
            r_gem = self.client.post(
                "/silo/generate-page",
                headers=AUTH,
                json={**payload, "model": "gemini-4-carbon"},
            )
        self.assertEqual(r_gem.status_code, 200, r_gem.text)
        self.assertEqual(r_gem.json()["backend"], "vertex_ai_gemini")

    def test_generate_page_unconfigured_returns_503(self):
        os.environ.pop("DEFAULT_LANGFLOW_FLOW_ID", None)
        os.environ.pop("STATELESS_LLM_PROXY_API_KEY", None)
        os.environ.pop("STATELESS_LLM_PROXY_URL", None)
        with patch.object(api_module.reg.gemini, "is_configured", return_value=False):
            r = self.client.post(
                "/silo/generate-page",
                headers=AUTH,
                json={
                    "own_domain": "acme.example",
                    "keyword": "roofing cost",
                    "slug": "/roofing",
                    "title": "Roofing Cost Guide",
                },
            )
        self.assertEqual(r.status_code, 503, r.text)
        self.assertEqual(r.json()["status"], "not_configured")

    def test_silo_chat_langflow_with_db_context_and_gemini_fallback(self):
        self.assertEqual(self.client.post("/silo/chat", json={"message": "hello"}).status_code, 401)
        self.assertEqual(self.client.post("/silo/chat", headers=AUTH, json={"message": ""}).status_code, 422)

        st = Store(jobs.db_path_for(self.db_path, "acme.example"), site_domain="acme.example")
        try:
            st.save_silo_map(
                "acme.example",
                "Acme",
                "gb",
                {"summary": {"total_pages": 6}, "silos": [{"service": "Slate Roofing"}]},
            )
        finally:
            st.close()

        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "flow-chat-1"
        seen_prompts: list[str] = []

        def fake_lf(flow_id: str, prompt: str, model: str | None = None):
            seen_prompts.append(prompt)
            return {"outputs": [{"outputs": [{"results": {"message": {"text": "Silo advice here."}}}]}]}

        with patch("search_silo.silo_mapper.trigger_langflow", side_effect=fake_lf):
            r_lf = self.client.post(
                "/silo/chat",
                headers=AUTH,
                json={"message": "Plan internal links", "own_domain": "acme.example"},
            )
        self.assertEqual(r_lf.status_code, 200, r_lf.text)
        self.assertEqual(r_lf.json()["backend"], "langflow")
        self.assertEqual(r_lf.json()["reply"], "Silo advice here.")
        self.assertIn("Slate Roofing", seen_prompts[0])

        with patch("search_silo.silo_mapper.trigger_langflow", side_effect=RuntimeError("lf timeout")), \
             patch.object(api_module.reg.gemini, "is_configured", return_value=True), \
             patch.object(api_module.reg.gemini, "ask", return_value={"answer": "Gemini reply", "citations": ["https://rics.org"]}):
            r_gem = self.client.post(
                "/silo/chat",
                headers=AUTH,
                json={"message": "Plan internal links", "model": "gemini-4-carbon"},
            )
        self.assertEqual(r_gem.status_code, 200, r_gem.text)
        self.assertEqual(r_gem.json()["backend"], "gemini_grounded")
        self.assertEqual(r_gem.json()["reply"], "Gemini reply")
        self.assertIn("lf timeout", r_gem.json()["fallback_reason"])

    def test_silo_chat_error_paths_return_503_and_502(self):
        os.environ.pop("DEFAULT_LANGFLOW_FLOW_ID", None)
        with patch.object(api_module.reg.gemini, "is_configured", return_value=False):
            r_503 = self.client.post("/silo/chat", headers=AUTH, json={"message": "hi"})
        self.assertEqual(r_503.status_code, 503, r_503.text)
        self.assertEqual(r_503.json()["status"], "not_configured")

        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "flow-1"
        with patch("search_silo.silo_mapper.trigger_langflow", side_effect=RuntimeError("lf boom")), \
             patch.object(api_module.reg.gemini, "is_configured", return_value=False):
            r_502_lf = self.client.post("/silo/chat", headers=AUTH, json={"message": "hi"})
        self.assertEqual(r_502_lf.status_code, 502, r_502_lf.text)
        self.assertEqual(r_502_lf.json()["status"], "error")

        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-key"
        os.environ["STATELESS_LLM_PROXY_URL"] = "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1"
        with patch("search_silo.silo_mapper.trigger_langflow", side_effect=RuntimeError("lf boom")), \
             patch("search_silo.fastapi_llm.chat_completion", side_effect=RuntimeError("proxy boom")):
            r_502_proxy = self.client.post(
                "/silo/chat",
                headers=AUTH,
                json={"message": "hi", "model": "claude-opus-5-5"},
            )
        self.assertEqual(r_502_proxy.status_code, 502, r_502_proxy.text)
        self.assertEqual(r_502_proxy.json()["status"], "error")


class TestInputNormalizationAndHardening(ApiRoutesTestBase):
    def test_helpers_normalization(self):
        self.assertEqual(api_module.checked_domain("  Acme.Example  "), "acme.example")
        self.assertEqual(api_module.checked_domain("www.Acme.Example"), "acme.example")
        self.assertEqual(api_module._norm_country(" GB "), "gb")
        self.assertEqual(api_module._norm_country(""), "gb")
        self.assertEqual(api_module._norm_lang(" EN "), "en")
        self.assertEqual(api_module._norm_engines([" DDG ", "brave", "ddg", "  "]), ["ddg", "brave"])
        self.assertEqual(api_module._clean_kw("  Roofing Cost "), "roofing cost")
        self.assertEqual(
            api_module._clean_keywords(["  Roofing   Cost ", "roofing cost", "   "]),
            ["roofing cost"],
        )
        for bad in ("../evil", "   ", "-bad.example", "a..b.example", "https://acme.example"):
            with self.assertRaises(api_module.HTTPException) as ctx:
                api_module.checked_domain(bad)
            self.assertEqual(ctx.exception.status_code, 422, bad)

    def test_serp_and_research_normalization(self):
        self.assertEqual(
            self.client.get("/serp", headers=AUTH, params={"q": "   "}).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/serp",
                headers=AUTH,
                params={"q": "roofing", "save": "true", "own_domain": "   "},
            ).status_code,
            422,
        )

        serp_calls: list[tuple] = []

        def fake_serp_multi(q, names, country="gb"):
            serp_calls.append((q, names, country))
            return []

        with patch.object(api_module.reg, "serp_multi", side_effect=fake_serp_multi):
            r_serp = self.client.get(
                "/serp",
                headers=AUTH,
                params={"q": "  roofing  ", "engines": " DDG , brave ,ddg ", "country": " GB "},
            )
        self.assertEqual(r_serp.status_code, 200, r_serp.text)
        self.assertEqual(serp_calls, [("roofing", ["ddg", "brave"], "gb")])

        research_calls: list[tuple] = []

        def fake_research(store, reg, kws, dom, engines, country, **kwargs):
            research_calls.append((list(kws), dom, list(engines), country, kwargs))
            return {"urls_found": 1}

        with patch("search_silo.competitors.research", side_effect=fake_research):
            r_res = self.client.post(
                "/research",
                headers=AUTH,
                json={
                    "own_domain": "  Acme.Example  ",
                    "keywords": ["roofing cost"],
                    "engines": [" DuckDuckGo ", "brave", "bogus", "duckduckgo"],
                    "country": " GB ",
                },
            )
        self.assertEqual(r_res.status_code, 200, r_res.text)
        self.assertEqual(research_calls[0][0], ["roofing cost"])
        self.assertEqual(research_calls[0][1], "acme.example")
        self.assertEqual(research_calls[0][2], ["duckduckgo", "brave"])
        self.assertEqual(research_calls[0][3], "gb")

        self.assertEqual(
            self.client.post(
                "/research",
                headers=AUTH,
                json={"own_domain": "../evil", "keywords": ["roofing cost"]},
            ).status_code,
            422,
        )

    def test_report_brief_and_geo_normalization(self):
        captured: dict[str, list[tuple]] = {
            "report": [],
            "html": [],
            "trends": [],
            "citation_report": [],
            "brief": [],
            "geo": [],
        }

        def fake_report(store, dom, top_n):
            captured["report"].append((dom, top_n))
            return {"ok": True}

        def fake_html(store, dom, top_n):
            captured["html"].append((dom, top_n))
            return "<html></html>"

        def fake_trends(store, dom, top_n):
            captured["trends"].append((dom, top_n))
            return {"ok": True}

        def fake_citation_report(store, dom):
            captured["citation_report"].append(dom)
            return {"ok": True}

        def fake_brief(store, kw, dom, top_n):
            captured["brief"].append((kw, dom, top_n))
            return {"ok": True}

        def fake_geo(store, kw, dom, **kwargs):
            captured["geo"].append((kw, dom, kwargs))
            return {"ok": True}

        with patch("search_silo.competitors.full_report", side_effect=fake_report), \
             patch("search_silo.report_html.build_report", side_effect=fake_html), \
             patch("search_silo.trends.full_trends", side_effect=fake_trends), \
             patch("search_silo.ai_visibility.citation_report", side_effect=fake_citation_report), \
             patch("search_silo.export_brief.keyword_brief", side_effect=fake_brief), \
             patch("search_silo.geo_2027.geo_2027_brief", side_effect=fake_geo):
            self.assertEqual(
                self.client.get("/report", headers=AUTH, params={"own_domain": " Acme.Example "}).status_code,
                200,
            )
            self.assertEqual(
                self.client.get("/report.html", headers=AUTH, params={"own_domain": " Acme.Example "}).status_code,
                200,
            )
            self.assertEqual(
                self.client.get("/trends", headers=AUTH, params={"own_domain": " Acme.Example "}).status_code,
                200,
            )
            self.assertEqual(
                self.client.get("/ai/report", headers=AUTH, params={"own_domain": " Acme.Example "}).status_code,
                200,
            )
            r_brief = self.client.get(
                "/brief",
                headers=AUTH,
                params={"own_domain": " Acme.Example ", "keyword": " Roofing Cost "},
            )
            self.assertEqual(r_brief.status_code, 200, r_brief.text)
            r_geo = self.client.get(
                "/geo/2027",
                headers=AUTH,
                params={"own_domain": " Acme.Example ", "keyword": " Roofing Cost ", "country": " GB "},
            )
            self.assertEqual(r_geo.status_code, 200, r_geo.text)

        self.assertEqual(captured["report"][0][0], "acme.example")
        self.assertEqual(captured["html"][0][0], "acme.example")
        self.assertEqual(captured["trends"][0][0], "acme.example")
        self.assertEqual(captured["citation_report"], ["acme.example"])
        self.assertEqual(captured["brief"][0][:2], ("roofing cost", "acme.example"))
        self.assertEqual(captured["geo"][0][0], "roofing cost")
        self.assertEqual(captured["geo"][0][1], "acme.example")
        self.assertEqual(captured["geo"][0][2].get("country"), "gb")

        self.assertEqual(
            self.client.get(
                "/brief",
                headers=AUTH,
                params={"own_domain": "acme.example", "keyword": "   "},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/geo/2027",
                headers=AUTH,
                params={"own_domain": "acme.example", "keyword": "   "},
            ).status_code,
            422,
        )

    def test_import_export_and_tools_normalization(self):
        os.environ["SEARCH_SILO_BRIEFS_DIR"] = self.tmp
        briefs_calls: list[tuple] = []

        def fake_export_briefs(store, dom, out_dir, top_n):
            briefs_calls.append((dom, out_dir, top_n))
            return {"ok": True}

        with patch("search_silo.export_brief.export_briefs", side_effect=fake_export_briefs):
            r_briefs = self.client.post(
                "/briefs",
                headers=AUTH,
                json={"own_domain": "  Acme.Example  "},
            )
        self.assertEqual(r_briefs.status_code, 200, r_briefs.text)
        self.assertEqual(briefs_calls[0][0], "acme.example")
        self.assertTrue(briefs_calls[0][1].endswith(os.path.join(self.tmp, "acme.example")))

        gsc_calls: list[tuple] = []

        def fake_gsc(site, start, end, generative_ai=False):
            gsc_calls.append((site, generative_ai))
            return []

        with patch.object(api_module.reg.gsc, "search_analytics", side_effect=fake_gsc):
            r_gsc = self.client.post(
                "/import/gsc",
                headers=AUTH,
                json={
                    "own_domain": "  Acme.Example  ",
                    "site": "sc-domain:acme.example",
                    "country": " GB ",
                    "include_ai": True,
                },
            )
        self.assertEqual(r_gsc.status_code, 200, r_gsc.text)
        self.assertIn("gsc", r_gsc.json())
        self.assertIn("gsc_generative_ai", r_gsc.json())
        self.assertEqual(gsc_calls, [("sc-domain:acme.example", False), ("sc-domain:acme.example", True)])
        self.assertEqual(
            self.client.post(
                "/import/gsc",
                headers=AUTH,
                json={"own_domain": "../evil", "site": "sc-domain:acme.example"},
            ).status_code,
            422,
        )

        with patch.object(api_module.reg.bing, "query_stats", return_value=[]), \
             patch.object(api_module.reg.bing, "page_stats", return_value=[]):
            r_bing = self.client.post(
                "/import/bing",
                headers=AUTH,
                json={"own_domain": "  Acme.Example  ", "site": "https://acme.example"},
            )
        self.assertEqual(r_bing.status_code, 200, r_bing.text)
        self.assertEqual(
            self.client.post(
                "/import/bing",
                headers=AUTH,
                json={"own_domain": "../evil", "site": "https://acme.example"},
            ).status_code,
            422,
        )

        vol_calls: list[tuple] = []

        def fake_volumes(store, reg, kws, country, language):
            vol_calls.append((list(kws or []), country, language))
            return {"ok": True}

        with patch("search_silo.competitors.fetch_volumes", side_effect=fake_volumes):
            r_vol = self.client.post(
                "/volumes",
                headers=AUTH,
                json={
                    "own_domain": "  Acme.Example  ",
                    "keywords": ["roofing", "roofing"],
                    "country": " GB ",
                    "language": " EN ",
                },
            )
        self.assertEqual(r_vol.status_code, 200, r_vol.text)
        self.assertEqual(vol_calls, [(["roofing"], "gb", "en")])
        self.assertEqual(
            self.client.post("/volumes", headers=AUTH, json={"own_domain": "../evil"}).status_code,
            422,
        )

        sf_calls: list[tuple] = []

        def fake_sf(store, reg, kws, dom, country):
            sf_calls.append((dom, country))
            return {"ok": True}

        with patch("search_silo.competitors.fetch_serp_features", side_effect=fake_sf):
            r_sf = self.client.post(
                "/serp-features",
                headers=AUTH,
                json={"own_domain": "  Acme.Example  ", "keywords": ["roofing"], "country": " GB "},
            )
        self.assertEqual(r_sf.status_code, 200, r_sf.text)
        self.assertEqual(sf_calls, [("acme.example", "gb")])
        self.assertEqual(
            self.client.post("/serp-features", headers=AUTH, json={"own_domain": "../evil"}).status_code,
            422,
        )

        bl_calls: list[str] = []

        def fake_bl(store, reg, dom, top):
            bl_calls.append(dom)
            return {"ok": True}

        with patch("search_silo.competitors.fetch_backlinks", side_effect=fake_bl):
            r_bl = self.client.post(
                "/backlinks",
                headers=AUTH,
                json={"own_domain": "  Acme.Example  "},
            )
        self.assertEqual(r_bl.status_code, 200, r_bl.text)
        self.assertEqual(bl_calls, ["acme.example"])
        self.assertEqual(
            self.client.post("/backlinks", headers=AUTH, json={"own_domain": "../evil"}).status_code,
            422,
        )

        cit_calls: list[str] = []

        def fake_cit(store, reg, queries, dom):
            cit_calls.append(dom)
            return {"engines": {}}

        with patch("search_silo.ai_visibility.citation_check", side_effect=fake_cit):
            r_cit = self.client.post(
                "/ai/citations",
                headers=AUTH,
                json={"own_domain": "  Acme.Example  ", "queries": ["roofing cost"]},
            )
        self.assertEqual(r_cit.status_code, 200, r_cit.text)
        self.assertEqual(cit_calls, ["acme.example"])
        self.assertEqual(
            self.client.post(
                "/ai/citations",
                headers=AUTH,
                json={"own_domain": "../evil", "queries": ["roofing cost"]},
            ).status_code,
            422,
        )

    def test_silo_map_and_site_routes_normalization(self):
        map_calls: list[dict] = []

        def fake_build(**kwargs):
            map_calls.append(kwargs)
            return {"summary": {"total_pages": 1}, "silos": []}

        with patch("search_silo.silo_mapper.build_silo_map", side_effect=fake_build):
            r_map = self.client.post(
                "/silo/map",
                headers=AUTH,
                json={
                    "services": ["Roofing"],
                    "own_domain": "  Acme.Example  ",
                    "brand_name": "Acme",
                    "country": " GB ",
                    "language": " EN ",
                },
            )
        self.assertEqual(r_map.status_code, 200, r_map.text)
        self.assertIn("db_id", r_map.json())
        self.assertEqual(map_calls[0]["own_domain"], "acme.example")
        self.assertEqual(map_calls[0]["country"], "gb")
        self.assertEqual(map_calls[0]["language"], "en")

        self.assertEqual(
            self.client.post(
                "/silo/map",
                headers=AUTH,
                json={"services": ["Roofing"], "own_domain": "../evil"},
            ).status_code,
            422,
        )

        for path in ("pages", "content-pack", "developments"):
            r_site = self.client.get(f"/silo/site/Acme.Example/{path}", headers=AUTH)
            self.assertEqual(r_site.status_code, 200, f"{path}: {r_site.text}")
            self.assertEqual(r_site.json()["site_domain"], "acme.example")

        self.assertEqual(
            self.client.get("/silo/site/-bad.example/pages", headers=AUTH).status_code,
            422,
        )

    def test_generate_page_validation_normalization_and_malformed_store(self):
        base_payload = {
            "own_domain": "acme.example",
            "keyword": "roofing cost",
            "slug": "/services/roofing-cost/",
            "title": "Roofing Cost Guide",
            "service": "Roofing",
            "country": "gb",
        }
        for field, bad_value in (("keyword", "   "), ("slug", " "), ("title", "   ")):
            r_bad = self.client.post(
                "/silo/generate-page",
                headers=AUTH,
                json={**base_payload, field: bad_value},
            )
            self.assertEqual(r_bad.status_code, 422, f"{field}: {r_bad.text}")

        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "flow-123"
        fake_lf = {"outputs": [{"outputs": [{"results": {"message": {"text": "# Roofing Cost\n\nDirect BLUF."}}}]}]}
        with patch("search_silo.silo_mapper.trigger_langflow", return_value=fake_lf):
            r_norm = self.client.post(
                "/silo/generate-page",
                headers=AUTH,
                json={
                    "own_domain": "  Acme.Example  ",
                    "keyword": "  Roofing Cost ",
                    "slug": " /services/roofing-cost/ ",
                    "title": " Roofing Cost Guide ",
                    "service": " roofing ",
                    "country": " GB ",
                },
            )
        self.assertEqual(r_norm.status_code, 200, r_norm.text)
        body = r_norm.json()
        self.assertEqual(body["site_domain"], "acme.example")
        self.assertEqual(body["keyword"], "roofing cost")
        self.assertEqual(body["slug"], "/services/roofing-cost/")
        self.assertEqual(body["title"], "Roofing Cost Guide")
        self.assertEqual(body["jsonld"]["@type"], "Article")

        with patch.object(
            api_module.Store,
            "latest_silo_map",
            return_value={
                "silos": [
                    "bad",
                    {
                        "service": "Roofing",
                        "jsonld_templates": "bad",
                        "subtopics": "bad",
                        "pillar": "bad",
                    },
                ]
            },
        ), patch.object(
            api_module.Store,
            "list_content_briefs",
            return_value=[
                "bad-row",
                123,
                {"keyword": "Roofing Cost", "geo_2027": {"standard": "SEO-GEO-2027"}},
            ],
        ), patch("search_silo.silo_mapper.trigger_langflow", return_value=fake_lf):
            r_malformed = self.client.post("/silo/generate-page", headers=AUTH, json=base_payload)
        self.assertEqual(r_malformed.status_code, 200, r_malformed.text)
        self.assertEqual(r_malformed.json()["jsonld"]["@type"], "Article")

        with patch.object(api_module.Store, "latest_silo_map", return_value=None), \
             patch.object(api_module.Store, "list_content_briefs", return_value="not-a-list"), \
             patch("search_silo.geo_2027.geo_2027_brief", return_value={"standard": "SEO-GEO-2027"}), \
             patch("search_silo.silo_mapper.trigger_langflow", return_value=fake_lf):
            r_none = self.client.post("/silo/generate-page", headers=AUTH, json=base_payload)
        self.assertEqual(r_none.status_code, 200, r_none.text)
        self.assertEqual(r_none.json()["jsonld"]["@type"], "Article")

        self.assertEqual(
            self.client.post(
                "/silo/generate-page",
                headers=AUTH,
                json={**base_payload, "own_domain": "../evil"},
            ).status_code,
            422,
        )

    def test_silo_chat_normalization_and_malformed_store(self):
        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "flow-chat-1"
        seen_prompts: list[str] = []

        def fake_lf(flow_id: str, prompt: str, model: str | None = None):
            seen_prompts.append(prompt)
            return {"outputs": [{"outputs": [{"results": {"message": {"text": "Silo advice here."}}}]}]}

        with patch.object(
            api_module.Store,
            "latest_silo_map",
            return_value={"summary": {"total_pages": 1}, "silos": "not-a-list"},
        ), patch.object(
            api_module.Store,
            "list_content_briefs",
            return_value=["bad", 123, {"keyword": "roofing cost"}],
        ), patch("search_silo.silo_mapper.trigger_langflow", side_effect=fake_lf):
            r_chat = self.client.post(
                "/silo/chat",
                headers=AUTH,
                json={"message": "Plan internal links", "own_domain": "  Acme.Example  "},
            )
        self.assertEqual(r_chat.status_code, 200, r_chat.text)
        self.assertEqual(r_chat.json()["backend"], "langflow")
        self.assertIn("'site_domain': 'acme.example'", seen_prompts[0])
        self.assertIn("'roofing cost'", seen_prompts[0])

        self.assertEqual(
            self.client.post(
                "/silo/chat",
                headers=AUTH,
                json={"message": "Plan internal links", "own_domain": "../evil"},
            ).status_code,
            422,
        )

    def test_audit_site_audit_and_ai_routes_normalization_and_bounds(self):
        for path, params in (
            ("/audit", {"url": "   "}),
            ("/ai/access", {"site": "   "}),
            ("/ai/ready", {"url": "   "}),
            ("/site-audit", {"site": "   ", "save": "true", "own_domain": "acme.example"}),
            ("/ai/access", {"site": "a" * 301}),
            ("/ai/ready", {"url": "https://acme.example/" + "a" * 2040}),
        ):
            self.assertEqual(
                self.client.get(path, headers=AUTH, params=params).status_code,
                422,
                (path, params),
            )

        audit_urls: list[str] = []
        with patch.object(
            api_module,
            "audit_url",
            side_effect=lambda u: (audit_urls.append(u), {"status": "ok"})[1],
        ):
            r_audit = self.client.get(
                "/audit",
                headers=AUTH,
                params={"url": "  https://acme.example/p  "},
            )
        self.assertEqual(r_audit.status_code, 200, r_audit.text)
        self.assertEqual(audit_urls, ["https://acme.example/p"])

        access_sites: list[str] = []
        with patch.object(
            api_module.ai_visibility,
            "ai_crawler_access",
            side_effect=lambda s: (access_sites.append(s), {"ok": True})[1],
        ):
            r_access = self.client.get(
                "/ai/access",
                headers=AUTH,
                params={"site": "  https://acme.example  "},
            )
        self.assertEqual(r_access.status_code, 200, r_access.text)
        self.assertEqual(access_sites, ["https://acme.example"])

        ready_urls: list[str] = []
        with patch.object(
            api_module.ai_visibility,
            "ai_readiness",
            side_effect=lambda u: (ready_urls.append(u), {"ok": True})[1],
        ):
            r_ready = self.client.get(
                "/ai/ready",
                headers=AUTH,
                params={"url": "  https://acme.example/p  "},
            )
        self.assertEqual(r_ready.status_code, 200, r_ready.text)
        self.assertEqual(ready_urls, ["https://acme.example/p"])

        site_calls: list[tuple[str, int]] = []

        def fake_audit_site(site, limit=200, store=None):
            site_calls.append((site, limit))
            return {"site": site, "results": ["x"]}

        with patch.object(api_module.site_audit, "audit_site", side_effect=fake_audit_site):
            r_site = self.client.get(
                "/site-audit",
                headers=AUTH,
                params={"site": "  https://acme.example  "},
            )
        self.assertEqual(r_site.status_code, 200, r_site.text)
        self.assertEqual(r_site.json(), {"site": "https://acme.example"})
        self.assertEqual(site_calls, [("https://acme.example", 200)])

    def test_research_serp_features_and_citations_keyword_normalization(self):
        research_calls: list[list[str]] = []

        def fake_research(store, reg, kws, dom, engines, country, **kwargs):
            research_calls.append(list(kws))
            return {"urls_found": 0}

        with patch("search_silo.competitors.research", side_effect=fake_research):
            r_res = self.client.post(
                "/research",
                headers=AUTH,
                json={
                    "own_domain": "  Acme.Example  ",
                    "keywords": ["  Roofing   Cost ", "roofing cost", "   "],
                },
            )
            self.assertEqual(r_res.status_code, 200, r_res.text)
            self.assertEqual(
                self.client.post(
                    "/research",
                    headers=AUTH,
                    json={"own_domain": "  Acme.Example  ", "keywords": ["   "]},
                ).status_code,
                422,
            )
        self.assertEqual(research_calls, [["roofing cost"]])

        sf_calls: list[list[str]] = []

        def fake_sf(store, reg, kws, dom, country):
            sf_calls.append(list(kws))
            return {"ok": True}

        with patch("search_silo.competitors.fetch_serp_features", side_effect=fake_sf):
            r_sf = self.client.post(
                "/serp-features",
                headers=AUTH,
                json={
                    "own_domain": "  Acme.Example  ",
                    "keywords": ["  Roofing   Cost ", "roofing cost"],
                },
            )
            self.assertEqual(r_sf.status_code, 200, r_sf.text)
            self.assertEqual(
                self.client.post(
                    "/serp-features",
                    headers=AUTH,
                    json={"own_domain": "  Acme.Example  ", "keywords": ["   "]},
                ).status_code,
                422,
            )
            with patch.object(api_module.Store, "all_keywords", return_value=["fallback kw"]):
                r_sf_fallback = self.client.post(
                    "/serp-features",
                    headers=AUTH,
                    json={"own_domain": "  Acme.Example  ", "keywords": []},
                )
            self.assertEqual(r_sf_fallback.status_code, 200, r_sf_fallback.text)
        self.assertEqual(sf_calls, [["roofing cost"], ["fallback kw"]])

        cit_calls: list[list[str]] = []

        def fake_cit(store, reg, queries, dom):
            cit_calls.append(list(queries))
            return {"engines": {}}

        with patch("search_silo.ai_visibility.citation_check", side_effect=fake_cit):
            r_cit = self.client.post(
                "/ai/citations",
                headers=AUTH,
                json={
                    "own_domain": "  Acme.Example  ",
                    "queries": ["  Roofing   Cost ", "roofing cost"],
                },
            )
            self.assertEqual(r_cit.status_code, 200, r_cit.text)
            self.assertEqual(
                self.client.post(
                    "/ai/citations",
                    headers=AUTH,
                    json={"own_domain": "  Acme.Example  ", "queries": ["   "]},
                ).status_code,
                422,
            )
        self.assertEqual(cit_calls, [["roofing cost"]])

    def test_oauth_client_and_popup_whitespace_and_case_normalization(self):
        with patch("search_silo.cloud_vault.save_oauth_client") as mock_save:
            self.assertEqual(
                self.client.post(
                    "/silo/providers/oauth-client",
                    headers=AUTH,
                    json={"family": "bing", "client_id": "   ", "client_secret": "   "},
                ).status_code,
                422,
            )
            self.assertEqual(
                self.client.post(
                    "/silo/providers/oauth-client",
                    headers=AUTH,
                    json={"family": "bing", "client_id": "  a  ", "client_secret": "  b  "},
                ).status_code,
                422,
            )
            mock_save.assert_not_called()
            r_client = self.client.post(
                "/silo/providers/oauth-client",
                headers=AUTH,
                json={
                    "family": "bing",
                    "client_id": "  bing-cid-123  ",
                    "client_secret": "  bing-sec-456  ",
                },
            )
            self.assertEqual(r_client.status_code, 200, r_client.text)
            self.assertEqual(
                mock_save.call_args.args[1:],
                ("bing", "bing-cid-123", "bing-sec-456"),
            )

        self.assertEqual(
            self.client.post(
                "/silo/providers/oauth-popup",
                headers=AUTH,
                json={"service": "   "},
            ).status_code,
            422,
        )
        with patch(
            "search_silo.cloud_vault.start_popup_oauth",
            return_value="https://example.test/oauth",
        ) as mock_start:
            r_popup = self.client.post(
                "/silo/providers/oauth-popup",
                headers=AUTH,
                json={"service": "  BING  "},
            )
        self.assertEqual(r_popup.status_code, 200, r_popup.text)
        self.assertEqual(r_popup.json()["service"], "bing")
        self.assertEqual(r_popup.json()["family"], "bing")
        self.assertEqual(r_popup.json()["url"], "https://example.test/oauth")
        self.assertEqual(mock_start.call_args.args[1], "bing")


if __name__ == "__main__":
    unittest.main()

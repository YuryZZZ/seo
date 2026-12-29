"""Tests for Cloud SQL Fernet vault, popup OAuth, multi-provider enrichment, budgets, and page generation."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api as api_module
from search_silo import cloud_vault, http, silo_mapper
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store


class FakeBytesResp:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestEnterpriseVaultAndMulti(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "cloud_silo.db")
        self.saved = {
            k: os.environ.get(k)
            for k in [
                "SEARCH_SILO_DB",
                "SEARCH_SILO_API_TOKEN",
                "SESSION_SECRET_KEY",
                "ALLOWED_GOOGLE_EMAILS",
                "TAVILY_API_KEY",
                "BRAVE_SEARCH_API_KEY",
                "GOOGLE_API_KEY",
                "OPEN_PAGERANK_API_KEY",
                "SERPER_API_KEY",
                "LANGFLOW_URL",
                "DEFAULT_LANGFLOW_FLOW_ID",
            ]
        }
        os.environ["SEARCH_SILO_DB"] = self.db_path
        os.environ["SEARCH_SILO_API_TOKEN"] = "enterprise-test-token"
        os.environ["SESSION_SECRET_KEY"] = "enterprise-session-secret-key"
        os.environ["ALLOWED_GOOGLE_EMAILS"] = "yury.zohan@gmail.com,billinga919@gmail.com"
        self.client = TestClient(api_module.app)
        self.headers = {"X-Silo-Token": "enterprise-test-token"}

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fernet_vault_and_api_key_sync(self):
        st = Store(self.db_path)
        try:
            cipher = cloud_vault.encrypt_value({"token": "top-secret-123"})
            self.assertNotIn("top-secret-123", cipher)
            self.assertEqual(cloud_vault.decrypt_value(cipher), {"token": "top-secret-123"})

            saved = cloud_vault.save_api_keys(st, {"SERPER_API_KEY": "serper-live-xyz", "IGNORED_KEY": "nope"})
            self.assertEqual(saved, ["SERPER_API_KEY"])
            os.environ.pop("SERPER_API_KEY", None)
            loaded = cloud_vault.sync_cloud_credentials_to_env(st)
            self.assertIn("SERPER_API_KEY", loaded)
            self.assertEqual(os.environ.get("SERPER_API_KEY"), "serper-live-xyz")
        finally:
            st.close()

    def test_multi_site_isolation_budgets_and_generated_pages(self):
        # Single shared DB path (simulating single Cloud SQL database `search_silo` with site_domain partitioning)
        st_a = Store(self.db_path, site_domain="alpha.co.uk")
        st_b = Store(self.db_path, site_domain="bravo.co.uk")
        try:
            st_a.save_serp(
                SerpResponse("brave", "brave", "adjudication uk", items=[SerpItem(1, "A1", "https://rival-a.co.uk/p")]),
                "gb",
            )
            st_b.save_serp(
                SerpResponse("brave", "brave", "solar panels uk", items=[SerpItem(1, "B1", "https://rival-b.co.uk/p")]),
                "gb",
            )
            self.assertEqual(len(st_a.latest_snapshot_ids("alpha.co.uk")), 1)
            self.assertEqual(len(st_b.latest_snapshot_ids("bravo.co.uk")), 1)
            self.assertNotEqual(st_a.latest_snapshot_ids("alpha.co.uk"), st_b.latest_snapshot_ids("bravo.co.uk"))

            # Budget cap enforcement
            st_a.set_daily_budget_cap("brave", 2, site_domain="alpha.co.uk")
            ok1, _ = st_a.check_and_consume_budget("brave", calls=1, site_domain="alpha.co.uk")
            ok2, _ = st_a.check_and_consume_budget("brave", calls=1, site_domain="alpha.co.uk")
            ok3, info3 = st_a.check_and_consume_budget("brave", calls=1, site_domain="alpha.co.uk")
            self.assertTrue(ok1)
            self.assertTrue(ok2)
            self.assertFalse(ok3)
            self.assertEqual(info3["calls_used"], 2)
            self.assertEqual(info3["daily_cap"], 2)

            # Generated page persistence isolated per domain
            pid = st_a.save_generated_page(
                "alpha.co.uk",
                "/services/adjudication/",
                "construction adjudication uk",
                "Construction Adjudication Guide",
                "# Construction Adjudication\n\nBLUF direct answer.",
                {"@context": "https://schema.org", "@type": "Service"},
                flow_id="flow-123",
                trace_id="trace-456",
            )
            self.assertGreater(pid, 0)
            self.assertEqual(len(st_a.list_generated_pages("alpha.co.uk")), 1)
            self.assertEqual(len(st_b.list_generated_pages("bravo.co.uk")), 0)
        finally:
            st_a.close()
            st_b.close()

    def test_popup_oauth_endpoints_and_gmail_session_cookie(self):
        # 1. Studio root loads cleanly without forced 302 redirect loop
        r_home = self.client.get("/", follow_redirects=False)
        self.assertEqual(r_home.status_code, 200)
        self.assertIn("Authenticate via Popup", r_home.text)

        # 2. Save Google Web OAuth Client via API
        r_cl = self.client.post(
            "/silo/providers/oauth-client",
            headers=self.headers,
            json={"family": "google", "client_id": "123-web.apps.googleusercontent.com", "client_secret": "gsec-999"},
        )
        self.assertEqual(r_cl.status_code, 200, r_cl.text)

        # 3. Start popup OAuth for Gmail WebUI admin & Google Search Console
        r_pop = self.client.post(
            "/silo/providers/oauth-popup",
            headers=self.headers,
            json={"service": "webui_admin"},
        )
        self.assertEqual(r_pop.status_code, 200, r_pop.text)
        auth_url = r_pop.json()["url"]
        self.assertIn("123-web.apps.googleusercontent.com", auth_url)
        state = [p.split("=", 1)[1] for p in auth_url.split("?", 1)[1].split("&") if p.startswith("state=")][0]
        import urllib.parse
        state = urllib.parse.unquote(state)

        # 4. Complete popup callback for webui_admin -> issues silo_session cookie
        def fake_urlopen(req, timeout=15):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "oauth2.googleapis.com/token" in url:
                return FakeBytesResp({"access_token": "ya29.fake", "expires_in": 3600})
            if "userinfo" in url:
                return FakeBytesResp({"email": "yury.zohan@gmail.com", "name": "Yury", "email_verified": True})
            raise AssertionError(f"Unexpected URL {url}")

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            r_cb = self.client.get("/oauth/google/callback", params={"code": "authcode123", "state": state})
        self.assertEqual(r_cb.status_code, 200, r_cb.text)
        self.assertIn("silo_session", r_cb.cookies)
        self.assertIn("silo-oauth-done", r_cb.text)

        # 5. Authenticated via silo_session cookie alone (no X-Silo-Token header needed!)
        self.client.cookies.set("silo_session", r_cb.cookies["silo_session"])
        r_prov = self.client.get("/silo/providers")
        self.assertEqual(r_prov.status_code, 200, r_prov.text)
        body = r_prov.json()
        self.assertTrue(body["vertex_ai"]["keyless_iam"])
        names = [p["name"] for p in body["providers"]]
        self.assertNotIn("tavily_ai_search", names)
        self.assertNotIn("openai_web_search", names)
        self.assertNotIn("perplexity_sonar", names)

    def test_oauth_service_badges_reflect_api_key_and_ads_env(self):
        keys = ("BING_WEBMASTER_API_KEY", "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID")
        saved = {k: os.environ.get(k) for k in keys}
        try:
            os.environ["BING_WEBMASTER_API_KEY"] = "bing-test-key"
            os.environ.pop("GOOGLE_ADS_DEVELOPER_TOKEN", None)
            os.environ.pop("GOOGLE_ADS_CUSTOMER_ID", None)
            r = self.client.get("/silo/providers", headers=self.headers)
            self.assertEqual(r.status_code, 200, r.text)
            svcs = r.json()["oauth_services"]
            self.assertTrue(svcs["bing"]["connected"])
            self.assertEqual(svcs["bing"]["auth_mode"], "api_key")
            self.assertFalse(svcs["google_ads"]["connected"])
            self.assertNotIn("bing-test-key", r.text)

            os.environ.pop("BING_WEBMASTER_API_KEY", None)
            os.environ["GOOGLE_ADS_DEVELOPER_TOKEN"] = "dev-token"
            os.environ["GOOGLE_ADS_CUSTOMER_ID"] = "1234567890"
            r2 = self.client.get("/silo/providers", headers=self.headers)
            self.assertEqual(r2.status_code, 200, r2.text)
            svcs2 = r2.json()["oauth_services"]
            self.assertFalse(svcs2["bing"]["connected"])
            self.assertEqual(svcs2["bing"]["auth_mode"], "none")
            # Env credentials without a stored Google Ads OAuth token are not connected yet
            self.assertFalse(svcs2["google_ads"]["connected"])
            self.assertNotIn("dev-token", r2.text)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_multi_provider_live_enrichment_and_langflow_page_generation(self):
        os.environ["BRAVE_SEARCH_API_KEY"] = "brave-k"
        os.environ["GOOGLE_API_KEY"] = "g-public-k"
        os.environ["LANGFLOW_URL"] = "https://langflow-v2-30591337479.us-central1.run.app"
        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "e79c95f7-5dba-4b08-b9c6-514447949982"

        orig_transport = http.TRANSPORT
        try:
            def fake_transport(method, url, headers, body, timeout):
                if "api.search.brave.com" in url:
                    return 200, json.dumps({"web": {"results": [{"title": "RICS Guide", "url": "https://rics.org/adj", "description": "d"}]}}).encode()
                if "kgsearch.googleapis.com" in url:
                    return 200, json.dumps({"itemListElement": [{"result": {"name": "Adjudication", "@type": ["Thing"], "description": "Dispute resolution"}}]}).encode()
                if "api.duckduckgo.com" in url:
                    return 200, json.dumps({"Heading": "Adjudication", "AbstractText": "Statutory dispute process", "AbstractURL": "https://en.wikipedia.org/wiki/Adjudication", "RelatedTopics": []}).encode()
                return 200, b"{}"

            http.TRANSPORT = fake_transport
            with patch.object(api_module.reg.gemini, "is_configured", return_value=True), \
                 patch.object(api_module.reg.gemini, "ask", return_value={"answer": "Grounded summary", "citations": ["https://rics.org/adj"], "citation_titles": ["rics.org"]}):
                r_map = self.client.post(
                    "/silo/map",
                    headers=self.headers,
                    json={
                        "services": ["Construction Adjudication"],
                        "own_domain": "costs-and-contracts.co.uk",
                        "brand_name": "Costs & Contracts",
                        "country": "gb",
                        "live_research": True,
                    },
                )
            self.assertEqual(r_map.status_code, 200, r_map.text)
            m = r_map.json()
            used = m["silos"][0]["pillar"]["providers_used"]
            self.assertIn("brave", used)
            self.assertIn("google_knowledge_graph", used)
            self.assertIn("duckduckgo_instant_answer", used)
            self.assertIn("vertex_ai_gemini_grounded", used)

            # Generate full 2027 page via Langflow 1.14.1 mock and verify persistence
            fake_lf = {"outputs": [{"outputs": [{"results": {"message": {"text": "# Construction Adjudication\n\nDirect 50-word BLUF answer.\n\n| Stage | Day |\n|---|---|\n| Notice | Day 1 |"}}}]}]}
            with patch("search_silo.silo_mapper.trigger_langflow", return_value=fake_lf):
                r_gen = self.client.post(
                    "/silo/generate-page",
                    headers=self.headers,
                    json={
                        "own_domain": "costs-and-contracts.co.uk",
                        "service": "Construction Adjudication",
                        "keyword": "construction adjudication uk",
                        "slug": "/services/construction-adjudication/",
                        "title": "Construction Adjudication — Complete Guide",
                        "country": "gb",
                    },
                )
            self.assertEqual(r_gen.status_code, 200, r_gen.text)
            gen = r_gen.json()
            self.assertEqual(gen["backend"], "langflow")
            self.assertIn("BLUF", gen["markdown_body"])

            r_pages = self.client.get("/silo/site/costs-and-contracts.co.uk/pages", headers=self.headers)
            self.assertEqual(r_pages.status_code, 200)
            self.assertEqual(len(r_pages.json()["pages"]), 1)
        finally:
            http.TRANSPORT = orig_transport

    def test_broker_oauth_return_url_matches_broker_rules_and_receives_payload(self):
        import base64
        import urllib.parse
        os.environ["GOOGLE_CLIENT_ID"] = "305665545446-test.apps.googleusercontent.com"
        os.environ["GOOGLE_CLIENT_SECRET"] = "env-secret"
        r = self.client.get("/oauth/start/webui_admin", follow_redirects=False,
                            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "silo.example.run.app"})
        self.assertEqual(r.status_code, 302, r.text)
        loc = r.headers["location"]
        q = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
        self.assertIn("project-collector-oauth-broker", q["redirect_uri"][0])
        self.assertEqual(q["prompt"], ["select_account"])
        body = q["state"][0].rsplit(".", 1)[0]
        st = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        # The broker only accepts exactly /oauth/receive as the return path.
        self.assertTrue(st["return_url"].endswith("/oauth/receive"))
        self.assertNotIn("webui_admin", st["return_url"].split("/oauth/")[1])
        self.assertIn("silo_oauth_svc", r.headers.get("set-cookie", ""))

        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.x"}).encode()).decode()

        def fake_urlopen(req, timeout=15):
            return FakeBytesResp({"email": "someone.else@gmail.com", "name": "Someone"})

        self.client.cookies.set("silo_oauth_svc", "webui_admin", domain="testserver.local")
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            denied = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(denied.status_code, 403, "an email not on the allowlist must be refused")
        self.assertNotIn("silo_session", denied.cookies)

        os.environ["ALLOWED_GOOGLE_EMAILS"] = "someone.else@gmail.com"
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            rr = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(rr.status_code, 200, rr.text)
        self.assertIn("silo_session", rr.cookies)

        os.environ.pop("ALLOWED_GOOGLE_EMAILS", None)
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            open_ok = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(open_ok.status_code, 200, open_ok.text)
        self.assertIn("silo_session", open_ok.cookies, "empty allowlist must allow any verified Google email")
        self.client.cookies.set("silo_session", open_ok.cookies["silo_session"], domain="testserver.local")
        cfg = self.client.get("/ui/config")
        self.assertEqual(cfg.status_code, 200, cfg.text)
        self.assertTrue(cfg.json().get("authenticated"))
        self.assertEqual(cfg.json().get("user_email"), "someone.else@gmail.com")

    def test_fastapi_frontier_llm_fleet_and_unthrottled_chat(self):
        from search_silo import fastapi_llm
        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-secret-key"
        os.environ["STATELESS_LLM_PROXY_URL"] = "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1"
        fastapi_llm._CACHE["models"] = []
        captured_bodies = []

        def fake_urlopen(req, timeout=20):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if url.endswith("/models"):
                return FakeBytesResp({
                    "data": [
                        {"id": "claude-opus-5-5"},
                        {"id": "gpt-6.2-astra"},
                        {"id": "deepseek-v4-pro"},
                        {"id": "kimi-k3.1-pro"},
                        {"id": "legalai-adjudication"},
                        {"id": "gemini-2.5-flash"},
                        {"id": "qwen-image-3.0"},
                    ]
                })
            if url.endswith("/chat/completions"):
                captured_bodies.append(json.loads(req.data.decode("utf-8")))
                return FakeBytesResp({
                    "choices": [{"message": {"content": "Authoritative source: https://www.rics.org/guidance."}}]
                })
            raise AssertionError(f"Unexpected URL {url}")

        try:
            with patch("urllib.request.urlopen", side_effect=fake_urlopen):
                r_models = self.client.get("/silo/models?refresh=true", headers=self.headers)
                self.assertEqual(r_models.status_code, 200, r_models.text)
                models = r_models.json()["models"]
                self.assertIn("claude-opus-5-5", models)
                self.assertIn("gpt-6.2-astra", models)
                self.assertNotIn("legalai-adjudication", models)
                self.assertNotIn("gemini-2.5-flash", models)
                self.assertNotIn("qwen-image-3.0", models)

                os.environ.pop("DEFAULT_LANGFLOW_FLOW_ID", None)
                r_chat = self.client.post(
                    "/silo/chat",
                    headers=self.headers,
                    json={"message": "Audit JCT payment notices", "model": "claude-opus-5-5"},
                )
                self.assertEqual(r_chat.status_code, 200, r_chat.text)
                self.assertEqual(r_chat.json()["backend"], "fastapi_llm_proxy")
                self.assertEqual(r_chat.json()["model"], "claude-opus-5-5")
                self.assertEqual(r_chat.json()["citations"], ["https://www.rics.org/guidance"])
                # Verify L4 gate: max_tokens was NOT passed (zero throttling)
                self.assertNotIn("max_tokens", captured_bodies[0])
        finally:
            os.environ.pop("STATELESS_LLM_PROXY_API_KEY", None)
            os.environ.pop("STATELESS_LLM_PROXY_URL", None)
            fastapi_llm._CACHE["models"] = []


if __name__ == "__main__":
    unittest.main()

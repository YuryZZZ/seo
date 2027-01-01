#!/usr/bin/env python3
"""
Unit & regression tests for:
1. local_search_silo_bridge.py (:8081 Search Silo bridge)
2. local_llm_router.py direct DeepSeek wire mapping & timeout
3. assemble_masterpiece_deliverable.py JSON-LD placeholder rewrite & Next.js canonical
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
APP_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import assemble_masterpiece_deliverable as amd  # noqa: E402
import local_llm_router as llr  # noqa: E402
import local_search_silo_bridge as silo_bridge  # noqa: E402


class TestLocalSearchSiloBridge(unittest.TestCase):
    def test_status_ok_and_offline(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            side_effect=[(200, {"status": "ok"}), (200, {"google": True})],
        ):
            code, body = silo_bridge.dispatch_silo_request("GET", "/v2/silo/status", base_url="http://127.0.0.1:8081")
            self.assertEqual(code, 200)
            self.assertTrue(body["reachable"])
            self.assertEqual(body["providers"], {"google": True})

        with mock.patch.object(silo_bridge, "_http_get_json", return_value=(503, {"error": "refused"})):
            code, body = silo_bridge.dispatch_silo_request("GET", "/v2/silo/status", base_url="http://127.0.0.1:8081")
            self.assertEqual(code, 503)
            self.assertFalse(body["reachable"])

    def test_brief_saves_json_and_sha256(self) -> None:
        sample_brief = {
            "keyword": "jct payment schedule uk",
            "own_domain": "costsandcontracts.co.uk",
            "competitors": [{"url": "https://rival.co.uk/guide"}],
            "data_completeness": {"serp": True},
            "missing_data": [],
        }
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(silo_bridge, "_http_get_json", return_value=(200, sample_brief)):
                code, body = silo_bridge.dispatch_silo_request(
                    "POST",
                    "/v2/silo/brief",
                    {"own_domain": "https://costsandcontracts.co.uk/about", "keyword": "jct payment schedule uk"},
                    state_dir=Path(td),
                    base_url="http://127.0.0.1:8081",
                )
            self.assertEqual(code, 200)
            self.assertEqual(body["own_domain"], "costsandcontracts.co.uk")
            self.assertEqual(body["competitor_count"], 1)
            saved = Path(body["research_brief_path"])
            self.assertTrue(saved.is_file())
            self.assertEqual(hashlib.sha256(saved.read_bytes()).hexdigest(), body["research_brief_sha256"])

    def test_method_and_input_validation(self) -> None:
        code, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/status")
        self.assertEqual(code, 405)
        code, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/brief")
        self.assertEqual(code, 405)
        code, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/brief", {"keyword": "only-kw"})
        self.assertEqual(code, 400)
        code, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/unknown")
        self.assertEqual(code, 404)

    def test_serp_forwards_engines_and_validates(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            return_value=(200, {"data": [{"engine": "google", "results": []}]}),
        ) as patched:
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/serp",
                {
                    "q": "jct payment notice",
                    "country": "gb",
                    "engines": "google,bing",
                    "own_domain": "https://costsandcontracts.co.uk/guide",
                },
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        called_url = patched.call_args[0][0]
        self.assertIn("/serp?", called_url)
        self.assertIn("q=jct+payment+notice", called_url)
        self.assertIn("country=gb", called_url)
        self.assertIn("engines=google%2Cbing", called_url)
        self.assertIn("own_domain=costsandcontracts.co.uk", called_url)

        code_405, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/serp")
        self.assertEqual(code_405, 405)
        code_400, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/serp", {"country": "gb"})
        self.assertEqual(code_400, 400)

    def test_site_audit_forwards_params_and_validates(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            return_value=(200, {"site": "https://costsandcontracts.co.uk", "pages_audited": 12}),
        ) as patched:
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/site-audit",
                {
                    "site": "https://costsandcontracts.co.uk",
                    "limit": 50,
                    "own_domain": "costsandcontracts.co.uk",
                },
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 200)
        self.assertEqual(body["limit"], 50)
        self.assertEqual(body["site_audit"]["pages_audited"], 12)
        called_url = patched.call_args[0][0]
        self.assertIn("/site-audit?", called_url)
        self.assertIn("site=https%3A%2F%2Fcostsandcontracts.co.uk", called_url)
        self.assertIn("limit=50", called_url)
        self.assertIn("own_domain=costsandcontracts.co.uk", called_url)

        code_405, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/site-audit")
        self.assertEqual(code_405, 405)
        code_400, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/site-audit", {"limit": 10})
        self.assertEqual(code_400, 400)
        code_bad_int, _ = silo_bridge.dispatch_silo_request(
            "POST",
            "/v2/silo/site-audit",
            {"site": "https://costsandcontracts.co.uk", "limit": "not-an-int"},
        )
        self.assertEqual(code_bad_int, 400)

    def test_geo2027_forwards_params_and_validates(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            return_value=(200, {"standard": "GEO-2027", "citations": []}),
        ) as patched:
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/geo2027",
                {
                    "own_domain": "https://costsandcontracts.co.uk",
                    "keyword": "smash and grab adjudication",
                    "country": "gb",
                    "top_n": 15,
                },
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 200)
        self.assertEqual(body["geo2027"]["standard"], "GEO-2027")
        called_url = patched.call_args[0][0]
        self.assertIn("/geo/2027?", called_url)
        self.assertIn("own_domain=costsandcontracts.co.uk", called_url)
        self.assertIn("keyword=smash+and+grab+adjudication", called_url)
        self.assertIn("country=gb", called_url)
        self.assertIn("top_n=15", called_url)

        code_405, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/geo2027")
        self.assertEqual(code_405, 405)
        code_400, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/geo2027", {"own_domain": "costsandcontracts.co.uk"})
        self.assertEqual(code_400, 400)

    def test_content_pack_forwards_params_and_validates(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            return_value=(200, {"site_domain": "costsandcontracts.co.uk", "content_briefs": []}),
        ) as patched:
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/content-pack",
                {"own_domain": "https://costsandcontracts.co.uk/home", "country": "gb"},
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 200)
        self.assertEqual(body["own_domain"], "costsandcontracts.co.uk")
        self.assertEqual(body["content_pack"]["site_domain"], "costsandcontracts.co.uk")
        called_url = patched.call_args[0][0]
        self.assertEqual(called_url, "http://127.0.0.1:8081/silo/site/costsandcontracts.co.uk/content-pack?country=gb")

        code_405, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/content-pack")
        self.assertEqual(code_405, 405)
        code_400, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/content-pack", {})
        self.assertEqual(code_400, 400)

    def test_401_guidance_and_zero_secret_leakage(self) -> None:
        import io
        import urllib.error

        secret_tok = "super-secret-silo-token-999"
        err_body = json.dumps({"detail": f"Invalid Bearer {secret_tok}"}).encode("utf-8")
        http_err = urllib.error.HTTPError(
            url="http://127.0.0.1:8081/geo/2027",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=io.BytesIO(err_body),
        )
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/geo2027",
                {
                    "own_domain": "costsandcontracts.co.uk",
                    "keyword": "jct payment notice",
                    "silo_token": secret_tok,
                },
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 401)
        self.assertIn("SEARCH_SILO_API_TOKEN", body["error"])
        self.assertIn(".env.local", body["error"])
        dumped = json.dumps(body)
        self.assertNotIn(secret_tok, dumped)
        self.assertIn("[REDACTED]", dumped)

    def test_serp_routes_params_and_validates(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            return_value=(200, {"data": [{"engine": "google", "results": [{"url": "https://example.co.uk"}]}]}),
        ) as m_get:
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/serp",
                {
                    "q": "jct payment notice",
                    "country": "gb",
                    "engines": "google,bing",
                    "own_domain": "https://costsandcontracts.co.uk/services",
                },
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["query"], "jct payment notice")
        called_url = m_get.call_args.args[0]
        self.assertIn("/serp?", called_url)
        self.assertIn("q=jct+payment+notice", called_url)
        self.assertIn("country=gb", called_url)
        self.assertIn("engines=google%2Cbing", called_url)
        self.assertIn("own_domain=costsandcontracts.co.uk", called_url)

        code, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/serp")
        self.assertEqual(code, 405)
        code, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/serp", {"country": "gb"})
        self.assertEqual(code, 400)
        code, _ = silo_bridge.dispatch_silo_request(
            "POST",
            "/v2/silo/serp",
            {"q": "test", "engines": ["e1", "e2", "e3", "e4", "e5", "e6", "e7", "e8", "e9"]},
        )
        self.assertEqual(code, 400)

    def test_site_audit_routes_params_and_validates(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            return_value=(200, {"pages_audited": 12, "issues": []}),
        ) as m_get:
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/site-audit",
                {
                    "site": "https://costsandcontracts.co.uk",
                    "limit": 50,
                    "own_domain": "costsandcontracts.co.uk",
                },
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["limit"], 50)
        self.assertEqual(body["own_domain"], "costsandcontracts.co.uk")
        called_url = m_get.call_args.args[0]
        self.assertIn("/site-audit?", called_url)
        self.assertIn("site=https%3A%2F%2Fcostsandcontracts.co.uk", called_url)
        self.assertIn("limit=50", called_url)
        self.assertIn("own_domain=costsandcontracts.co.uk", called_url)

        code, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/site-audit")
        self.assertEqual(code, 405)
        code, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/site-audit", {"limit": 10})
        self.assertEqual(code, 400)
        code, _ = silo_bridge.dispatch_silo_request(
            "POST",
            "/v2/silo/site-audit",
            {"site": "https://costsandcontracts.co.uk", "limit": "not-an-int"},
        )
        self.assertEqual(code, 400)

    def test_geo2027_routes_params_and_validates(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            return_value=(200, {"standard": "geo-2027", "entities": ["HGCRA 1996"]}),
        ) as m_get:
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/geo2027",
                {
                    "own_domain": "https://costsandcontracts.co.uk/adjudication",
                    "keyword": "construction adjudication uk",
                    "country": "gb",
                    "top_n": 15,
                },
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["own_domain"], "costsandcontracts.co.uk")
        self.assertEqual(body["geo2027"]["standard"], "geo-2027")
        called_url = m_get.call_args.args[0]
        self.assertIn("/geo/2027?", called_url)
        self.assertIn("own_domain=costsandcontracts.co.uk", called_url)
        self.assertIn("keyword=construction+adjudication+uk", called_url)
        self.assertIn("country=gb", called_url)
        self.assertIn("top_n=15", called_url)

        code, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/geo2027")
        self.assertEqual(code, 405)
        code, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/geo2027", {"own_domain": "costsandcontracts.co.uk"})
        self.assertEqual(code, 400)

    def test_content_pack_routes_params_and_validates(self) -> None:
        with mock.patch.object(
            silo_bridge,
            "_http_get_json",
            return_value=(200, {"site_domain": "costsandcontracts.co.uk", "content_briefs": []}),
        ) as m_get:
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/content-pack",
                {"own_domain": "https://costsandcontracts.co.uk/", "country": "gb"},
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["own_domain"], "costsandcontracts.co.uk")
        called_url = m_get.call_args.args[0]
        self.assertEqual(called_url, "http://127.0.0.1:8081/silo/site/costsandcontracts.co.uk/content-pack?country=gb")

        code, _ = silo_bridge.dispatch_silo_request("GET", "/v2/silo/content-pack")
        self.assertEqual(code, 405)
        code, _ = silo_bridge.dispatch_silo_request("POST", "/v2/silo/content-pack", {})
        self.assertEqual(code, 400)

    def test_401_guidance_and_zero_secret_leakage(self) -> None:
        import io
        import urllib.error

        secret_val = "super-secret-silo-token-999"
        err_body = json.dumps({"detail": f"Invalid token Bearer {secret_val}"}).encode("utf-8")
        http_err = urllib.error.HTTPError(
            url="http://127.0.0.1:8081/geo/2027",
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=io.BytesIO(err_body),
        )
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/geo2027",
                {
                    "own_domain": "costsandcontracts.co.uk",
                    "keyword": "jct payment",
                    "silo_token": secret_val,
                },
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 401)
        self.assertEqual(body["status"], "error")
        self.assertIn("SEARCH_SILO_API_TOKEN", body["error"])
        self.assertIn(".env.local", body["error"])
        dumped = json.dumps(body)
        self.assertNotIn(secret_val, dumped)

        with mock.patch("urllib.request.urlopen", side_effect=ConnectionRefusedError(f"refused with {secret_val}")):
            code, body = silo_bridge.dispatch_silo_request(
                "POST",
                "/v2/silo/content-pack",
                {"own_domain": "costsandcontracts.co.uk", "silo_token": secret_val},
                base_url="http://127.0.0.1:8081",
            )
        self.assertEqual(code, 503)
        self.assertNotIn(secret_val, json.dumps(body))


class TestDirectDeepSeekAndJsonLdCanonicalFixes(unittest.TestCase):
    def test_qwen_token_plan_uses_coding_intl_endpoint(self) -> None:
        router = llr.LocalLLMRouter(env={"QWEN_TOKEN_PLAN_API_KEY": "sk-sp-test-token-plan-123"})
        spec = llr.PROVIDER_SPECS_BY_ID["qwen"]
        url, _, payload = router._build_request(
            spec,
            [{"role": "user", "content": "hi"}],
            model="qwen3.8-max-token-plan",
            temperature=0.2,
            max_tokens=1024,
        )
        self.assertEqual(url, "https://coding-intl.dashscope.aliyuncs.com/v1/chat/completions")
        self.assertEqual(payload["model"], "qwen3.8-max")

    def test_deepseek_direct_wire_model_maps_to_deepseek_chat(self) -> None:
        router = llr.LocalLLMRouter(env={"DEEPSEEK_API_KEY": "sk-test-deepseek-123456"})
        spec = llr.PROVIDER_SPECS_BY_ID["deepseek"]
        _, _, payload = router._build_request(
            spec,
            [{"role": "user", "content": "hi"}],
            model="deepseek-v4-pro",
            temperature=0.2,
            max_tokens=1024,
        )
        self.assertEqual(payload["model"], "deepseek-chat")

    def test_json_ld_rewrites_placeholder_origins_to_real_canonical(self) -> None:
        fields = {
            "L4-910": {
                "json_ld": {
                    "@context": "https://schema.org",
                    "@graph": [
                        {"@type": "Organization", "@id": "https://example.com/#organization", "url": "https://example.com/"},
                        {"@type": "WebPage", "@id": "https://example.com/old#webpage", "url": "https://example.com/old"},
                        {"@type": "Article", "@id": "https://example.org/old#article", "mainEntityOfPage": {"@id": "https://example.net/old#webpage"}},
                    ],
                }
            }
        }
        graph, _, _ = amd.build_json_ld(
            fields,
            "Test Guide",
            "Test description",
            "https://costsandcontracts.co.uk/real-slug",
        )
        dumped = json.dumps(graph)
        self.assertNotIn("example.com", dumped)
        self.assertNotIn("example.org", dumped)
        self.assertNotIn("example.net", dumped)
        self.assertIn("https://costsandcontracts.co.uk/real-slug#webpage", dumped)
        self.assertIn("https://costsandcontracts.co.uk#organization", dumped)

    def test_cms_pack_populates_nextjs_canonical_from_site_base_url(self) -> None:
        row_ctx = {
            "content_type": "informational_blog",
            "fields": {
                "L1-001": "jct payment schedule uk",
                "L4-301": "JCT Payment Schedule UK Guide",
                "L4-302": "Practical UK guide to JCT Design and Build payment dates.",
                "L4-303": "jct-payment-schedule-uk",
                "L4-901": "## Part 01: Intro\n\nPayment schedules govern interim valuations under UK construction contracts.",
            },
        }
        pack = amd.compile_multi_cms_import_pack(
            row_ctx,
            targets=["nextjs_app_router"],
            site_base_url="https://costsandcontracts.co.uk",
        )
        nextjs = pack["payloads"]["nextjs_app_router"]
        self.assertEqual(
            nextjs["metadata"]["alternates"]["canonical"],
            "https://costsandcontracts.co.uk/jct-payment-schedule-uk",
        )
        self.assertEqual(
            nextjs["metadata"]["openGraph"]["url"],
            "https://costsandcontracts.co.uk/jct-payment-schedule-uk",
        )


if __name__ == "__main__":
    unittest.main()

"""Offline malformed-input hardening tests for api.py, store.py, and export_brief.py (TASK-173).

Covers:
1. api.py: _safe_int non-finite/bool/overflow handling, _verify_oauth_browser_state non-ASCII/
   bad-exp/unhashable-service handling, _validate_bing_broker_payload malformed base64/JSON/
   non-string token handling, and checked_domain malformed IPv6 rejection (HTTP 422).
2. store.py: _global_daily_budget_usd and _call_cost_micro_usd NaN/Inf/bool/non-numeric guards,
   save_serp / save_ai_answer malformed IPv6 URL tolerance, and latest_silo_map /
   list_content_briefs / list_generated_pages corrupt SQLite JSON resilience.
3. export_brief.py: _site_domain and _page_key malformed IPv6 / non-string URL tolerance,
   owned_metrics non-finite/string numeric tolerance, and ai_citations malformed domain tolerance.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from search_silo import api as api_module
from search_silo import export_brief
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store


def _sign_state(secret: bytes, payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret, body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


class TestApiMalformedInputHardening(unittest.TestCase):
    def test_safe_int_rejects_bool_nan_inf_and_garbage(self) -> None:
        self.assertEqual(api_module._safe_int(None), 0)
        self.assertEqual(api_module._safe_int(True), 0)
        self.assertEqual(api_module._safe_int(False), 0)
        self.assertEqual(api_module._safe_int(float("nan")), 0)
        self.assertEqual(api_module._safe_int(float("inf")), 0)
        self.assertEqual(api_module._safe_int(float("-inf")), 0)
        self.assertEqual(api_module._safe_int("nan"), 0)
        self.assertEqual(api_module._safe_int("1e400"), 0)
        self.assertEqual(api_module._safe_int("not-a-num"), 0)
        self.assertEqual(api_module._safe_int("42"), 42)
        self.assertEqual(api_module._safe_int(17.9), 17)

    def test_verify_oauth_browser_state_handles_non_ascii_bad_exp_and_unhashable_service(self) -> None:
        with mock.patch.dict(os.environ, {"SEARCH_SILO_API_TOKEN": "test-secret-token"}, clear=False):
            secret = api_module._oauth_state_secret()
            self.assertIsNotNone(secret)
            assert secret is not None

            # Non-ASCII cookie body must return None instead of UnicodeEncodeError
            self.assertIsNone(api_module._verify_oauth_browser_state("héllo.deadbeef"))
            self.assertIsNone(api_module._verify_oauth_browser_state(None))

            # Signed payloads with non-numeric / bool / NaN / Inf exp must be rejected
            for bad_exp in ("not-a-number", True, None, [9999999999]):
                cookie = _sign_state(secret, {"service": "webui_admin", "exp": bad_exp})
                self.assertIsNone(api_module._verify_oauth_browser_state(cookie), f"exp={bad_exp!r}")

            # Non-finite JSON exp (NaN/Infinity) must be rejected
            for raw_exp in ("NaN", "Infinity", "-Infinity"):
                raw = f'{{"service":"webui_admin","exp":{raw_exp}}}'.encode("utf-8")
                body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
                sig = hmac.new(secret, body.encode("ascii"), hashlib.sha256).hexdigest()
                self.assertIsNone(api_module._verify_oauth_browser_state(f"{body}.{sig}"))

            # Unhashable service value must return None instead of TypeError
            cookie_unhashable = _sign_state(secret, {"service": ["webui_admin"], "exp": int(time.time()) + 600})
            self.assertIsNone(api_module._verify_oauth_browser_state(cookie_unhashable))

            # Valid signed state still succeeds
            valid = _sign_state(secret, {"service": "webui_admin", "exp": int(time.time()) + 600})
            parsed = api_module._verify_oauth_browser_state(valid)
            self.assertIsInstance(parsed, dict)
            assert parsed is not None
            self.assertEqual(parsed["service"], "webui_admin")

    def test_validate_bing_broker_payload_rejects_malformed_input_with_value_error(self) -> None:
        for bad in ("", "!!!not-base64!!!", base64.urlsafe_b64encode(b"{bad json").decode("ascii")):
            with self.assertRaises(ValueError):
                api_module._validate_bing_broker_payload(bad)

        non_str_tok = base64.urlsafe_b64encode(json.dumps({"access_token": ["list"]}).encode("utf-8")).decode("ascii")
        with self.assertRaises(ValueError):
            api_module._validate_bing_broker_payload(non_str_tok)

    def test_checked_domain_rejects_malformed_ipv6_with_422(self) -> None:
        from fastapi import HTTPException

        for bad in ("http://[::1", "[::1", "bad..domain.com", "-leading.com", ""):
            with self.assertRaises(HTTPException) as ctx:
                api_module.checked_domain(bad)
            self.assertEqual(ctx.exception.status_code, 422)


class TestStoreMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmp.name) / "test.db")
        self.store = Store(self.db_path, site_domain="acme.example.org")

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_budget_and_cost_helpers_guard_nan_inf_bool_and_garbage(self) -> None:
        from search_silo import store as store_mod

        for bad_env in ("nan", "inf", "-inf", "Infinity", "not-a-float"):
            with mock.patch.dict(os.environ, {"SEARCH_SILO_GLOBAL_DAILY_BUDGET_USD": bad_env}, clear=False):
                self.assertEqual(store_mod._global_daily_budget_usd(), 0.0, f"env={bad_env!r}")

        self.assertEqual(store_mod._call_cost_micro_usd("serper", 1, float("nan")), 0)
        self.assertEqual(store_mod._call_cost_micro_usd("serper", 1, float("inf")), 0)
        self.assertEqual(store_mod._call_cost_micro_usd("serper", 1, float("-inf")), 0)
        self.assertEqual(store_mod._call_cost_micro_usd("serper", 1, True), 0)  # type: ignore[arg-type]
        self.assertEqual(store_mod._call_cost_micro_usd("serper", "bad"), 0)  # type: ignore[arg-type]
        self.assertEqual(store_mod._call_cost_micro_usd("serper", 2, 0.25), 250_000)

    def test_save_serp_and_ai_answer_tolerate_malformed_ipv6_urls(self) -> None:
        resp = SerpResponse(
            query="roof repair",
            engine="google",
            provider="serper",
            status="ok",
            items=[
                SerpItem(position=1, url="http://[::1", title="Broken IPv6", snippet=""),
                SerpItem(position=2, url="https://acme.example.org/roof", title="Valid", snippet=""),
            ],
        )
        sid = self.store.save_serp(resp, country="gb", site_domain="acme.example.org")
        self.assertGreater(sid, 0)
        rows = self.store.query("SELECT position, domain FROM serp_results WHERE snapshot_id=? ORDER BY position", (sid,))
        self.assertEqual(rows[0]["domain"], "")
        self.assertEqual(rows[1]["domain"], "acme.example.org")

        aid = self.store.save_ai_answer(
            query="roof repair",
            engine="perplexity",
            provider="perplexity",
            status="ok",
            answer="ok",
            citations=["http://[::1", "https://acme.example.org/roof"],
            own_domain="acme.example.org",
            site_domain="acme.example.org",
        )
        self.assertGreater(aid, 0)
        crows = self.store.query("SELECT position, domain, is_own FROM ai_citations WHERE answer_id=? ORDER BY position", (aid,))
        self.assertEqual(crows[0]["domain"], "")
        self.assertEqual(crows[0]["is_own"], 0)
        self.assertEqual(crows[1]["domain"], "acme.example.org")
        self.assertEqual(crows[1]["is_own"], 1)

    def test_corrupt_sqlite_json_rows_do_not_crash_readers(self) -> None:
        # Corrupt silo_map_json -> latest_silo_map returns None cleanly
        self.store._exec(
            "INSERT INTO site_silo_maps (site_domain, brand_name, country, schema_version, services_json, silo_map_json, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("acme.example.org", "Acme", "gb", "1.0", "[]", "{corrupt-json", "2026-12-30T00:00:00+00:00"),
        )
        self.store.db.commit()
        self.assertIsNone(self.store.latest_silo_map("acme.example.org"))

        # Corrupt brief_json / geo_2027_json -> list_content_briefs returns {} fallback instead of JSONDecodeError
        self.store._exec(
            "INSERT INTO site_content_briefs (site_domain, keyword, country, slug, brief_json, geo_2027_json, updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("acme.example.org", "roof repair", "gb", "roof-repair", "{bad", "[1,2,3]", "2026-12-30T00:00:00+00:00"),
        )
        self.store.db.commit()
        briefs = self.store.list_content_briefs("acme.example.org")
        self.assertEqual(len(briefs), 1)
        self.assertEqual(briefs[0]["brief"], {})
        self.assertEqual(briefs[0]["geo_2027"], {})

        # Corrupt jsonld_json -> list_generated_pages returns {} fallback
        self.store._exec(
            "INSERT INTO site_generated_pages (site_domain, slug, keyword, title, markdown_body, jsonld_json, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("acme.example.org", "roof-repair", "roof repair", "Roof Repair", "# Body", "{broken", "2026-12-30T00:00:00+00:00"),
        )
        self.store.db.commit()
        pages = self.store.list_generated_pages("acme.example.org")
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]["jsonld"], {})


class TestExportBriefMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmp.name) / "brief.db")
        self.store = Store(self.db_path, site_domain="acme.example.org")

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_site_domain_and_page_key_tolerate_malformed_ipv6_and_non_strings(self) -> None:
        self.assertEqual(export_brief._site_domain("http://[::1"), "")
        self.assertEqual(export_brief._site_domain(None), "")  # type: ignore[arg-type]
        self.assertEqual(export_brief._site_domain("sc-domain:acme.example.org"), "acme.example.org")
        self.assertIsNone(export_brief._page_key("http://[::1"))
        self.assertIsNone(export_brief._page_key(123))  # type: ignore[arg-type]
        self.assertEqual(
            export_brief._page_key("https://acme.example.org/guide/?a=1"),
            ("acme.example.org", "/guide", "a=1"),
        )

    def test_build_brief_tolerates_corrupt_owned_metrics_and_malformed_citation_domains(self) -> None:
        # Insert owned_metrics row with malformed string/NaN numeric values + malformed page URL
        self.store._exec(
            "INSERT INTO owned_metrics (source, site, query, page, start_date, end_date, clicks, impressions, ctr, position, site_domain, pulled_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("gsc", "https://acme.example.org", "roof repair", "http://[::1", "2026-12-01", "2026-12-28",
             "bad-clicks", "NaN", 0.0, "Infinity", "acme.example.org", "2026-12-30T00:00:00+00:00"),
        )
        self.store._exec(
            "INSERT INTO owned_metrics (source, site, query, page, start_date, end_date, clicks, impressions, ctr, position, site_domain, pulled_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("gsc", "https://acme.example.org", "roof repair", "https://acme.example.org/roof", "2026-12-01", "2026-12-28",
             12.0, 100.0, 0.12, 3.5, "acme.example.org", "2026-12-30T00:00:00+00:00"),
        )
        # Insert AI answer with malformed IPv6 citation domain
        self.store._exec(
            "INSERT INTO ai_answers (query, engine, provider, status, answer, fetched_at, site_domain) "
            "VALUES (?,?,?,?,?,?,?)",
            ("roof repair", "perplexity", "perplexity", "ok", "ans", "2026-12-30T00:00:00+00:00", "acme.example.org"),
        )
        aid = self.store.query("SELECT MAX(id) AS id FROM ai_answers")[0]["id"]
        self.store._exec("INSERT INTO ai_citations VALUES (?,?,?,?,?)", (aid, 1, "http://[::1", "http://[::1", 0))
        self.store._exec("INSERT INTO ai_citations VALUES (?,?,?,?,?)", (aid, 2, "https://acme.example.org/roof", "acme.example.org", 1))
        self.store.db.commit()

        brief = export_brief.keyword_brief(self.store, "roof repair", "acme.example.org", site_domain="acme.example.org")
        self.assertEqual(brief["own"]["search_console"]["clicks"], 12.0)
        self.assertEqual(brief["own"]["search_console"]["impressions"], 100.0)
        self.assertEqual(brief["own"]["search_console"]["avg_position"], 3.5)
        self.assertTrue(brief["ai_citations"]["perplexity"]["own_cited"])
        # Ensure strict JSON serialization succeeds (allow_nan=False)
        json.dumps(brief, allow_nan=False)


if __name__ == "__main__":
    unittest.main()

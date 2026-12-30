"""Hardening regression tests for report_html, ai_visibility, competitors, and silo_mapper (TASK-159).

Covers NaN/Inf/OverflowError/non-numeric formatting guards, malformed/invalid IPv6 URL
parsing guards, and malformed JSON/float payload handling (100% offline, zero network/GCP)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)
import io
import json
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from search_silo import ai_visibility, competitors, page_audit, report_html, silo_mapper
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store


class TestReportHtmlHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"))

    def tearDown(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_numeric_formatters_guard_nan_inf_overflow_and_bad_strings(self) -> None:
        bad_values = [
            None,
            float("nan"),
            float("inf"),
            float("-inf"),
            "nan",
            "NaN",
            "inf",
            "-Infinity",
            "not-a-number",
            "",
            "   ",
            True,
            False,
            10**400,
            {"x": 1},
            [1, 2],
        ]
        for val in bad_values:
            self.assertEqual(report_html._num(val), "&mdash;", f"_num({val!r})")
            self.assertEqual(report_html._dec1(val), "&mdash;", f"_dec1({val!r})")
            self.assertEqual(report_html._vis(val), "&mdash;", f"_vis({val!r})")
            self.assertEqual(report_html._share(val), "&mdash;", f"_share({val!r})")

        # 1e308 is finite, but 1e308 * 100 overflows to inf in _share
        self.assertEqual(report_html._share(1e308), "&mdash;")

        # Valid finite values preserve exact formatting
        self.assertEqual(report_html._num(1234.6), "1,235")
        self.assertEqual(report_html._num(0), "0")
        self.assertEqual(report_html._dec1(3.45), "3.5")
        self.assertEqual(report_html._vis(1.25), "1.25")
        self.assertEqual(report_html._share(0.5), "50.0%")

    def test_build_report_tolerates_malformed_db_values_and_ipv6_sites(self) -> None:
        self.store._exec(
            "INSERT INTO owned_metrics(source, site, start_date, end_date, query, clicks, impressions, pulled_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("gsc", "http://[::1", "2026-12-01", "2026-12-07", "bad site", 10, 100, "2026-12-08T00:00:00Z"),
        )
        self.store._exec(
            "INSERT INTO owned_metrics(source, site, start_date, end_date, query, clicks, impressions, pulled_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("gsc", "https://acme.example/", "2026-12-01", "2026-12-07", "solar", 25, 500, "2026-12-08T00:00:00Z"),
        )
        self.store._exec(
            "INSERT INTO serp_snapshots(keyword, country, engine, provider, status, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("solar", "gb", "brave", "brave", "ok", "2026-12-08T00:00:00Z"),
        )
        sid = self.store.query("SELECT MAX(id) AS id FROM serp_snapshots")[0]["id"]
        self.store._exec(
            "INSERT INTO serp_results(snapshot_id, position, url, domain, title, snippet) VALUES (?, ?, ?, ?, ?, ?)",
            (sid, 1, "https://rival.example/solar", "rival.example", "Rival", ""),
        )
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            ("https://rival.example/solar", "rival.example", "ok", "{corrupt json", "2026-12-08T00:00:00Z"),
        )
        self.store._exec(
            "INSERT INTO domain_metrics(domain, source, metric, value, fetched_at) VALUES (?, ?, ?, ?, ?)",
            ("rival.example", "open_pagerank", "page_rank_decimal", float("nan"), "2026-12-08T00:00:00Z"),
        )

        html_doc = report_html.build_report(self.store, "acme.example")
        self.assertIn("Search report: acme.example", html_doc)
        self.assertNotIn(">nan<", html_doc.lower())
        self.assertNotIn(">inf<", html_doc.lower())

        # Malformed own_domain does not crash build_report
        bad_doc = report_html.build_report(self.store, "http://[::1")
        self.assertIn("<!DOCTYPE html>", bad_doc)


class TestAiVisibilityHardening(unittest.TestCase):
    def test_root_guards_malformed_and_invalid_ipv6_urls(self) -> None:
        self.assertEqual(ai_visibility._root("example.com"), "https://example.com")
        self.assertEqual(ai_visibility._root("https://example.com/a/b"), "https://example.com")
        for bad in (
            "http://[::1",
            "https://[::1:bad/path",
            "[::1",
            "https://example.com:99999",
            "file:///etc/passwd",
            "",
            "   ",
            None,
        ):
            self.assertEqual(ai_visibility._root(bad), "", f"_root({bad!r})")

    def test_check_llms_txt_and_crawler_access_handle_invalid_ipv6(self) -> None:
        called: list[str] = []

        def _fail_fetch(url: str):
            called.append(url)
            raise AssertionError(f"FETCH must not be called for malformed URL: {url}")

        with patch.object(page_audit, "FETCH", side_effect=_fail_fetch):
            llms = ai_visibility.check_llms_txt("http://[::1")
            self.assertEqual(llms["site"], "")
            self.assertFalse(llms["llms_txt"])
            self.assertFalse(llms["llms_full_txt"])

            crawler = ai_visibility.ai_crawler_access("http://[::1")
            self.assertEqual(crawler["status"], "blocked_unsafe_url")
            self.assertEqual(crawler["site"], "")

            file_res = ai_visibility.ai_crawler_access("file:///etc/passwd")
            self.assertEqual(file_res["status"], "blocked_unsafe_url")
        self.assertEqual(called, [])

    def test_ai_readiness_handles_malformed_canonical_final_and_input_urls(self) -> None:
        fake_audit = {
            "status": "ok",
            "word_count": 450,
            "robots_meta": "index,follow",
            "final_url": "http://[::1",
            "canonical": "https://[::1:bad",
            "schema_types": ["Article"],
            "deprecated_schema_types": [],
            "entity_anchor_types": ["Organization"],
            "same_as_links": [],
            "has_author": True,
            "date_modified": "2026-12-01",
            "h2_count": 4,
            "passages": {"extractability_ratio": 0.6, "extractable_sections": 3, "section_count": 5, "fact_signals": 4},
        }
        with patch.object(ai_visibility, "audit_url", return_value=fake_audit):
            res = ai_visibility.ai_readiness("https://example.com/guide")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["total"], 11)

        with patch.object(ai_visibility, "audit_url", side_effect=ValueError("Invalid IPv6 URL")):
            bad_res = ai_visibility.ai_readiness("http://[::1")
        self.assertEqual(bad_res["status"], "invalid_url")
        self.assertEqual(bad_res["checks"], [])

    def test_citation_domains_and_brand_mentioned_with_malformed_ipv6(self) -> None:
        doms = ai_visibility.citation_domains(["http://[::1", "https://www.valid.example/page", ""])
        self.assertEqual(doms, ["", "valid.example", ""])
        self.assertFalse(ai_visibility.brand_mentioned("Any normal answer text", "http://[::1"))
        self.assertFalse(ai_visibility.brand_mentioned("Any normal answer text", ""))


class TestCompetitorsHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"))

    def tearDown(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_latest_audit_guards_corrupt_and_non_dict_json(self) -> None:
        for idx, raw in enumerate(["{bad json", "[1, 2, 3]", "null", "42", "", "   "]):
            url = f"https://example.com/bad-{idx}"
            self.store._exec(
                "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
                (url, "example.com", "ok", raw, "2026-12-08T00:00:00Z"),
            )
            self.assertIsNone(competitors._latest_audit(self.store, url), f"raw={raw!r}")

        # Non-string / None data_json returned from a custom/corrupted store row
        fake_store = SimpleNamespace(query=lambda sql, params=(): [{"data_json": None}])
        self.assertIsNone(competitors._latest_audit(fake_store, "https://example.com/none"))

        valid_url = "https://example.com/good"
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (valid_url, "example.com", "ok", json.dumps({"word_count": 900}), "2026-12-08T00:00:00Z"),
        )
        self.assertEqual(competitors._latest_audit(self.store, valid_url), {"word_count": 900})

    def test_keyword_gaps_and_leaderboard_handle_malformed_audits_and_positions(self) -> None:
        self.store._exec(
            "INSERT INTO serp_snapshots(keyword, country, engine, provider, status, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("heat pumps", "gb", "brave", "brave", "ok", "2026-12-08T00:00:00Z"),
        )
        sid = self.store.query("SELECT MAX(id) AS id FROM serp_snapshots")[0]["id"]
        rows = [
            (0, "https://zero-pos.example/z", "zero-pos.example"),
            (1, "https://rival-corrupt.example/a", "rival-corrupt.example"),
            (2, "https://rival-weird.example/b", "rival-weird.example"),
            (3, "https://rival-good.example/c", "rival-good.example"),
            (4, "https://own.example/p", "own.example"),
        ]
        for pos, url, dom in rows:
            self.store._exec(
                "INSERT INTO serp_results(snapshot_id, position, url, domain, title, snippet) VALUES (?, ?, ?, ?, ?, ?)",
                (sid, pos, url, dom, "T", ""),
            )
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            ("https://rival-corrupt.example/a", "rival-corrupt.example", "ok", "{broken", "2026-12-08T00:00:00Z"),
        )
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (
                "https://rival-weird.example/b",
                "rival-weird.example",
                "ok",
                '{"word_count": NaN, "h2_count": "many", "schema_types": [{"@type": "Article"}, 99, "Service"]}',
                "2026-12-08T00:00:00Z",
            ),
        )
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (
                "https://rival-good.example/c",
                "rival-good.example",
                "ok",
                json.dumps({"word_count": 2000, "h2_count": 8, "schema_types": ["Service"], "has_author": True}),
                "2026-12-08T00:00:00Z",
            ),
        )
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (
                "https://own.example/p",
                "own.example",
                "ok",
                json.dumps({"word_count": "invalid", "h2_count": 2, "schema_types": 12345}),
                "2026-12-08T00:00:00Z",
            ),
        )

        # Position 0 row must not trigger ZeroDivisionError
        board = competitors.leaderboard(self.store, "own.example")
        self.assertTrue(all(r["domain"] != "zero-pos.example" for r in board))
        json.dumps(board, allow_nan=False)

        gaps = competitors.keyword_gaps(self.store, "own.example")
        self.assertEqual(len(gaps), 1)
        json.dumps(gaps, allow_nan=False)
        self.assertEqual(gaps[0]["competitor_pages_measured"], 2)
        self.assertEqual(gaps[0]["benchmark"]["word_count"], 1000)

        # Malformed own_domain does not crash full_report
        fr = competitors.full_report(self.store, "http://[::1")
        self.assertEqual(fr["own_domain"], "")

    def test_fetch_backlinks_guards_malformed_float_payloads(self) -> None:
        fake_backlinks = SimpleNamespace(
            summaries=lambda domains: {
                "results": [
                    "not-a-dict",
                    {"domain": ""},
                    {
                        "domain": "acme.example",
                        "backlinks": "not-a-number",
                        "referring_domains": float("nan"),
                        "referring_main_domains": float("inf"),
                        "rank": True,
                        "spam_score": 10**400,
                    },
                    {
                        "domain": "valid.example",
                        "backlinks": "42",
                        "referring_domains": 15,
                        "rank": None,
                    },
                ],
                "failed": [],
            }
        )
        fake_reg = SimpleNamespace(backlinks=fake_backlinks)
        res = competitors.fetch_backlinks(self.store, fake_reg, "acme.example")
        self.assertEqual(res["saved"], 2)

        saved_rows = self.store.query("SELECT domain, metric, value FROM domain_metrics ORDER BY domain, metric")
        self.assertEqual(
            saved_rows,
            [
                {"domain": "valid.example", "metric": "backlinks", "value": 42.0},
                {"domain": "valid.example", "metric": "referring_domains", "value": 15.0},
            ],
        )


class TestSiloMapperHardening(unittest.TestCase):
    def test_trigger_langflow_rejects_malformed_ipv6_base_url(self) -> None:
        for bad_url in ("http://[::1", "https://[::1:bad", "https://svc.a.run.app:99999"):
            with self.assertRaises(ValueError):
                silo_mapper.trigger_langflow("flow-1", "hi", langflow_url=bad_url)

    def test_trigger_langflow_skips_malformed_ipv6_in_allowed_hosts_env(self) -> None:
        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        env = {
            "ALLOWED_EGRESS_HOSTS": "https://[::1,http://bad:99999,[::1,127.0.0.1:7860",
            "K_SERVICE": "",
            "CLOUD_RUN_JOB": "",
            "SEARCH_SILO_ENV": "development",
        }
        with patch.dict(os.environ, env, clear=False), patch.object(
            silo_mapper.http,
            "urlopen_no_redirect",
            return_value=_FakeResp(b'{"result":"ok"}'),
        ):
            res = silo_mapper.trigger_langflow(
                "flow-1",
                "hello",
                langflow_url="http://127.0.0.1:7860",
                api_key="test-key",
            )
        self.assertEqual(res, {"result": "ok"})

    def test_build_silo_map_handles_malformed_ipv6_own_domain(self) -> None:
        silo = silo_mapper.build_silo_map(["heat pump servicing"], own_domain="http://[::1")
        self.assertIsNone(silo["site"]["own_domain"])
        self.assertTrue(silo["warnings"])
        json.dumps(silo, allow_nan=False)


if __name__ == "__main__":
    unittest.main()

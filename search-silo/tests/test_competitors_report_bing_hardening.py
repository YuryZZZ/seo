"""Offline regression tests for TASK-154 hardening in competitors.py, report_html.py, and providers/bing.py."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import math
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from search_silo import competitors, http, report_html
from search_silo.models import SerpItem, SerpResponse
from search_silo.providers import bing as bing_mod
from search_silo.store import Store


class TestCompetitorsHardeningTask154(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"))

    def tearDown(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_latest_audit_returns_none_on_malformed_or_non_dict_json(self) -> None:
        bad_payloads = [
            "{not valid json",
            "[1, 2, 3]",
            "null",
            "42",
            '"just a string"',
            "true",
            "",
            "   ",
        ]
        for idx, raw in enumerate(bad_payloads):
            url = f"https://example.com/bad-{idx}"
            self.store._exec(
                "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
                (url, "example.com", "ok", raw, "2026-12-30T00:00:00Z"),
            )
            self.assertIsNone(competitors._latest_audit(self.store, url), f"raw={raw!r}")

        # Non-string, invalid UTF-8 bytes, None, and non-dict rows from a custom store
        for fake_rows in (
            [{"data_json": None}],
            [{"data_json": 12345}],
            [{"data_json": b"\xff\xfe"}],
            ["not-a-dict-row"],
        ):
            fake_store = SimpleNamespace(query=lambda sql, params=(), r=fake_rows: r)
            self.assertIsNone(competitors._latest_audit(fake_store, "https://example.com/custom"))

        # Valid dict JSON still loads cleanly
        ok_url = "https://example.com/valid"
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (ok_url, "example.com", "ok", json.dumps({"word_count": 1200}), "2026-12-30T00:00:00Z"),
        )
        self.assertEqual(competitors._latest_audit(self.store, ok_url), {"word_count": 1200})

    def test_leaderboard_ignores_zero_negative_bool_non_finite_and_non_numeric_positions(self) -> None:
        fake_rows = [
            {"keyword": "kw", "engine": "google", "country": "gb", "position": 0, "url": "https://zero.example/a", "domain": "zero.example", "title": "z"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": -2, "url": "https://neg.example/a", "domain": "neg.example", "title": "n"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": True, "url": "https://boolt.example/a", "domain": "boolt.example", "title": "bt"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": False, "url": "https://boolf.example/a", "domain": "boolf.example", "title": "bf"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": float("nan"), "url": "https://nan.example/a", "domain": "nan.example", "title": "nan"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": float("inf"), "url": "https://inf.example/a", "domain": "inf.example", "title": "inf"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": "first", "url": "https://str.example/a", "domain": "str.example", "title": "s"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": None, "url": "https://none.example/a", "domain": "none.example", "title": "none"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": 1e-320, "url": "https://subnormal.example/a", "domain": "subnormal.example", "title": "sub"},
            {"keyword": "kw", "engine": "google", "country": "gb", "position": 2, "url": "https://valid.example/a", "domain": "valid.example", "title": "v"},
        ]
        with mock.patch.object(competitors, "_latest_results", return_value=fake_rows):
            board = competitors.leaderboard(self.store, "own.example", top_n=10, country="gb")

        self.assertEqual([r["domain"] for r in board], ["valid.example"])
        self.assertEqual(board[0]["visibility"], 0.5)
        self.assertEqual(board[0]["avg_position"], 2.0)
        json.dumps(board, allow_nan=False)

    def test_keyword_gaps_handles_malformed_metrics_schema_types_and_positions(self) -> None:
        fake_results = [
            {"keyword": "solar panels", "engine": "google", "country": "gb", "position": 0, "url": "https://zero.example/s", "domain": "zero.example", "title": "z"},
            {"keyword": "solar panels", "engine": "google", "country": "gb", "position": "bad-pos", "url": "https://badpos.example/s", "domain": "badpos.example", "title": "bp"},
            {"keyword": "solar panels", "engine": "google", "country": "gb", "position": True, "url": "https://boolpos.example/s", "domain": "boolpos.example", "title": "bool"},
            {"keyword": "solar panels", "engine": "google", "country": "gb", "position": None, "url": "https://own.example/bad", "domain": "own.example", "title": "own-bad"},
            {"keyword": "solar panels", "engine": "google", "country": "gb", "position": 1, "url": "https://rival-str-schema.example/s", "domain": "rival-str-schema.example", "title": "r1"},
            {"keyword": "solar panels", "engine": "google", "country": "gb", "position": 2, "url": "https://rival-none-schema.example/s", "domain": "rival-none-schema.example", "title": "r2"},
            {"keyword": "solar panels", "engine": "google", "country": "gb", "position": 3, "url": "https://rival-good.example/s", "domain": "rival-good.example", "title": "r3"},
            {"keyword": "solar panels", "engine": "google", "country": "gb", "position": 4, "url": "https://own.example/s", "domain": "own.example", "title": "own"},
        ]

        audits = {
            "https://rival-str-schema.example/s": {
                "word_count": "not-a-number",
                "h2_count": [1, 2],
                "h3_count": True,
                "images": float("nan"),
                "internal_links": float("inf"),
                "external_links": float("-inf"),
                "tables": 10**400,
                "lists": {"k": 1},
                "videos": False,
                # String MUST NOT be iterated into single characters 'A', 'r', 't', ...
                "schema_types": "Article",
            },
            "https://rival-none-schema.example/s": {
                "word_count": 1500,
                "h2_count": 6,
                "schema_types": None,
                "has_author": True,
            },
            "https://rival-good.example/s": {
                "word_count": 2000,
                "h2_count": 8,
                "schema_types": ["Article", 42, None, {"@type": "Bad"}, "FAQPage"],
                "has_author": True,
            },
            "https://own.example/s": {
                "word_count": "bad",
                "h2_count": True,
                "schema_types": "Article",
                "has_author": False,
            },
        }
        # Also verify tuple/set are rejected by _safe_str_list (must be list)
        self.assertEqual(competitors._safe_str_list(("Article",)), [])
        self.assertEqual(competitors._safe_str_list({"Article"}), [])
        self.assertEqual(competitors._safe_str_list("Article"), [])
        self.assertEqual(competitors._safe_str_list(None), [])
        self.assertEqual(competitors._safe_str_list(["Article", 1, None, "FAQPage"]), ["Article", "FAQPage"])

        with mock.patch.object(competitors, "_latest_results", return_value=fake_results), \
             mock.patch.object(competitors, "_latest_audit", side_effect=lambda _s, u: audits.get(u)):
            gaps = competitors.keyword_gaps(self.store, "own.example", top_n=10, country="gb")

        self.assertEqual(len(gaps), 1)
        g = gaps[0]
        self.assertEqual(g["own_positions"], {"google": 4})
        self.assertEqual(g["competitor_pages_measured"], 3)
        # Single-character split of "Article" must never appear in common_schema_types
        self.assertNotIn("A", g["benchmark"]["common_schema_types"])
        self.assertNotIn("r", g["benchmark"]["common_schema_types"])
        # All benchmark numeric values are finite and JSON-serializable without NaN/Inf
        for m in competitors.COMPARE:
            self.assertTrue(math.isfinite(g["benchmark"][m]), m)
        json.dumps(gaps, allow_nan=False)


class TestReportHtmlHardeningTask154(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "multi.db")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_formatters_render_mdash_on_non_finite_bool_and_unparseable_values(self) -> None:
        invalid = [
            None,
            True,
            False,
            float("nan"),
            float("inf"),
            float("-inf"),
            "NaN",
            "Infinity",
            "-inf",
            "not-a-number",
            "",
            10**400,
            [],
            {},
        ]
        for val in invalid:
            self.assertEqual(report_html._num(val), "&mdash;", repr(val))
            self.assertEqual(report_html._dec1(val), "&mdash;", repr(val))
            self.assertEqual(report_html._vis(val), "&mdash;", repr(val))
            self.assertEqual(report_html._share(val), "&mdash;", repr(val))

        self.assertEqual(report_html._share(1e308), "&mdash;")
        self.assertEqual(report_html._num(1234), "1,234")
        self.assertEqual(report_html._dec1(2.34), "2.3")
        self.assertEqual(report_html._vis(1.5), "1.50")
        self.assertEqual(report_html._share(0.25), "25.0%")

    def test_latest_engines_by_keyword_and_build_report_isolate_tenants(self) -> None:
        alpha = Store(self.db_path, site_domain="alpha.example")
        bravo = Store(self.db_path, site_domain="bravo.example")
        try:
            alpha.add_keywords(["solar panels"], "gb", "research")
            alpha.save_serp(
                SerpResponse(
                    engine="google",
                    provider="serper",
                    query="solar panels",
                    status="ok",
                    items=[
                        SerpItem(1, "Alpha Rival", "https://alpha-rival.example/solar"),
                        SerpItem(2, "Alpha Own", "https://alpha.example/solar"),
                    ],
                ),
                "gb",
            )
            bravo.add_keywords(["solar panels"], "gb", "research")
            bravo.save_serp(
                SerpResponse(
                    engine="bing",
                    provider="serpapi",
                    query="solar panels",
                    status="ok",
                    items=[
                        SerpItem(1, "Bravo Rival", "https://bravo-rival.example/solar"),
                    ],
                ),
                "gb",
            )

            # Verify _latest_engines_by_keyword forwards site_domain=store.scope_domain()
            with mock.patch.object(
                competitors, "_latest_results", wraps=competitors._latest_results
            ) as spy:
                engines_alpha = report_html._latest_engines_by_keyword(alpha, "gb")
                self.assertEqual(engines_alpha, {("solar panels", "gb"): ["google"]})
                spy.assert_called_once_with(alpha, "gb", site_domain="alpha.example")

            engines_bravo = report_html._latest_engines_by_keyword(bravo, "gb")
            self.assertEqual(engines_bravo, {("solar panels", "gb"): ["bing"]})

            # Full HTML report for alpha must not leak bravo's bing engine or bravo-rival domain
            html_alpha = report_html.build_report(alpha, "alpha.example", top_n=10, country="gb")
            self.assertIn("google: 2", html_alpha)
            self.assertNotIn("bing: not in top", html_alpha)
            self.assertNotIn("bravo-rival.example", html_alpha)
            self.assertIn("alpha-rival.example", html_alpha)
        finally:
            alpha.close()
            bravo.close()

    def test_keyword_gaps_html_handles_malformed_positions_and_detail(self) -> None:
        gaps = [
            {
                "keyword": "solar panels",
                "country": "gb",
                "own_positions": {"google": "bad", "bing": True, "brave": float("nan")},
                "benchmark": {"word_count": 1000},
                "gaps": [{"issue": "schema_types_missing", "detail": None}],
            }
        ]
        html_out = report_html._keyword_gaps(
            gaps,
            {("solar panels", "gb"): ["bing", "brave", "google"]},
            {},
            top_n=10,
            own="alpha.example",
        )
        self.assertIn("google: not in top 10", html_out)
        self.assertIn("bing: not in top 10", html_out)
        self.assertIn("brave: not in top 10", html_out)


class TestBingAndIndexNowHardeningTask154(unittest.TestCase):
    def setUp(self) -> None:
        self.saved_env = {
            k: os.environ.pop(k, None)
            for k in ("BING_WEBMASTER_API_KEY", "INDEXNOW_KEY")
        }
        self.orig_transport = http.TRANSPORT
        self.orig_sleep = http.SLEEP
        self.orig_token_source = bing_mod.TOKEN_SOURCE
        http.SLEEP = lambda _s: None
        bing_mod.TOKEN_SOURCE = None

    def tearDown(self) -> None:
        http.TRANSPORT = self.orig_transport
        http.SLEEP = self.orig_sleep
        bing_mod.TOKEN_SOURCE = self.orig_token_source
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_date_handles_extreme_negative_overflow_and_invalid_timestamps(self) -> None:
        extreme_values = [
            "/Date(99999999999999999999)/",
            "/Date(-99999999999999999999)/",
            "/Date(" + "9" * 500 + ")/",
            "/Date(" + "9" * 5000 + ")/",
        ]
        for raw in extreme_values:
            self.assertEqual(bing_mod._date(raw), raw)

        # Pre-1970 negative timestamp must not crash on Windows
        pre_epoch = bing_mod._date("/Date(-86400000)/")
        self.assertIsInstance(pre_epoch, str)
        self.assertTrue(pre_epoch in ("1969-12-31", "/Date(-86400000)/"))

        # Valid Bing /Date(...)/ formats (with and without offset)
        self.assertEqual(bing_mod._date("/Date(1704067200000)/"), "2024-01-01")
        self.assertEqual(bing_mod._date("/Date(1704067200000-0800)/"), "2024-01-01")
        self.assertEqual(bing_mod._date(None), "")
        self.assertEqual(bing_mod._date("2024-01-02"), "2024-01-02")

    def test_rows_and_rank_and_traffic_coerce_bad_metrics_and_ctr_overflow(self) -> None:
        os.environ["BING_WEBMASTER_API_KEY"] = "test-bing-key"
        payload = {
            "d": [
                "not-a-dict",
                {
                    "Query": None,
                    "Date": "/Date(99999999999999999999)/",
                    "Impressions": None,
                    "Clicks": "not-a-number",
                    "AvgImpressionPosition": False,
                },
                {
                    "Query": "overflow ctr",
                    "Date": "/Date(1704067200000)/",
                    "Impressions": 1e-300,
                    "Clicks": 1e308,
                    "AvgImpressionPosition": "NaN",
                },
                {
                    "Query": "bad floats",
                    "Date": "/Date(1704067200000)/",
                    "Impressions": "inf",
                    "Clicks": "-inf",
                    "AvgImpressionPosition": "bad",
                },
                {
                    "Query": "valid query",
                    "Date": "/Date(1704067200000)/",
                    "Impressions": "250",
                    "Clicks": "25",
                    "AvgImpressionPosition": "3.5",
                },
            ]
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(payload).encode())
        bwt = bing_mod.BingWebmaster()

        q_rows = bwt.query_stats("https://example.com/")
        self.assertEqual(len(q_rows), 4)
        self.assertEqual(q_rows[0].keys["query"], "")
        self.assertEqual(q_rows[0].impressions, 0.0)
        self.assertEqual(q_rows[0].clicks, 0.0)
        self.assertEqual(q_rows[0].ctr, 0.0)
        self.assertIsNone(q_rows[0].position)

        # Overflowed CTR is coerced to 0.0 (finite)
        self.assertEqual(q_rows[1].ctr, 0.0)
        self.assertIsNone(q_rows[1].position)

        # Inf/-Inf metrics coerce to 0.0
        self.assertEqual(q_rows[2].impressions, 0.0)
        self.assertEqual(q_rows[2].clicks, 0.0)
        self.assertEqual(q_rows[2].ctr, 0.0)
        self.assertIsNone(q_rows[2].position)

        # Valid row preserved
        self.assertEqual(q_rows[3].keys["query"], "valid query")
        self.assertEqual(q_rows[3].impressions, 250.0)
        self.assertEqual(q_rows[3].clicks, 25.0)
        self.assertAlmostEqual(q_rows[3].ctr, 0.1)
        self.assertAlmostEqual(q_rows[3].position or 0.0, 3.5)

        rt_rows = bwt.rank_and_traffic("https://example.com/")
        self.assertEqual(len(rt_rows), 4)
        for r in rt_rows:
            self.assertTrue(math.isfinite(r.clicks))
            self.assertTrue(math.isfinite(r.impressions))
            self.assertTrue(math.isfinite(r.ctr))

    def test_indexnow_submit_rejects_relative_hostless_non_http_and_bad_port_urls(self) -> None:
        os.environ["INDEXNOW_KEY"] = "test-indexnow-key"
        sent: list[tuple[str, bytes | None]] = []

        def fake_transport(method, url, headers, body, timeout):
            sent.append((url, body))
            return (200, b"{}")

        http.TRANSPORT = fake_transport
        idx = bing_mod.IndexNow()

        bad_batches = [
            [],
            ["/relative/path"],
            ["relative-no-slash.html"],
            ["https:///no-host"],
            ["https://:80/no-hostname"],
            ["https://user@/no-hostname"],
            ["https://example.com:99999/bad-port"],
            ["https://bad host.example/space"],
            ["ftp://example.com/file"],
            ["javascript:alert(1)"],
            ["file:///etc/passwd"],
            ["http://[::1/bad-ipv6"],
            [None],
            [123],
            ["https://example.com/a", "https://other.example/b"],
            ["https://example.com/a", "/relative-second"],
        ]
        for batch in bad_batches:
            with self.assertRaises(ValueError, msg=f"batch={batch!r}"):
                idx.submit(batch)  # type: ignore[arg-type]

        # Invalid key_location is also rejected before sending
        for bad_kl in ("/key.txt", "ftp://example.com/key.txt", "https://:443/key.txt"):
            with self.assertRaises(ValueError, msg=f"key_location={bad_kl!r}"):
                idx.submit(["https://example.com/a"], key_location=bad_kl)

        self.assertEqual(sent, [])

        # Valid http/https URLs sharing one host succeed
        res = idx.submit(
            ["https://example.com/a", "https://example.com/b"],
            key_location="https://example.com/test-indexnow-key.txt",
        )
        self.assertEqual(res, {"host": "example.com", "submitted": 2})
        self.assertEqual(len(sent), 1)
        posted = json.loads((sent[0][1] or b"{}").decode("utf-8"))
        self.assertEqual(posted["host"], "example.com")
        self.assertEqual(posted["keyLocation"], "https://example.com/test-indexnow-key.txt")


if __name__ == "__main__":
    unittest.main()

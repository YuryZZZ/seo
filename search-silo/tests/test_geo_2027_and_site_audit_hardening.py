"""Hardening regression tests for geo_2027 and site_audit.
Covers malformed JSON/metrics/payloads, malformed/unsafe sitemap URLs, corrupt XML,
non-global/unsafe IPs & hostnames, and valid round-trip behavior (100% offline)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)
import json
import os
import shutil
import tempfile
import unittest

from search_silo import geo_2027, page_audit, site_audit
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store

NS = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
SIMPLE_HTML = (
    "<!doctype html><html><head><title>Valid Page</title>"
    '<meta name="description" content="Valid description."></head>'
    "<body><h1>Heading</h1><p>Valid content words here.</p></body></html>"
)


class TestGeo2027Hardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"))

    def tearDown(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _insert_page_speed(self, url: str, field_p75_json: str | None,
                           field_avail: int = 1, lab_score: object = 90) -> None:
        self.store._exec(
            "INSERT INTO page_speed(url, strategy, lab_performance_score, field_data_available, "
            "field_p75_json, fetched_at) VALUES (?, ?, ?, ?, ?, ?)",
            (url, "mobile", lab_score, field_avail, field_p75_json, "2026-12-01T00:00:00Z"),
        )

    def test_cwv_status_corrupt_and_non_dict_field_p75_json(self) -> None:
        malformed_payloads = [
            "{bad json",
            "[1, 2, 3]",
            "null",
            "42",
            '"just a string"',
            "",
            "   ",
            None,
        ]
        for idx, payload in enumerate(malformed_payloads):
            url = f"https://example.com/bad-{idx}"
            self._insert_page_speed(url, payload)
            res = geo_2027.cwv_status(self.store, url)
            self.assertTrue(res["available"], f"payload={payload!r}")
            self.assertEqual(res["status"], "PRE_PUBLISH_NO_FIELD_RUM")
            self.assertFalse(res["field_data_available"])
            self.assertIsNone(res["inp_ms"])
            self.assertIsNone(res["lcp_ms"])
            self.assertIsNone(res["cls"])
            self.assertIsNone(res["passing"])
            json.dumps(res, allow_nan=False)

    def test_cwv_status_non_numeric_nan_inf_bool_negative_and_overflow_metrics(self) -> None:
        cases = [
            json.dumps({
                "INTERACTION_TO_NEXT_PAINT": "fast",
                "LARGEST_CONTENTFUL_PAINT_MS": {"p75": 1800},
                "CUMULATIVE_LAYOUT_SHIFT_SCORE": [0.05],
            }),
            '{"INTERACTION_TO_NEXT_PAINT": NaN, "LARGEST_CONTENTFUL_PAINT_MS": Infinity, '
            '"CUMULATIVE_LAYOUT_SHIFT_SCORE": -Infinity}',
            json.dumps({
                "INTERACTION_TO_NEXT_PAINT": True,
                "LARGEST_CONTENTFUL_PAINT_MS": False,
                "CUMULATIVE_LAYOUT_SHIFT_SCORE": True,
            }),
            json.dumps({
                "INTERACTION_TO_NEXT_PAINT": -50,
                "LARGEST_CONTENTFUL_PAINT_MS": -100,
                "CUMULATIVE_LAYOUT_SHIFT_SCORE": -0.1,
            }),
            '{"INTERACTION_TO_NEXT_PAINT": ' + ("9" * 400) + ', "CUMULATIVE_LAYOUT_SHIFT_SCORE": ' + ("9" * 400) + '}',
        ]
        for idx, raw in enumerate(cases):
            url = f"https://example.com/metric-{idx}"
            self._insert_page_speed(url, raw)
            res = geo_2027.cwv_status(self.store, url)
            self.assertEqual(res["status"], "PRE_PUBLISH_NO_FIELD_RUM", f"case={idx}")
            self.assertFalse(res["field_data_available"], f"case={idx}")
            self.assertIsNone(res["inp_ms"], f"case={idx}")
            self.assertIsNone(res["lcp_ms"], f"case={idx}")
            self.assertIsNone(res["cls"], f"case={idx}")
            self.assertIsNone(res["passing"], f"case={idx}")
            json.dumps(res, allow_nan=False)

        # Partial valid + partial malformed keeps valid metrics and skips bad ones
        partial_url = "https://example.com/partial"
        self._insert_page_speed(
            partial_url,
            '{"INTERACTION_TO_NEXT_PAINT": 150, "LARGEST_CONTENTFUL_PAINT_MS": NaN, '
            '"CUMULATIVE_LAYOUT_SHIFT_SCORE": "bad"}',
        )
        partial = geo_2027.cwv_status(self.store, partial_url)
        self.assertEqual(partial["status"], "FIELD_P75_OK")
        self.assertTrue(partial["field_data_available"])
        self.assertEqual(partial["inp_ms"], 150)
        self.assertIsNone(partial["lcp_ms"])
        self.assertIsNone(partial["cls"])
        self.assertTrue(partial["passing"])
        json.dumps(partial, allow_nan=False)

        # Missing / whitespace URL
        for empty_url in (None, "", "   "):
            res = geo_2027.cwv_status(self.store, empty_url)
            self.assertFalse(res["available"])
            self.assertIsNone(res["url"])
            self.assertEqual(res["status"], "PRE_PUBLISH_NO_FIELD_RUM")

    def test_geo_2027_brief_malformed_stored_audits_and_citations(self) -> None:
        self.store._exec(
            "INSERT INTO serp_snapshots(keyword, country, engine, provider, status, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("hardening kw", "gb", "brave", "brave", "ok", "2026-12-01T00:00:00Z"),
        )
        sid = self.store.query("SELECT MAX(id) AS id FROM serp_snapshots")[0]["id"]
        serp_entries = [
            (1, "https://rival-corrupt.example/a", "rival-corrupt.example"),
            (2, "https://rival-list.example/b", "rival-list.example"),
            (3, "https://rival-weird.example/c", "rival-weird.example"),
            (4, "https://rival-good.example/d", "rival-good.example"),
            (5, "https://example.com/own", "example.com"),
        ]
        for pos, url, dom in serp_entries:
            self.store._exec(
                "INSERT INTO serp_results(snapshot_id, position, url, domain, title, snippet) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (sid, pos, url, dom, "Title", "Snippet"),
            )

        # 1. Corrupt JSON audit
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            ("https://rival-corrupt.example/a", "rival-corrupt.example", "ok", "{corrupt json", "2026-12-01T00:00:00Z"),
        )
        # 2. Non-dict JSON audit (list)
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            ("https://rival-list.example/b", "rival-list.example", "ok", "[1, 2, 3]", "2026-12-01T00:00:00Z"),
        )
        # 3. Dict audit with malformed nested fields (NaN/Inf/non-numeric/unhashable/non-str)
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (
                "https://rival-weird.example/c",
                "rival-weird.example",
                "ok",
                '{"passages": {"extractability_ratio": NaN, "fact_signals": "many", '
                '"headings": [null, 123, {"h": 1}, "Valid Malformed Rival Heading"]}, '
                '"schema_types": [{"@type": "FAQPage"}, 42, "ClaimReview"]}',
                "2026-12-01T00:00:00Z",
            ),
        )
        # 4. Valid competitor audit
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (
                "https://rival-good.example/d",
                "rival-good.example",
                "ok",
                json.dumps({
                    "passages": {
                        "extractability_ratio": 0.8,
                        "fact_signals": 10,
                        "headings": ["Good Competitor Topic"],
                    },
                    "schema_types": ["Article", "FAQPage"],
                }),
                "2026-12-01T00:00:00Z",
            ),
        )
        # 5. Malformed own audit (non-dict passages, unhashable entity_anchor_types, non-list deprecated_schema_types)
        self.store._exec(
            "INSERT INTO page_audits(url, domain, status, data_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (
                "https://example.com/own",
                "example.com",
                "ok",
                json.dumps({
                    "passages": "not-a-dict",
                    "entity_anchor_types": [{"@type": "Organization"}, 99, "Person"],
                    "deprecated_schema_types": 12345,
                }),
                "2026-12-01T00:00:00Z",
            ),
        )
        # 6. Malformed page_speed for own_url
        self._insert_page_speed("https://example.com/own", "{broken p75")
        # 7. Malformed AI citation domain (invalid IPv6)
        self.store._exec(
            "INSERT INTO ai_answers(query, engine, provider, status, answer, fetched_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("hardening kw", "gemini", "gemini", "ok", "Example.com is mentioned here.", "2026-12-01T00:00:00Z"),
        )
        aid = self.store.query("SELECT MAX(id) AS id FROM ai_answers")[0]["id"]
        self.store._exec(
            "INSERT INTO ai_citations(answer_id, position, url, domain, is_own) VALUES (?, ?, ?, ?, ?)",
            (aid, 1, "http://[::1", "http://[::1", 0),
        )

        brief = geo_2027.geo_2027_brief(self.store, "hardening kw", "example.com", "gb")
        json.dumps(brief, allow_nan=False)  # must be strictly JSON serializable

        pe = brief["passage_extractability"]
        self.assertEqual(pe["competitors_measured"], 2)  # weird + good; corrupt & list skipped
        self.assertEqual(pe["competitor_avg_extractability_ratio"], 0.8)
        self.assertEqual(pe["competitor_avg_fact_signals"], 10.0)
        self.assertIsNone(pe["own_extractability_ratio"])
        self.assertIsNone(pe["own_fact_signals"])

        ig = brief["information_gain"]
        self.assertIn("Good Competitor Topic", ig["competitor_subtopics_to_beat"])
        self.assertIn("Valid Malformed Rival Heading", ig["competitor_subtopics_to_beat"])
        self.assertNotIn("Person", ig["own_missing_entity_anchors"])
        self.assertIn("Organization", ig["own_missing_entity_anchors"])
        self.assertEqual(ig["own_deprecated_schema"], [])
        self.assertEqual(ig["competitor_deprecated_schema_seen"], {"ClaimReview": 1, "FAQPage": 1})

        self.assertTrue(brief["ai_mention_vs_citation"]["gemini"]["mentioned"])
        self.assertFalse(brief["ai_mention_vs_citation"]["gemini"]["cited"])
        self.assertEqual(brief["core_web_vitals"]["status"], "PRE_PUBLISH_NO_FIELD_RUM")

        # Also check malformed own_domain does not crash or falsely report brand mentioned
        bad_dom_brief = geo_2027.geo_2027_brief(self.store, "hardening kw", "http://[::1", "gb")
        self.assertEqual(bad_dom_brief["own_domain"], "")
        self.assertFalse(bad_dom_brief["ai_mention_vs_citation"]["gemini"]["mentioned"])
        self.assertFalse(bad_dom_brief["ai_mention_vs_citation"]["gemini"]["cited"])

    def test_geo_2027_valid_round_trip(self) -> None:
        resp = SerpResponse(
            engine="brave", provider="brave", query="solar panel grants", status="ok",
            items=[
                SerpItem(position=1, url="https://competitor.example/grants", title="Rival", snippet=""),
                SerpItem(position=2, url="https://mybrand.example/grants", title="Own", snippet=""),
            ],
        )
        self.store.save_serp(resp, "gb")
        self.store.save_audit({
            "url": "https://competitor.example/grants", "domain": "competitor.example", "status": "ok",
            "schema_types": ["Article", "HowTo"],
            "passages": {"extractability_ratio": 0.7, "fact_signals": 6,
                         "headings": ["Eligibility Criteria", "Installation Grants"]},
        })
        self.store.save_audit({
            "url": "https://mybrand.example/grants", "domain": "mybrand.example", "status": "ok",
            "entity_anchor_types": ["Organization", "WebSite"],
            "deprecated_schema_types": ["HowTo"],
            "has_c2pa_provenance": True,
            "passages": {"extractability_ratio": 0.9, "fact_signals": 12,
                         "headings": ["Installation Grants"]},
        })
        self.store.save_page_speed({
            "url": "https://mybrand.example/grants", "strategy": "mobile",
            "lab_performance_score": 96, "field_data_available": True,
            "field_p75": {
                "INTERACTION_TO_NEXT_PAINT": 120,
                "LARGEST_CONTENTFUL_PAINT_MS": 1900,
                "CUMULATIVE_LAYOUT_SHIFT_SCORE": 5,
            },
        })
        self.store.save_ai_answer(
            "solar panel grants", "gemini", "gemini", "ok",
            "Mybrand offers solar panel grant guidance.",
            ["https://mybrand.example/grants"], "mybrand.example", ["mybrand.example"],
        )

        brief = geo_2027.geo_2027_brief(self.store, "solar panel grants", "mybrand.example", "gb")
        self.assertEqual(brief["passage_extractability"]["competitor_avg_extractability_ratio"], 0.7)
        self.assertEqual(brief["passage_extractability"]["own_extractability_ratio"], 0.9)
        self.assertEqual(brief["passage_extractability"]["own_fact_signals"], 12)
        self.assertIn("Eligibility Criteria", brief["information_gain"]["competitor_subtopics_to_beat"])
        self.assertEqual(brief["information_gain"]["own_deprecated_schema"], ["HowTo"])
        self.assertTrue(brief["information_gain"]["own_has_c2pa_provenance"])
        self.assertTrue(brief["ai_mention_vs_citation"]["gemini"]["cited"])
        self.assertFalse(brief["ai_mention_vs_citation"]["gemini"]["mention_without_citation"])
        cwv = brief["core_web_vitals"]
        self.assertEqual(cwv["status"], "FIELD_P75_OK")
        self.assertEqual(cwv["inp_ms"], 120)
        self.assertEqual(cwv["lcp_ms"], 1900)
        self.assertAlmostEqual(cwv["cls"], 0.05)
        self.assertTrue(cwv["passing"])


class TestSiteAuditHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._fetch = page_audit.FETCH
        self._robots = page_audit.allowed_by_robots
        self._sleep = site_audit.SLEEP
        self.routes: dict[str, tuple[int, str]] = {}
        self.requested: list[str] = []
        page_audit.FETCH = self._serve
        page_audit.allowed_by_robots = lambda url: True
        site_audit.SLEEP = lambda _s: None
        self.tmp = tempfile.mkdtemp()

    def tearDown(self) -> None:
        page_audit.FETCH = self._fetch
        page_audit.allowed_by_robots = self._robots
        site_audit.SLEEP = self._sleep
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _serve(self, url: str) -> tuple[int, str, str]:
        self.requested.append(url)
        code, body = self.routes.get(url, (404, ""))
        return code, body, url

    def test_discover_urls_malformed_and_unsafe_urlset_locs(self) -> None:
        bad_locs = [
            "http://[::1",
            "http://acme.example:99999/badport",
            "http://acme.example:0/zero",
            "http://acme.example:abc/nonnum",
            "   \n\t  ",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "ftp://acme.example/file",
            "http://127.0.0.1/secret",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/internal",
            "http://[::1]/v6loop",
            "http://[::ffff:127.0.0.1]/v4mapped",
            "http://localhost/local",
            "http://user:pass@acme.example/creds",
            "https://acme.example/has space",
            "http://bad_host.example/x",
        ]
        entries = "".join(f"<url><loc>{loc}</loc></url>" for loc in bad_locs)
        entries += "<url><loc>https://acme.example/valid-page</loc></url>"
        self.routes["https://acme.example/robots.txt"] = (200, "Sitemap: https://acme.example/sm.xml\n")
        self.routes["https://acme.example/sm.xml"] = (200, f"<urlset {NS}>{entries}</urlset>")

        out = site_audit.discover_urls("acme.example")
        self.assertEqual(out["urls"], ["https://acme.example/valid-page"])
        self.assertEqual(out["sitemaps"], ["https://acme.example/sm.xml"])
        self.assertFalse(out["truncated"])
        self.assertTrue(any("invalid or unsafe URL skipped" in e for e in out["errors"]))

    def test_discover_urls_malformed_robots_and_sitemapindex_entries(self) -> None:
        self.routes["https://acme.example/robots.txt"] = (
            200,
            "Sitemap: http://[::1/bad.xml\n"
            "Sitemap: http://acme.example:99999/badport.xml\n"
            "Sitemap: http://127.0.0.1/local.xml\n"
            "Sitemap: javascript:alert(1)\n"
            "Sitemap: https://acme.example/idx.xml\n",
        )
        self.routes["https://acme.example/idx.xml"] = (
            200,
            f"<sitemapindex {NS}>"
            "<sitemap><loc>http://[::1</loc></sitemap>"
            "<sitemap><loc>http://acme.example:99999/child.xml</loc></sitemap>"
            "<sitemap><loc>   </loc></sitemap>"
            "<sitemap><loc>javascript:alert(1)</loc></sitemap>"
            "<sitemap><loc>file:///etc/passwd</loc></sitemap>"
            "<sitemap><loc>ftp://acme.example/c.xml</loc></sitemap>"
            "<sitemap><loc>http://169.254.169.254/meta.xml</loc></sitemap>"
            "<sitemap><loc>https://acme.example/good.xml</loc></sitemap>"
            "</sitemapindex>",
        )
        self.routes["https://acme.example/good.xml"] = (
            200,
            f"<urlset {NS}><url><loc>https://acme.example/ok</loc></url></urlset>",
        )

        out = site_audit.discover_urls("acme.example")
        self.assertEqual(out["urls"], ["https://acme.example/ok"])
        self.assertEqual(out["sitemaps"], ["https://acme.example/idx.xml", "https://acme.example/good.xml"])
        self.assertNotIn("http://[::1/bad.xml", self.requested)
        self.assertNotIn("http://acme.example:99999/badport.xml", self.requested)
        self.assertNotIn("http://127.0.0.1/local.xml", self.requested)
        self.assertNotIn("http://169.254.169.254/meta.xml", self.requested)
        self.assertTrue(any("invalid or unsafe sitemap URL skipped" in e for e in out["errors"]))

    def test_discover_urls_corrupt_and_malformed_xml_sitemaps(self) -> None:
        self.routes["https://acme.example/robots.txt"] = (
            200,
            "Sitemap: https://acme.example/trunc.xml\n"
            "Sitemap: https://acme.example/html.xml\n"
            "Sitemap: https://acme.example/nul.xml\n"
            "Sitemap: https://acme.example/entity.xml\n"
            "Sitemap: https://acme.example/rss.xml\n"
            "Sitemap: https://acme.example/good.xml\n",
        )
        self.routes["https://acme.example/trunc.xml"] = (200, "<urlset><url><loc>https://acme.example/x")
        self.routes["https://acme.example/html.xml"] = (200, "<!doctype html><html><body>Not XML</body></html>")
        self.routes["https://acme.example/nul.xml"] = (200, "\x00\x01\x02garbage")
        self.routes["https://acme.example/entity.xml"] = (
            200,
            '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY a "x">]><urlset></urlset>',
        )
        self.routes["https://acme.example/rss.xml"] = (200, "<rss><channel></channel></rss>")
        self.routes["https://acme.example/good.xml"] = (
            200,
            f"<urlset {NS}><url><loc>https://acme.example/survived</loc></url></urlset>",
        )

        out = site_audit.discover_urls("acme.example")
        self.assertEqual(out["urls"], ["https://acme.example/survived"])
        self.assertEqual(out["sitemaps"], ["https://acme.example/good.xml"])
        invalid_errs = [e for e in out["errors"] if "not a valid sitemap" in e]
        self.assertEqual(len(invalid_errs), 5)

    def test_discover_urls_and_audit_site_reject_unsafe_or_malformed_site(self) -> None:
        bad_sites = [
            "http://[::1",
            "http://example.org:99999",
            "http://example.org:0",
            "   ",
            "",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "ftp://example.org",
            "http://127.0.0.1",
            "127.0.0.1",
            "http://169.254.169.254",
            "http://10.0.0.1",
            "http://192.168.1.1",
            "http://100.64.0.1",
            "http://[::1]",
            "http://[::ffff:127.0.0.1]",
            "localhost",
            "app.localhost",
            "metadata.google.internal",
            "http://bad_host.example",
            "http://2130706433",
            "http://0177.0.0.1",
        ]
        for bad in bad_sites:
            self.requested.clear()
            out = site_audit.discover_urls(bad)
            self.assertEqual(out["urls"], [], f"site={bad!r}")
            self.assertEqual(out["sitemaps"], [], f"site={bad!r}")
            self.assertTrue(out["errors"], f"site={bad!r}")
            self.assertEqual(self.requested, [], f"FETCH must not be called for site={bad!r}")

        audited = site_audit.audit_site("http://127.0.0.1", limit=5, delay_s=0)
        self.assertEqual(audited["audited"], 0)
        self.assertEqual(self.requested, [])
        self.assertTrue(audited["errors"])

    def test_summarise_handles_malformed_audit_dicts(self) -> None:
        pages: list = [
            "not-a-dict",
            {
                "url": "https://acme.example/weird",
                "final_url": "http://[::1",
                "status": "ok",
                "title": 123,
                "title_length": "long",
                "meta_description": None,
                "h1_count": "one",
                "word_count": float("nan"),
                "h2_count": True,
                "internal_links": float("inf"),
                "images_missing_alt": "two",
                "canonical": "http://[::1",
                "robots_meta": 404,
            },
            {
                "url": "https://acme.example/ok",
                "status": "ok",
                "title": "Good Title",
                "meta_description": "Good desc",
                "h1_count": 1,
                "word_count": 500,
                "h2_count": 3,
                "internal_links": 4,
                "schema_types": ["Article"],
                "has_author": True,
                "date_published": "2026-01-01",
                "has_open_graph": True,
            },
            {"status": {"unhashable": True}},
        ]
        summary = site_audit.summarise(pages)
        json.dumps(summary, allow_nan=False)
        self.assertEqual(summary["pages"], 3)
        self.assertEqual(summary["medians"]["word_count"], 500)
        self.assertEqual(summary["medians"]["h2_count"], 3)
        self.assertEqual(summary["medians"]["internal_links"], 4)
        self.assertEqual(summary["by_status"]["unknown"], 1)

    def test_site_audit_valid_round_trip(self) -> None:
        self.routes["https://acme.example/robots.txt"] = (
            200, "User-agent: *\nAllow: /\nSitemap: https://acme.example/sitemap.xml\n"
        )
        self.routes["https://acme.example/sitemap.xml"] = (
            200,
            f"<urlset {NS}><url><loc>https://acme.example/a</loc></url>"
            "<url><loc>https://acme.example/b</loc></url></urlset>",
        )
        self.routes["https://acme.example/a"] = (200, SIMPLE_HTML)
        self.routes["https://acme.example/b"] = (200, SIMPLE_HTML)
        store = Store(os.path.join(self.tmp, "audit.db"))
        try:
            out = site_audit.audit_site("acme.example", limit=10, delay_s=0, store=store)
        finally:
            store.close()
        self.assertEqual(out["site"], "https://acme.example")
        self.assertEqual(out["audited"], 2)
        self.assertEqual(out["summary"]["by_status"], {"ok": 2})

        # Public IP literal is also allowed
        self.routes["https://93.184.216.34/robots.txt"] = (404, "")
        self.routes["https://93.184.216.34/sitemap.xml"] = (
            200, f"<urlset {NS}><url><loc>https://93.184.216.34/page</loc></url></urlset>"
        )
        pub_out = site_audit.discover_urls("https://93.184.216.34")
        self.assertEqual(pub_out["urls"], ["https://93.184.216.34/page"])


if __name__ == "__main__":
    unittest.main()

"""Offline tests for site_audit. Every HTTP call is served from a dict; nothing touches the network."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import os
import shutil
import tempfile
import unittest

from search_silo import page_audit, site_audit
from search_silo.page_audit import domain_of
from search_silo.store import Store

NS = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
ROBOTS_WITH_INDEX = ("User-agent: *\nAllow: /\n"
                     "Sitemap: https://acme.example/sitemap_index.xml\n")
INDEX = (f'<?xml version="1.0" encoding="UTF-8"?><sitemapindex {NS}>'
         "<sitemap><loc>https://acme.example/sm1.xml</loc></sitemap>"
         "<sitemap><loc>https://acme.example/sm2.xml</loc></sitemap>"
         "</sitemapindex>")
SM1 = (f'<?xml version="1.0"?><urlset {NS}>'
       "<url><loc>https://acme.example/a</loc></url>"
       "<url><loc>https://acme.example/b</loc></url>"
       "<url><loc>https://other.example/x</loc></url>"
       "</urlset>")
SM2 = (f"<urlset {NS}>"
       "<url><loc>https://acme.example/b</loc></url>"
       "<url><loc>https://acme.example/c</loc></url>"
       "</urlset>")
HTML = ("<html><head><title>Page</title><meta name=\"description\" content=\"A page.\">"
        "</head><body><h1>Hi</h1><p>some words here</p></body></html>")


def good_page(url, **overrides):
    """A page dict shaped like page_audit.audit_url output, with no issues unless overridden."""
    a = {"url": url, "domain": domain_of(url), "status": "ok", "status_code": 200, "final_url": url,
         "title": "A good title for this page", "meta_description": "A good description.",
         "h1": "Heading", "h1_count": 1, "h2_count": 4, "h3_count": 0, "word_count": 800,
         "images": 1, "images_missing_alt": 0, "internal_links": 5, "external_links": 0,
         "tables": 0, "lists": 1, "videos": 0, "schema_types": ["Article"], "has_author": True,
         "date_published": "", "date_modified": "2026-11-01", "canonical": url,
         "has_open_graph": True, "robots_meta": "", "html_bytes": 1000}
    a.update(overrides)
    a["title_length"] = len(a["title"])
    a["meta_description_length"] = len(a["meta_description"])
    return a


class Base(unittest.TestCase):
    def setUp(self):
        self._fetch = page_audit.FETCH
        self._robots = page_audit.allowed_by_robots
        self._sleep = site_audit.SLEEP
        self.routes = {}
        self.requested = []
        page_audit.FETCH = self._serve
        page_audit.allowed_by_robots = lambda url: True
        self.sleeps = []
        site_audit.SLEEP = self.sleeps.append
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        page_audit.FETCH = self._fetch
        page_audit.allowed_by_robots = self._robots
        site_audit.SLEEP = self._sleep
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _serve(self, url):
        self.requested.append(url)
        code, body = self.routes.get(url, (404, ""))
        return code, body, url


class TestDiscovery(Base):
    def test_sitemap_index_followed_and_deduplicated(self):
        self.routes["https://acme.example/robots.txt"] = (200, ROBOTS_WITH_INDEX)
        self.routes["https://acme.example/sitemap_index.xml"] = (200, INDEX)
        self.routes["https://acme.example/sm1.xml"] = (200, SM1)
        self.routes["https://acme.example/sm2.xml"] = (200, SM2)
        out = site_audit.discover_urls("acme.example")
        self.assertEqual(out["site"], "https://acme.example")
        self.assertEqual(out["urls"], ["https://acme.example/a", "https://acme.example/b",
                                       "https://acme.example/c"])
        self.assertEqual(out["sitemaps"], ["https://acme.example/sitemap_index.xml",
                                           "https://acme.example/sm1.xml", "https://acme.example/sm2.xml"])
        self.assertFalse(out["truncated"])

    def test_off_domain_urls_dropped(self):
        self.routes["https://acme.example/robots.txt"] = (200, ROBOTS_WITH_INDEX)
        self.routes["https://acme.example/sitemap_index.xml"] = (200, INDEX)
        self.routes["https://acme.example/sm1.xml"] = (200, SM1)
        self.routes["https://acme.example/sm2.xml"] = (200, SM2)
        out = site_audit.discover_urls("https://acme.example/some/path")
        self.assertNotIn("https://other.example/x", out["urls"])
        self.assertTrue(all(domain_of(u) == "acme.example" for u in out["urls"]))

    def test_limit_truncates(self):
        urlset = (f"<urlset {NS}>" + "".join(f"<url><loc>https://acme.example/p{i}</loc></url>"
                                             for i in range(4)) + "</urlset>")
        self.routes["https://acme.example/robots.txt"] = (
            200, "Sitemap: https://acme.example/s.xml\n")
        self.routes["https://acme.example/s.xml"] = (200, urlset)
        out = site_audit.discover_urls("acme.example", limit=2)
        self.assertEqual(len(out["urls"]), 2)
        self.assertTrue(out["truncated"])
        full = site_audit.discover_urls("acme.example", limit=4)
        self.assertEqual(len(full["urls"]), 4)
        self.assertFalse(full["truncated"])

    def test_fallback_to_sitemap_xml(self):
        self.routes["https://acme.example/robots.txt"] = (200, "User-agent: *\nAllow: /\n")
        self.routes["https://acme.example/sitemap.xml"] = (
            200, f"<urlset {NS}><url><loc>https://acme.example/p1</loc></url></urlset>")
        out = site_audit.discover_urls("acme.example")
        self.assertEqual(out["urls"], ["https://acme.example/p1"])
        self.assertEqual(out["sitemaps"], ["https://acme.example/sitemap.xml"])
        self.assertTrue(any("no Sitemap line" in e for e in out["errors"]))

    def test_gzip_sitemap_skipped_and_recorded(self):
        self.routes["https://acme.example/robots.txt"] = (
            200, "Sitemap: https://acme.example/big.xml.gz\nSitemap: https://acme.example/plain.xml\n")
        self.routes["https://acme.example/big.xml.gz"] = (200, "\x1f\x8b binary")
        self.routes["https://acme.example/plain.xml"] = (
            200, f"<urlset {NS}><url><loc>https://acme.example/ok</loc></url></urlset>")
        out = site_audit.discover_urls("acme.example")
        self.assertEqual(out["urls"], ["https://acme.example/ok"])
        self.assertTrue(any("big.xml.gz" in e and "gzip" in e for e in out["errors"]))
        self.assertNotIn("https://acme.example/big.xml.gz", self.requested)

    def test_child_sitemap_limit_of_fifty(self):
        children = "".join(f"<sitemap><loc>https://acme.example/c{i}.xml</loc></sitemap>" for i in range(52))
        self.routes["https://acme.example/robots.txt"] = (200, "Sitemap: https://acme.example/idx.xml\n")
        self.routes["https://acme.example/idx.xml"] = (200, f"<sitemapindex {NS}>{children}</sitemapindex>")
        for i in range(52):
            self.routes[f"https://acme.example/c{i}.xml"] = (
                200, f"<urlset {NS}><url><loc>https://acme.example/u{i}</loc></url></urlset>")
        out = site_audit.discover_urls("acme.example")
        self.assertEqual(len(out["urls"]), 50)
        self.assertTrue(out["truncated"])
        self.assertTrue(any("child sitemap limit" in e for e in out["errors"]))


class TestSummarise(Base):
    def test_each_issue_detected(self):
        pages = [
            good_page("https://s.example/good"),
            good_page("https://s.example/bad", title="", meta_description="", h1_count=0, word_count=120,
                      schema_types=[], has_author=False, date_modified="", date_published="",
                      images_missing_alt=2, has_open_graph=False, robots_meta="noindex, nosnippet",
                      canonical="https://www.s.example/bad"),
            good_page("https://s.example/long", title="x" * 61, meta_description="y" * 161, h1_count=2),
            {"url": "https://s.example/blocked", "domain": "s.example", "status": "blocked_by_robots",
             "status_code": None},
        ]
        s = site_audit.summarise(pages)
        self.assertEqual(s["pages"], 4)
        self.assertEqual(s["by_status"], {"ok": 3, "blocked_by_robots": 1})
        issues = s["issues"]
        expected = {
            "missing_title": "https://s.example/bad",
            "title_too_long": "https://s.example/long",
            "missing_meta_description": "https://s.example/bad",
            "meta_description_too_long": "https://s.example/long",
            "missing_h1": "https://s.example/bad",
            "multiple_h1": "https://s.example/long",
            "thin_content": "https://s.example/bad",
            "no_structured_data": "https://s.example/bad",
            "no_author": "https://s.example/bad",
            "no_dates": "https://s.example/bad",
            "images_missing_alt": "https://s.example/bad",
            "no_open_graph": "https://s.example/bad",
            "noindex": "https://s.example/bad",
            "nosnippet": "https://s.example/bad",
            "canonical_points_elsewhere": "https://s.example/bad",
            "blocked_by_robots": "https://s.example/blocked",
        }
        self.assertEqual(set(issues), set(site_audit.ISSUE_NAMES))
        for name, url in expected.items():
            self.assertEqual(issues[name]["count"], 1, name)
            self.assertEqual(issues[name]["examples"], [url], name)
        self.assertEqual(issues["thin_content"]["count"], 1)
        self.assertEqual(s["medians"]["word_count"], 800)

    def test_good_page_has_no_issues(self):
        s = site_audit.summarise([good_page("https://s.example/good")])
        self.assertTrue(all(v["count"] == 0 for v in s["issues"].values()))

    def test_www_canonical_is_a_mismatch_and_relative_canonical_is_not(self):
        www = good_page("https://s.example/a", canonical="https://www.s.example/a")
        rel = good_page("https://s.example/b", canonical="/b")
        s = site_audit.summarise([www, rel])
        self.assertEqual(s["issues"]["canonical_points_elsewhere"]["examples"], ["https://s.example/a"])

    def test_examples_capped_at_five(self):
        pages = [good_page(f"https://s.example/{i}", title="") for i in range(7)]
        s = site_audit.summarise(pages)
        self.assertEqual(s["issues"]["missing_title"]["count"], 7)
        self.assertEqual(len(s["issues"]["missing_title"]["examples"]), 5)

    def test_duplicate_titles_and_descriptions(self):
        pages = [
            good_page("https://s.example/d1", title="Shared Title", meta_description="Same meta"),
            good_page("https://s.example/d2", title="shared  title", meta_description="Same meta"),
            good_page("https://s.example/d3", title="Unique"),
            {"url": "https://s.example/err", "domain": "s.example", "status": "http_error",
             "status_code": 500, "title": "Shared Title"},
        ]
        s = site_audit.summarise(pages)
        self.assertEqual(s["duplicates"]["titles"],
                         [{"value": "Shared Title", "urls": ["https://s.example/d1", "https://s.example/d2"]}])
        self.assertEqual(s["duplicates"]["meta_descriptions"],
                         [{"value": "Same meta", "urls": ["https://s.example/d1", "https://s.example/d2"]}])

    def test_summarise_empty(self):
        s = site_audit.summarise([])
        self.assertEqual(s["pages"], 0)
        self.assertIsNone(s["medians"]["word_count"])


class TestAuditSite(Base):
    def test_audit_site_writes_rows_and_paces_requests(self):
        self.routes["https://acme.example/robots.txt"] = (200, "Sitemap: https://acme.example/s.xml\n")
        self.routes["https://acme.example/s.xml"] = (
            200, f"<urlset {NS}><url><loc>https://acme.example/a</loc></url>"
                 "<url><loc>https://acme.example/b</loc></url></urlset>")
        self.routes["https://acme.example/a"] = (200, HTML)
        self.routes["https://acme.example/b"] = (200, HTML)
        store = Store(os.path.join(self.tmp, "audit.db"))
        try:
            out = site_audit.audit_site("acme.example", limit=10, delay_s=1.0, store=store)
            rows = store.query("SELECT url, status FROM page_audits ORDER BY url")
        finally:
            store.close()
        self.assertEqual(out["audited"], 2)
        self.assertEqual(out["summary"]["pages"], 2)
        self.assertEqual(out["summary"]["by_status"], {"ok": 2})
        self.assertEqual([r["url"] for r in rows], ["https://acme.example/a", "https://acme.example/b"])
        self.assertEqual({r["status"] for r in rows}, {"ok"})
        self.assertEqual(self.sleeps, [1.0])     # one pause between two pages, none before the first


if __name__ == "__main__":
    unittest.main()

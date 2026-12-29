"""Offline tests for search_silo.jobs. Every HTTP call is served by fakes; nothing touches the network."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from search_silo import ai_visibility, competitors, http, jobs, page_audit, site_audit
from search_silo.errors import NotConfigured
from search_silo.models import MetricRow
from search_silo.providers import gsc as gsc_mod
from search_silo.registry import Registry
from search_silo.store import Store

KEYS = ["DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "SERPAPI_KEY", "SERPER_API_KEY",
        "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID", "PERPLEXITY_API_KEY", "OPENAI_API_KEY",
        "GEMINI_API_KEY", "BRAVE_SEARCH_API_KEY", "BING_WEBMASTER_API_KEY", "GOOGLE_API_KEY",
        "OPEN_PAGERANK_API_KEY", "INDEXNOW_KEY"]

PAGE = ("<html><head><title>Loft Conversions London | Acme</title>"
        '<meta name="description" content="Loft conversion specialists.">'
        "</head><body><h1>Loft conversions</h1><h2>Cost</h2><h2>Process</h2>"
        "<p>" + "word " * 320 + "</p></body></html>")

SERPER_ORGANIC = {"organic": [
    {"position": 1, "title": "Rival", "link": "https://rival.example/loft"},
    {"position": 2, "title": "Rival 2", "link": "https://www.rival2.example/loft"}]}


def explode(*args, **kwargs):
    """A step body that fails with an unexpected error."""
    raise RuntimeError("boom")


class Fake:
    """Stands in for http.TRANSPORT. Routes are matched by substring of the URL."""

    def __init__(self):
        self.calls = []
        self.routes = {}

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers,
                           "body": json.loads(body) if body else None})
        for key, resp in self.routes.items():
            if key in url:
                status, payload = resp(self.calls[-1]) if callable(resp) else resp
                return status, json.dumps(payload).encode()
        return 404, b"{}"


class Base(unittest.TestCase):
    def setUp(self):
        self.saved_env = {k: os.environ.pop(k, None) for k in KEYS}
        self.fake = Fake()
        self._hooks = {
            "transport": http.TRANSPORT, "http_sleep": http.SLEEP,
            "token": gsc_mod.google_access_token, "fetch": page_audit.FETCH,
            "robots": page_audit.allowed_by_robots, "competitor_sleep": competitors.SLEEP,
            "audit_sleep": site_audit.SLEEP,
        }
        http.TRANSPORT = self.fake
        http.SLEEP = lambda s: None
        gsc_mod.google_access_token = lambda scopes: "test-token"
        page_audit.FETCH = lambda url: (404, "", url)          # nothing is reachable unless a test says so
        page_audit.allowed_by_robots = lambda url: True
        competitors.SLEEP = lambda s: None
        site_audit.SLEEP = lambda s: None
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def tearDown(self):
        h = self._hooks
        http.TRANSPORT, http.SLEEP = h["transport"], h["http_sleep"]
        gsc_mod.google_access_token = h["token"]
        page_audit.FETCH, page_audit.allowed_by_robots = h["fetch"], h["robots"]
        competitors.SLEEP, site_audit.SLEEP = h["competitor_sleep"], h["audit_sleep"]
        for k, v in self.saved_env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def store(self, name="silo.db"):
        s = Store(os.path.join(self.tmp, name))
        self.addCleanup(s.close)
        return s

    def patch(self, obj, attr, value):
        """Replace obj.attr and restore it when the test ends."""
        self.addCleanup(setattr, obj, attr, getattr(obj, attr))
        setattr(obj, attr, value)


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_missing_sites_list(self):
        with self.assertRaisesRegex(ValueError, "'sites' list"):
            jobs.validate_config({})
        with self.assertRaisesRegex(ValueError, "'sites' list"):
            jobs.validate_config({"sites": {"domain": "example.com"}})

    def test_site_without_domain(self):
        with self.assertRaisesRegex(ValueError, "no 'domain'"):
            jobs.validate_config({"sites": [{"country": "gb"}]})

    def test_duplicate_domains(self):
        with self.assertRaisesRegex(ValueError, "duplicate domain"):
            jobs.validate_config({"sites": [{"domain": "example.com"}, {"domain": "www.example.com"}]})

    def test_unknown_step_name(self):
        with self.assertRaisesRegex(ValueError, "unknown step.*bogus"):
            jobs.validate_config({"sites": [{"domain": "example.com", "steps": ["research", "bogus"]}]})

    def test_defaults_are_filled(self):
        cfg = jobs.validate_config({"sites": [{"domain": "example.com"}]})
        site = cfg["sites"][0]
        self.assertEqual((site["country"], site["language"]), ("gb", "en"))
        self.assertEqual(site["engines"], ["google", "bing"])
        self.assertEqual(site["steps"], jobs.STEP_ORDER)
        self.assertEqual((site["top_n"], site["site_audit_limit"], site["gsc_days"]), (10, 200, 90))
        self.assertEqual(cfg["briefs_dir"], "briefs")
        self.assertIsNone(cfg["db"])

    def test_backlinks_top_defaults_to_20_and_must_be_a_positive_integer(self):
        site = jobs.validate_config({"sites": [{"domain": "example.com"}]})["sites"][0]
        self.assertEqual(site["backlinks_top"], 20)
        site = jobs.validate_config({"sites": [{"domain": "example.com", "backlinks_top": 5}]})["sites"][0]
        self.assertEqual(site["backlinks_top"], 5)
        for bad in (0, -3, "5", 2.5, True):
            with self.assertRaisesRegex(ValueError, "backlinks_top"):
                jobs.validate_config({"sites": [{"domain": "example.com", "backlinks_top": bad}]})

    def test_bad_field_types_and_engines_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "top_n"):
            jobs.validate_config({"sites": [{"domain": "example.com", "top_n": 0}]})
        with self.assertRaisesRegex(ValueError, "unknown engine"):
            jobs.validate_config({"sites": [{"domain": "example.com", "engines": ["altavista"]}]})
        with self.assertRaisesRegex(ValueError, "URL"):
            jobs.validate_config({"sites": [{"domain": "https://example.com/"}]})

    def test_load_config_resolves_keywords_file_next_to_config(self):
        kw = os.path.join(self.tmp, "kw.txt")
        with open(kw, "w", encoding="utf-8") as fh:
            fh.write("# seed list\nloft conversion\n\nkitchen extension\n")
        cfg_path = os.path.join(self.tmp, "sites.json")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"sites": [{"domain": "example.com", "keywords_file": "kw.txt"}]}, fh)
        site = jobs.load_config(cfg_path)["sites"][0]
        self.assertEqual(site["keywords_file"], kw)

    def test_keyword_sources_merge_without_duplicates(self):
        kw = os.path.join(self.tmp, "kw.txt")
        with open(kw, "w", encoding="utf-8") as fh:
            fh.write("# comment\nloft conversion\nkitchen extension\n")
        site = jobs.validate_config({"sites": [{"domain": "example.com", "keywords": ["Loft Conversion"],
                                               "keywords_file": kw}]})["sites"][0]
        self.assertEqual(jobs._keywords(site, self.store_for_keywords()), ["Loft Conversion", "kitchen extension"])

    def store_for_keywords(self):
        s = Store(os.path.join(self.tmp, "kw.db"))
        self.addCleanup(s.close)
        return s


class TestRunSite(Base):
    def test_steps_run_in_canonical_order_whatever_the_config_order(self):
        site = {"domain": "example.com", "keywords": ["loft conversion london"],
                "steps": ["export_briefs", "ai_access", "research"]}
        out = jobs.run_site(site, self.store(), Registry(), os.path.join(self.tmp, "briefs"))
        self.assertEqual(list(out["steps"]), ["research", "ai_access", "export_briefs"])
        self.assertEqual(out["keywords_used"], 1)
        self.assertEqual(out["steps"]["ai_access"]["status"], "ok")   # robots.txt 404 means no restriction

    def test_missing_inputs_are_skipped_without_calls(self):
        site = {"domain": "example.org", "steps": ["import_gsc", "import_bing", "research",
                                                   "ai_citations", "export_briefs"]}
        out = jobs.run_site(site, self.store(), Registry(), os.path.join(self.tmp, "briefs"))
        statuses = {k: v["status"] for k, v in out["steps"].items()}
        self.assertEqual(statuses, {"import_gsc": "skipped", "import_bing": "skipped", "research": "skipped",
                                    "ai_citations": "skipped", "export_briefs": "skipped"})
        self.assertEqual(out["steps"]["research"]["detail"], "no keywords")
        self.assertEqual(self.fake.calls, [])

    def test_no_credentials_gives_statuses_not_exceptions(self):
        def no_adc(scopes):
            raise NotConfigured("google_auth", ["Application Default Credentials"])
        self.patch(gsc_mod, "google_access_token", no_adc)
        site = {"domain": "example.com", "search_console_site": "sc-domain:example.com",
                "bing_site": "https://example.com/", "keywords": ["loft conversion london"],
                "steps": ["import_gsc", "import_bing", "research", "ai_access", "ai_citations", "export_briefs"]}
        out = jobs.run_site(site, self.store(), Registry(), os.path.join(self.tmp, "briefs"))
        statuses = {k: v["status"] for k, v in out["steps"].items()}
        # research still stores its not_configured snapshots, so export_briefs writes briefs that list their gaps
        self.assertEqual(statuses, {"import_gsc": "not_configured", "import_bing": "not_configured",
                                    "research": "not_configured", "ai_access": "ok",
                                    "ai_citations": "not_configured", "export_briefs": "ok"})
        self.assertEqual(out["steps"]["export_briefs"]["result"]["complete"], 0)
        self.assertIn("BING_WEBMASTER_API_KEY", out["steps"]["import_bing"]["detail"])
        self.assertNotIn("error", statuses.values())

    def test_faked_serper_key_runs_research_and_writes_briefs(self):
        os.environ["SERPER_API_KEY"] = "k"
        self.fake.routes["google.serper.dev"] = (200, SERPER_ORGANIC)
        page_audit.FETCH = lambda url: (200, PAGE, url)
        briefs = os.path.join(self.tmp, "briefs")
        site = {"domain": "example.com", "keywords": ["loft conversion london"],
                "steps": ["research", "export_briefs"]}
        out = jobs.run_site(site, self.store(), Registry(), briefs)
        research, export = out["steps"]["research"], out["steps"]["export_briefs"]
        self.assertEqual(research["status"], "ok")
        self.assertEqual(research["result"]["serp_status"]["google:ok"], 1)
        self.assertEqual(research["result"]["urls_found"], 2)
        self.assertEqual(export["status"], "ok")
        self.assertEqual(export["result"]["briefs"], 1)
        with open(os.path.join(briefs, "example.com", "loft-conversion-london.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["keyword"], "loft conversion london")
        self.assertTrue(os.path.exists(os.path.join(briefs, "example.com", "index.json")))

    def test_unexpected_exception_is_error_and_later_steps_still_run(self):
        self.patch(competitors, "research", explode)
        site = {"domain": "example.com", "keywords": ["loft conversion london"], "steps": ["research", "ai_access"]}
        out = jobs.run_site(site, self.store(), Registry(), os.path.join(self.tmp, "briefs"))
        self.assertEqual(out["steps"]["research"]["status"], "error")
        self.assertIn("boom", out["steps"]["research"]["detail"])
        self.assertEqual(out["steps"]["ai_access"]["status"], "ok")

    def test_import_gsc_and_bing_save_both_slices(self):
        os.environ["BING_WEBMASTER_API_KEY"] = "b"
        self.fake.routes["searchAnalytics/query"] = (200, {"rows": [
            {"keys": ["loft conversion", "https://example.com/loft"], "clicks": 3,
             "impressions": 40, "ctr": 0.075, "position": 5.2}]})
        self.fake.routes["GetQueryStats"] = (200, {"d": [
            {"Query": "loft", "Date": "/Date(1764547200000-0800)/", "Impressions": 200,
             "Clicks": 10, "AvgImpressionPosition": 4}]})
        self.fake.routes["GetPageStats"] = (200, {"d": [
            {"Query": "https://example.com/loft", "Date": "/Date(1764547200000-0800)/",
             "Impressions": 90, "Clicks": 4, "AvgImpressionPosition": 6}]})
        store = self.store()
        site = {"domain": "example.com", "search_console_site": "sc-domain:example.com",
                "bing_site": "https://example.com/", "steps": ["import_gsc", "import_bing"]}
        out = jobs.run_site(site, store, Registry(), os.path.join(self.tmp, "briefs"))
        self.assertEqual(out["steps"]["import_gsc"]["status"], "ok")
        self.assertEqual(out["steps"]["import_bing"]["status"], "ok")
        counts = {r["source"]: r["n"] for r in store.query(
            "SELECT source, COUNT(*) AS n FROM owned_metrics GROUP BY source")}
        self.assertEqual(counts, {"gsc": 1, "gsc_ai": 1, "bing": 1, "bing_pages": 1})
        gsc_calls = [c for c in self.fake.calls if "searchAnalytics" in c["url"]]
        self.assertEqual([("scope" in c["body"]) for c in gsc_calls], [False, True])

    def test_use_search_console_queries_takes_top_n_from_latest_window(self):
        store = self.store()
        store.save_owned("sc-domain:example.com", "gsc",
                         [MetricRow({"query": "old query"}, 1, 9999, 0.1, 2)], "2026-10-01", "2026-10-31")
        store.save_owned("sc-domain:example.com", "gsc", [
            MetricRow({"query": "loft ideas"}, 2, 50, 0.1, 9),
            MetricRow({"query": "cheap loft"}, 30, 900, 0.1, 3),
            MetricRow({"query": "loft cost"}, 9, 300, 0.1, 4)], "2026-11-01", "2026-11-30")
        site = jobs.validate_config({"sites": [{"domain": "example.com", "search_console_site": "sc-domain:example.com",
                                                "use_search_console_queries": 2}]})["sites"][0]
        self.assertEqual(jobs._keywords(site, store), ["cheap loft", "loft cost"])

    def test_two_sites_get_separate_databases(self):
        os.environ["SERPER_API_KEY"] = "k"
        self.fake.routes["google.serper.dev"] = (200, SERPER_ORGANIC)
        page_audit.FETCH = lambda url: (200, PAGE, url)
        db = os.path.join(self.tmp, "shared.db")
        config = {"db": db, "briefs_dir": os.path.join(self.tmp, "briefs"), "sites": [
            {"domain": "example.com", "keywords": ["loft conversion london"], "steps": ["research"]},
            {"domain": "example.org", "keywords": ["kitchen extension london"], "steps": ["research"]}]}
        out = jobs.run_all(config)
        self.assertEqual([s["domain"] for s in out["sites"]], ["example.com", "example.org"])
        self.assertEqual(out["summary"], {"sites": 2, "steps_ok": 2, "steps_error": 0,
                                          "steps_not_configured": 0, "steps_skipped": 0})
        # each site gets its own database file, so nothing leaks between sites
        com = self.store("shared.example.com.db")
        org = self.store("shared.example.org.db")
        self.assertEqual({r["keyword"] for r in com.query("SELECT keyword FROM keywords")}, {"loft conversion london"})
        self.assertEqual({r["keyword"] for r in org.query("SELECT keyword FROM keywords")}, {"kitchen extension london"})
        self.assertEqual(out["sites"][0]["db"], os.path.join(self.tmp, "shared.example.com.db"))
        self.assertEqual(jobs.db_path_for("d/{domain}/silo.db", "a.example"), "d/a.example/silo.db")
        self.assertEqual(jobs.db_path_for(None, "a.example"), "search_silo.a.example.db")


class TestNewSteps(Base):
    NEW = ["volumes", "serp_features", "backlinks"]

    def test_step_order_is_exact(self):
        self.assertEqual(jobs.STEP_ORDER, ["import_gsc", "import_bing", "site_audit", "research", "volumes",
                                           "serp_features", "backlinks", "ai_access", "ai_citations", "export_briefs"])

    def test_backlinks_runs_after_research_whatever_the_config_order(self):
        site = {"domain": "example.com", "keywords": ["kw"], "steps": ["backlinks", "research"]}
        out = jobs.run_site(site, self.store(), Registry(), os.path.join(self.tmp, "briefs"))
        self.assertEqual(list(out["steps"]), ["research", "backlinks"])

    def test_no_credentials_gives_not_configured_and_raises_nothing(self):
        site = {"domain": "example.com", "keywords": ["loft conversion london"], "steps": self.NEW}
        out = jobs.run_site(site, self.store(), Registry(), os.path.join(self.tmp, "briefs"))
        statuses = {k: v["status"] for k, v in out["steps"].items()}
        self.assertEqual(statuses, {"volumes": "not_configured", "serp_features": "not_configured",
                                    "backlinks": "not_configured"})
        self.assertIn("DATAFORSEO", out["steps"]["backlinks"]["detail"])
        self.assertEqual(self.fake.calls, [])

    def test_no_keywords_skips_volumes_and_serp_features(self):
        site = {"domain": "example.org", "steps": self.NEW}
        out = jobs.run_site(site, self.store(), Registry(), os.path.join(self.tmp, "briefs"))
        statuses = {k: v["status"] for k, v in out["steps"].items()}
        self.assertEqual(statuses, {"volumes": "skipped", "serp_features": "skipped", "backlinks": "not_configured"})
        self.assertEqual(out["steps"]["volumes"]["detail"], "no keywords")
        self.assertEqual(out["steps"]["serp_features"]["detail"], "no keywords")
        self.assertEqual(self.fake.calls, [])

    def test_volumes_with_dataforseo_land_in_keyword_volumes(self):
        os.environ["DATAFORSEO_LOGIN"], os.environ["DATAFORSEO_PASSWORD"] = "l", "p"
        self.fake.routes["search_volume/live"] = (200, {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [
            {"keyword": "alpha", "search_volume": 1300, "competition": "LOW", "cpc": 1.2,
             "monthly_searches": [{"year": 2026, "month": 11, "search_volume": 1600}]}]}]})
        store = self.store()
        site = {"domain": "example.com", "keywords": ["Alpha"], "steps": ["volumes"]}
        out = jobs.run_site(site, store, Registry(), os.path.join(self.tmp, "briefs"))
        self.assertEqual(out["steps"]["volumes"]["status"], "ok")
        self.assertEqual(out["steps"]["volumes"]["result"]["returned"], 1)
        rows = store.query("SELECT keyword, country, avg_monthly_searches, source FROM keyword_volumes")
        self.assertEqual(rows, [{"keyword": "alpha", "country": "gb", "avg_monthly_searches": 1300,
                                 "source": "dataforseo_keywords"}])

    def test_serp_features_with_serpapi_land_in_serp_features(self):
        os.environ["SERPAPI_KEY"] = "s"
        self.fake.routes["serpapi.com"] = (200, {
            "ai_overview": {"text_blocks": [{"snippet": "x"}], "references": [{"link": "https://www.own.example/a"}]},
            "organic_results": [{"position": 4, "link": "https://own.example/a", "title": "t"}]})
        store = self.store()
        site = {"domain": "own.example", "keywords": ["KW"], "steps": ["serp_features"]}
        out = jobs.run_site(site, store, Registry(), os.path.join(self.tmp, "briefs"))
        step = out["steps"]["serp_features"]
        self.assertEqual(step["status"], "ok")
        self.assertIn("1 keywords checked", step["detail"])
        rows = store.query("SELECT keyword, ai_overview_present, own_cited_in_ai_overview, organic_own_position FROM serp_features")
        self.assertEqual(rows, [{"keyword": "kw", "ai_overview_present": 1, "own_cited_in_ai_overview": 1,
                                 "organic_own_position": 4}])

    def test_serp_features_provider_failure_is_error_with_detail(self):
        os.environ["SERPAPI_KEY"] = "s"
        self.fake.routes["serpapi.com"] = (500, {"error": "upstream down"})
        store = self.store()
        site = {"domain": "own.example", "keywords": ["kw"], "steps": ["serp_features"]}
        out = jobs.run_site(site, store, Registry(), os.path.join(self.tmp, "briefs"))
        step = out["steps"]["serp_features"]
        self.assertEqual(step["status"], "error")
        self.assertTrue(step["detail"])
        self.assertEqual(store.query("SELECT COUNT(*) AS n FROM serp_features")[0]["n"], 0)

    def test_backlinks_after_research_saves_domain_metrics(self):
        os.environ["SERPER_API_KEY"] = "k"
        os.environ["DATAFORSEO_LOGIN"], os.environ["DATAFORSEO_PASSWORD"] = "l", "p"
        self.fake.routes["google.serper.dev"] = (200, {"organic": [
            {"position": 1, "title": "R", "link": "https://rival1.example/x"}]})

        def summary(call):
            target = call["body"][0]["target"]
            return 200, {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [
                {"target": target, "backlinks": 500, "referring_domains": 40 if "rival" in target else 3, "rank": 120}]}]}
        self.fake.routes["backlinks/summary/live"] = summary
        store = self.store()
        site = {"domain": "own.example", "keywords": ["kw"], "steps": ["research", "backlinks"]}
        out = jobs.run_site(site, store, Registry(), os.path.join(self.tmp, "briefs"))
        self.assertEqual((out["steps"]["research"]["status"], out["steps"]["backlinks"]["status"]), ("ok", "ok"))
        bl = out["steps"]["backlinks"]["result"]
        self.assertEqual((bl["domains_requested"], bl["saved"]), (2, 2))
        rows = store.query("SELECT domain, value FROM domain_metrics WHERE source='dataforseo_backlinks' "
                           "AND metric='referring_domains' ORDER BY domain")
        self.assertEqual(rows, [{"domain": "own.example", "value": 3.0}, {"domain": "rival1.example", "value": 40.0}])

    def test_backlinks_when_every_request_fails_is_error(self):
        os.environ["DATAFORSEO_LOGIN"], os.environ["DATAFORSEO_PASSWORD"] = "l", "p"
        self.fake.routes["backlinks/summary/live"] = (200, {"status_code": 40000, "status_message": "bad login"})
        site = {"domain": "own.example", "steps": ["backlinks"]}
        out = jobs.run_site(site, self.store(), Registry(), os.path.join(self.tmp, "briefs"))
        self.assertEqual(out["steps"]["backlinks"]["status"], "error")
        self.assertIn("40000", out["steps"]["backlinks"]["detail"])


class TestMain(Base):
    def write_config(self, sites):
        path = os.path.join(self.tmp, "sites.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"db": os.path.join(self.tmp, "m.db"), "briefs_dir": os.path.join(self.tmp, "briefs"),
                       "sites": sites}, fh)
        return path

    def run_main(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = jobs.main(argv)
        return code, buf.getvalue()

    def test_only_domain_and_steps_filter(self):
        path = self.write_config([{"domain": "example.com"}, {"domain": "example.org"}])
        code, text = self.run_main(["--config", path, "--only-domain", "example.org", "--steps", "ai_access"])
        out = json.loads(text)
        self.assertEqual(code, 0)
        self.assertEqual([s["domain"] for s in out["sites"]], ["example.org"])
        self.assertEqual(list(out["sites"][0]["steps"]), ["ai_access"])

    def test_unknown_step_in_flag_is_rejected(self):
        path = self.write_config([{"domain": "example.com"}])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            jobs.main(["--config", path, "--steps", "research,bogus"])

    def test_unknown_domain_and_bad_config_return_2(self):
        path = self.write_config([{"domain": "example.com"}])
        code, text = self.run_main(["--config", path, "--only-domain", "nowhere.example"])
        self.assertEqual(code, 2)
        self.assertIn("no site with domain", json.loads(text)["detail"])
        bad = os.path.join(self.tmp, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            json.dump({"domains": []}, fh)
        code, text = self.run_main(["--config", bad])
        self.assertEqual(code, 2)
        self.assertIn("'sites' list", json.loads(text)["detail"])

    def test_exit_code_is_1_when_a_step_errors(self):
        self.patch(competitors, "research", explode)
        path =self.write_config([{"domain": "example.com", "keywords": ["loft"], "steps": ["research"]}])
        code, text = self.run_main(["--config", path])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(text)["summary"]["steps_error"], 1)

    def test_exit_code_is_0_without_errors(self):
        path = self.write_config([{"domain": "example.com", "keywords": ["loft"],
                                   "steps": ["research", "ai_access", "export_briefs"]}])
        code, text = self.run_main(["--config", path])
        out = json.loads(text)
        self.assertEqual(code, 0)
        self.assertEqual(out["summary"]["steps_error"], 0)
        self.assertEqual(out["summary"]["steps_not_configured"], 1)   # research, no SERP key


if __name__ == "__main__":
    unittest.main()

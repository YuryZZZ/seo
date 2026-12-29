"""Tests for the low-severity review fixes (L4, L5, L6, L8, L11, L12, L13, L16, L20).

Offline: all HTTP goes through http.TRANSPORT, which is replaced with a fake. Every hook,
environment variable and sys.modules entry touched here is restored in tearDown.
"""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from unittest import mock

from search_silo import cli, competitors, http, jobs, site_audit
from search_silo import auth
from search_silo.errors import NotConfigured, SiloError
from search_silo.providers import authority
from search_silo.providers import gsc as gsc_mod
from search_silo.store import Store

ENV_KEYS = ["OPEN_PAGERANK_API_KEY", "K_SERVICE", "GCE_METADATA_HOST", "SEARCH_SILO_DB"]
FAKE_MODULES = ["google", "google.auth", "google.auth.transport", "google.auth.transport.requests"]


class Base(unittest.TestCase):
    def setUp(self):
        self.saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        self.tmp = tempfile.mkdtemp()
        self.calls = []
        self.handler = lambda method, url, body: (404, {})
        self._transport, self._sleep = http.TRANSPORT, http.SLEEP
        http.TRANSPORT, http.SLEEP = self._fake, lambda s: None
        self._token = gsc_mod.google_access_token

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._transport, self._sleep
        gsc_mod.google_access_token = self._token
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _fake(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "body": body})
        status, payload = self.handler(method, url, body)
        return status, json.dumps(payload).encode()

    def db(self, name="t.db"):
        return os.path.join(self.tmp, name)


# ---------------------------------------------------------------- L4 audited_recently

def _ago(days=0.0, hours=0.0):
    return (datetime.now(timezone.utc) - timedelta(days=days, hours=hours)).isoformat(timespec="seconds")


class AuditedRecentlyTests(Base):
    def setUp(self):
        super().setUp()
        self.store = Store(self.db())

    def tearDown(self):
        self.store.close()
        super().tearDown()

    def _audit_at(self, url, fetched_at):
        self.store.save_audit({"url": url, "domain": "example.com", "status": "ok", "status_code": 200})
        self.store.db.execute("UPDATE page_audits SET fetched_at=? WHERE url=?", (fetched_at, url))
        self.store.db.commit()

    def test_row_from_one_day_ago_is_recent(self):
        self._audit_at("https://example.com/a", _ago(days=1))
        self.assertTrue(self.store.audited_recently("https://example.com/a"))

    def test_row_from_thirty_days_ago_is_not_recent(self):
        self._audit_at("https://example.com/a", _ago(days=30))
        self.assertFalse(self.store.audited_recently("https://example.com/a"))

    def test_no_row_is_not_recent(self):
        self.assertFalse(self.store.audited_recently("https://example.com/missing"))

    def test_days_argument_sets_the_window(self):
        self._audit_at("https://example.com/a", _ago(days=10))
        self.assertFalse(self.store.audited_recently("https://example.com/a"))
        self.assertFalse(self.store.audited_recently("https://example.com/a", days=7))
        self.assertTrue(self.store.audited_recently("https://example.com/a", days=30))

    def test_same_day_boundary_is_compared_correctly(self):
        # One hour past the 7-day cutoff. A text comparison of 'T' against the space SQLite's
        # datetime() uses would wrongly call this recent when the date part matches.
        self._audit_at("https://example.com/edge", _ago(days=7, hours=1))
        self.assertFalse(self.store.audited_recently("https://example.com/edge"))
        self._audit_at("https://example.com/inside", _ago(days=6, hours=23))
        self.assertTrue(self.store.audited_recently("https://example.com/inside"))


# ---------------------------------------------------------------- L5 auth reason

class RefreshError(Exception):
    pass


class AuthReasonTests(Base):
    def setUp(self):
        super().setUp()
        self._saved_modules = {name: sys.modules.get(name) for name in FAKE_MODULES}

    def tearDown(self):
        for name, mod in self._saved_modules.items():
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod
        super().tearDown()

    def _install_google_auth(self, default_fn):
        google = types.ModuleType("google")
        auth_mod = types.ModuleType("google.auth")
        transport = types.ModuleType("google.auth.transport")
        requests_mod = types.ModuleType("google.auth.transport.requests")
        requests_mod.Request = lambda: object()
        transport.requests = requests_mod
        auth_mod.transport = transport
        auth_mod.default = default_fn
        google.auth = auth_mod
        for name, mod in zip(FAKE_MODULES, [google, auth_mod, transport, requests_mod]):
            sys.modules[name] = mod

    def test_token_is_returned_when_credentials_work(self):
        creds = types.SimpleNamespace(token="tok-ok", refresh=lambda req: None)
        self._install_google_auth(lambda scopes: (creds, "project"))
        self.assertEqual(auth.google_access_token([auth.GSC_SCOPE]), "tok-ok")

    def test_refused_scope_reason_is_in_not_configured(self):
        def refuse(scopes):
            raise ValueError("invalid_scope: scope refused for service account")
        self._install_google_auth(refuse)
        with self.assertRaises(NotConfigured) as cm:
            auth.google_access_token([auth.GSC_SCOPE])
        text = str(cm.exception)
        self.assertIn("ValueError", text)
        self.assertIn("invalid_scope", text)
        self.assertIn("Application Default Credentials", text)
        self.assertTrue(any("ValueError" in item for item in cm.exception.missing))

    def test_refresh_error_class_is_named(self):
        creds = types.SimpleNamespace(token=None, refresh=mock.Mock(side_effect=RefreshError("token expired")))
        self._install_google_auth(lambda scopes: (creds, None))
        with self.assertRaises(NotConfigured) as cm:
            auth.google_access_token([auth.GSC_SCOPE])
        self.assertIn("RefreshError", str(cm.exception))
        self.assertIn("token expired", str(cm.exception))

    def test_no_token_text_leaks_into_the_error(self):
        def leaky(scopes):
            raise ValueError("refresh failed for ya29.SUPER-SECRET-TOKEN-VALUE and access_token=abc123secret")
        self._install_google_auth(leaky)
        with self.assertRaises(NotConfigured) as cm:
            auth.google_access_token([auth.GSC_SCOPE])
        text = str(cm.exception)
        self.assertNotIn("SUPER-SECRET-TOKEN-VALUE", text)
        self.assertNotIn("abc123secret", text)
        self.assertIn("ValueError", text)

    def test_metadata_server_failure_reason_is_kept(self):
        def refuse(scopes):
            raise ValueError("no credentials")
        self._install_google_auth(refuse)
        os.environ["K_SERVICE"] = "svc"
        with mock.patch("urllib.request.urlopen", side_effect=OSError("connection refused token=abc123secret")):
            with self.assertRaises(NotConfigured) as cm:
                auth.google_access_token([auth.GSC_SCOPE])
        text = str(cm.exception)
        self.assertIn("metadata server failed: OSError", text)
        self.assertIn("connection refused", text)
        self.assertNotIn("abc123secret", text)


# ---------------------------------------------------------------- L6 cli closes its stores

class CliStoreCloseTests(Base):
    def setUp(self):
        super().setUp()
        self.closed = []
        closed = self.closed

        class RecordingStore(Store):
            def close(self_):
                closed.append(self_.path)
                super().close()

        patcher = mock.patch.object(cli, "Store", RecordingStore)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_store_opened_by_main_is_closed(self):
        db = self.db("cli.db")
        scoped = self.db("cli.example.com.db")
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["--db", db, "ai-report", "--own-domain", "example.com"])
        self.assertEqual(code, 0)
        self.assertEqual(self.closed, [scoped])

    def test_store_is_closed_when_the_command_fails(self):
        db = self.db("cli.db")
        scoped = self.db("cli.example.com.db")
        with mock.patch("search_silo.ai_visibility.citation_report", side_effect=SiloError("boom")), \
                contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["--db", db, "ai-report", "--own-domain", "example.com"])
        self.assertEqual(code, 2)
        self.assertEqual(self.closed, [scoped])

    def test_no_store_no_close(self):
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["status"])
        self.assertEqual(code, 0)
        self.assertEqual(self.closed, [])


# ---------------------------------------------------------------- L8 gsc last_truncated

class GscTruncationTests(Base):
    def setUp(self):
        super().setUp()
        gsc_mod.google_access_token = lambda scopes: "test-token"
        self.pages = []

        def handler(method, url, body):
            n = self.pages.pop(0) if self.pages else 0
            return 200, {"rows": [{"keys": [f"q{i}", "/p"], "clicks": 1, "impressions": 2,
                                   "ctr": 0.5, "position": 3} for i in range(n)]}

        self.handler = handler
        self.prov = gsc_mod.GoogleSearchConsole()

    def test_cap_reached_after_full_page_sets_flag(self):
        self.pages = [2, 2, 2]
        rows = self.prov.search_analytics("sc-domain:example.com", "2026-01-01", "2026-01-28",
                                          row_limit=2, max_rows=4)
        self.assertIsInstance(rows, list)
        self.assertEqual(len(rows), 4)
        self.assertTrue(self.prov.last_truncated)
        self.assertEqual(len(self.calls), 2)

    def test_complete_result_clears_flag(self):
        self.pages = [2, 1]
        rows = self.prov.search_analytics("sc-domain:example.com", "2026-01-01", "2026-01-28",
                                          row_limit=2, max_rows=100)
        self.assertEqual(len(rows), 3)
        self.assertFalse(self.prov.last_truncated)

    def test_flag_is_reset_on_the_next_call(self):
        self.pages = [2, 2, 2]
        self.prov.search_analytics("sc-domain:example.com", "2026-01-01", "2026-01-28", row_limit=2, max_rows=4)
        self.assertTrue(self.prov.last_truncated)
        self.pages = [1]
        self.prov.search_analytics("sc-domain:example.com", "2026-01-01", "2026-01-28", row_limit=2, max_rows=4)
        self.assertFalse(self.prov.last_truncated)

    def test_docstring_documents_the_flag(self):
        self.assertIn("last_truncated", gsc_mod.GoogleSearchConsole.search_analytics.__doc__)


# ---------------------------------------------------------------- L11 research step status

class ResearchStepStatusTests(Base):
    def _run(self, serp_status, urls_found=0):
        res = {"keywords": 1, "engines": ["google", "bing"], "serp_status": serp_status,
               "urls_found": urls_found, "domains_found": 0, "audits": {}, "page_speed": {},
               "authority": "skipped"}
        site = {"domain": "example.com", "engines": ["google", "bing"], "country": "gb",
                "language": "en", "top_n": 10, "keywords": ["loft conversion"]}
        store = Store(self.db())
        try:
            with mock.patch.object(competitors, "research", return_value=res):
                return jobs._step_research(site, store, None, self.tmp, {"keywords_used": 0})
        finally:
            store.close()

    def test_all_not_supported_is_an_error_not_ok(self):
        status, detail, _ = self._run({"google:not_supported": 1, "bing:not_supported": 1})
        self.assertEqual(status, "error")
        self.assertIn("not_supported=2", detail)

    def test_all_not_configured_stays_not_configured(self):
        status, detail, _ = self._run({"google:not_configured": 1, "bing:not_configured": 1})
        self.assertEqual(status, "not_configured")
        self.assertIn("no SERP provider configured", detail)

    def test_all_error_is_an_error_with_counts(self):
        status, detail, _ = self._run({"google:error": 1, "bing:error": 1})
        self.assertEqual(status, "error")
        self.assertIn("error=2", detail)

    def test_mixed_not_configured_and_error_is_an_error(self):
        status, detail, _ = self._run({"google:not_configured": 1, "bing:error": 1})
        self.assertEqual(status, "error")
        self.assertIn("not_configured=1", detail)
        self.assertIn("error=1", detail)

    def test_mixed_with_one_ok_stays_ok_and_lists_counts(self):
        status, detail, _ = self._run({"google:ok": 1, "bing:not_supported": 1}, urls_found=3)
        self.assertEqual(status, "ok")
        self.assertIn("3 URLs found", detail)
        self.assertIn("not_supported=1", detail)
        self.assertIn("ok=1", detail)

    def test_all_ok_is_ok(self):
        status, detail, _ = self._run({"google:ok": 2}, urls_found=5)
        self.assertEqual(status, "ok")
        self.assertEqual(detail, "5 URLs found for 1 keywords")


# ---------------------------------------------------------------- L12 summarise blocked statuses

class SummariseBlockedTests(unittest.TestCase):
    def test_blocked_statuses_have_their_own_keys(self):
        pages = [
            {"url": "https://s.example/robots", "domain": "s.example", "status": "blocked_by_robots"},
            {"url": "https://s.example/unsafe", "domain": "s.example", "status": "blocked_unsafe_url"},
            {"url": "https://s.example/broken", "domain": "s.example", "status": "http_error", "status_code": 500},
        ]
        s = site_audit.summarise(pages)
        issues = s["issues"]
        self.assertEqual(issues["blocked_by_robots"], {"count": 1, "examples": ["https://s.example/robots"]})
        self.assertEqual(issues["blocked_unsafe_url"], {"count": 1, "examples": ["https://s.example/unsafe"]})
        self.assertEqual(issues["non_200"], {"count": 1, "examples": ["https://s.example/broken"]})
        self.assertEqual(s["by_status"], {"blocked_by_robots": 1, "blocked_unsafe_url": 1, "http_error": 1})
        self.assertIn("non_200", site_audit.ISSUE_NAMES)

    def test_blocked_examples_are_capped(self):
        pages = [{"url": f"https://s.example/{i}", "domain": "s.example", "status": "blocked_by_robots"}
                 for i in range(7)]
        issues = site_audit.summarise(pages)["issues"]
        self.assertEqual(issues["blocked_by_robots"]["count"], 7)
        self.assertEqual(len(issues["blocked_by_robots"]["examples"]), 5)
        self.assertEqual(issues["non_200"]["count"], 0)


# ---------------------------------------------------------------- L13 indented comments

class KeywordsFileTests(unittest.TestCase):
    def test_indented_comment_lines_are_ignored(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "kw.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("  # indented note\nloft conversion\n\t# tab comment\n# plain\n"
                     "  kitchen extension  \n\n")
        args = argparse.Namespace(keyword=["seed"], keywords_file=path)
        self.assertEqual(cli._keywords(args), ["seed", "loft conversion", "kitchen extension"])


# ---------------------------------------------------------------- L16 domain validation

class DomainValidationTests(unittest.TestCase):
    BAD = ["../x", "a/b", ".hidden", "-x.com", "a..b", "a_b.com", "x" * 254 + ".com", "a..", "a\\b.com"]
    GOOD = ["example.com", "sub.example.co.uk", "my-site.example", "a" * 63 + "." + "a" * 63 + "."
            + "a" * 63 + "." + "a" * 61]

    def test_bad_domains_are_rejected(self):
        for domain in self.BAD:
            with self.subTest(domain=domain):
                with self.assertRaises(ValueError):
                    jobs.validate_config({"sites": [{"domain": domain}]})

    def test_good_domains_are_accepted(self):
        for domain in self.GOOD:
            with self.subTest(domain=domain):
                cfg = jobs.validate_config({"sites": [{"domain": domain}]})
                self.assertEqual(cfg["sites"][0]["domain"], domain)

    def test_rejection_message_is_clear(self):
        with self.assertRaisesRegex(ValueError, "plain host name"):
            jobs.validate_config({"sites": [{"domain": "a..b"}]})


# ---------------------------------------------------------------- L20 authority encoding

class AuthorityEncodingTests(Base):
    def setUp(self):
        super().setUp()
        os.environ["OPEN_PAGERANK_API_KEY"] = "test-opr-key"
        self.handler = lambda method, url, body: (200, {"response": []})

    def test_valid_names_are_sent_and_invalid_ones_are_skipped(self):
        authority.OpenPageRank().ranks(["example.com", "a&b=c.com", "bad/host", "sub.example.co.uk",
                                        "localhost", "x y.com"])
        self.assertEqual(len(self.calls), 1)
        url = self.calls[0]["url"]
        query = urllib.parse.urlsplit(url).query
        self.assertEqual(query, "domains%5B%5D=example.com&domains%5B%5D=sub.example.co.uk")
        for bad in ("a%26b", "a&b", "bad", "localhost", "x%20y", "x y"):
            self.assertNotIn(bad, url)

    def test_nothing_plausible_means_no_request(self):
        out = authority.OpenPageRank().ranks(["a&b", "x y", "localhost"])
        self.assertEqual(out, [])
        self.assertEqual(self.calls, [])

    def test_each_sent_name_is_percent_encoded(self):
        with mock.patch.object(urllib.parse, "quote", wraps=urllib.parse.quote) as quote:
            authority.OpenPageRank().ranks(["example.com"])
        quote.assert_any_call("example.com", safe="")


if __name__ == "__main__":
    unittest.main()

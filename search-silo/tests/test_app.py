"""Desktop app: vault, browser sign-in, Secret Manager matching and the local web server. No network."""
import json, os, tempfile, threading, time, unittest, urllib.error, urllib.parse, urllib.request
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
from unittest import mock

from search_silo import app as appmod, auth, gcloud_bridge, http
from search_silo.errors import NotConfigured
from search_silo.oauth import GOOGLE_ADS_SCOPE, OAuth, parse_google_client
from search_silo.auth import GSC_SCOPE
from search_silo.providers import bing
from search_silo.vault import Vault

CLIENT = json.dumps({"installed": {"client_id": "abc.apps.googleusercontent.com", "client_secret": "csecret", "project_id": "p-1"}})


class FakeServer:
    """Stands in for http.TRANSPORT: records calls and answers from a list of (match, status, data)."""
    def __init__(self): self.calls, self.rules = [], []
    def on(self, part, data, status=200): self.rules.insert(0, (part, status, data)); return self
    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers, dict(urllib.parse.parse_qsl((body or b"").decode("utf-8", "replace")))))
        for part, status, data in self.rules:
            if part in url: return status, json.dumps(data).encode()
        return 404, b"{}"


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.net = FakeServer()
        env = {k: v for k, v in os.environ.items() if k not in appmod.envfile.KNOWN_KEYS}
        env.update(SEARCH_SILO_ENV_FILE=os.devnull)
        for p in (mock.patch.object(http, "TRANSPORT", self.net), mock.patch.object(http, "SLEEP", lambda s: None),
                  mock.patch.dict(os.environ, env, clear=True), mock.patch.object(auth, "TOKEN_SOURCES", []),
                  mock.patch.object(bing, "TOKEN_SOURCE", None), mock.patch.object(appmod, "ROOT", self.dir)):
            p.start(); self.addCleanup(p.stop)

    def google(self, scope=GSC_SCOPE, **extra):
        self.net.on("oauth2.googleapis.com/token", {"access_token": "AT", "refresh_token": "RT-secret", "expires_in": 3600, "scope": scope, **extra})


class VaultTests(Base):
    def test_round_trip_drop_and_privacy(self):
        v = Vault(self.dir)
        v.put("keys", {"A": "s3cret", "B": "x"}); v.drop("keys", ["B", "nope"])
        self.assertEqual(Vault(self.dir).section("keys"), {"A": "s3cret"})
        self.assertNotIn("s3cret", repr(v))
        if not v.encrypted: self.assertEqual(os.stat(v.path).st_mode & 0o777, 0o600)

    def test_damaged_file_is_reported_not_overwritten(self):
        v = Vault(self.dir)
        with open(v.path, "wb") as fh: fh.write(b"junk")
        with self.assertRaises(RuntimeError): v.put("keys", {"A": "1"})
        with open(v.path, "rb") as fh: self.assertEqual(fh.read(), b"junk")


class OAuthTests(Base):
    def setUp(self):
        super().setUp(); self.o = OAuth(Vault(self.dir)); self.o.set_client("google", parse_google_client(CLIENT))

    def begin(self, kind="google_search_console"):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.o.start(kind, "http://127.0.0.1:8765/oauth/google/callback")).query))

    def test_client_file_kinds(self):
        for bad in ("no", "[]", '{"web":{"client_id":"x"}}', '{"installed":{"client_id":"evil"}}'):
            with self.assertRaises(ValueError): parse_google_client(bad)

    def test_full_sign_in_uses_pkce_and_refreshes(self):
        import base64, hashlib
        self.google(); q = self.begin()
        self.assertEqual(self.o.finish("google", {"state": q["state"], "code": "C"}), "google_search_console")
        form = self.net.calls[-1][3]
        self.assertEqual(base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode(), q["code_challenge"])
        self.assertEqual(self.o.google_source([GSC_SCOPE]), "AT")
        self.assertIsNone(self.o.google_source([GOOGLE_ADS_SCOPE]))
        n = len(self.net.calls); self.o.token("google_search_console"); self.assertEqual(len(self.net.calls), n)
        self.o._access.clear(); self.o.token("google_search_console")
        self.assertEqual(self.net.calls[-1][3]["grant_type"], "refresh_token")

    def test_state_is_single_use_and_checked(self):
        self.google(); q = self.begin(); self.o.finish("google", {"state": q["state"], "code": "C"})
        for query in ({"state": q["state"], "code": "C"}, {"state": "x", "code": "C"}, {"code": "C"}):
            with self.assertRaises(ValueError): self.o.finish("google", query)
        q = self.begin()
        with self.assertRaises(ValueError): self.o.finish("bing", {"state": q["state"], "code": "C"})

    def test_flow_expires(self):
        q = self.begin(); self.o.now = lambda: time.time() + 9999
        with self.assertRaises(ValueError): self.o.finish("google", {"state": q["state"], "code": "C"})

    def test_denied_and_unticked_scope_save_nothing(self):
        q = self.begin()
        with self.assertRaises(ValueError): self.o.finish("google", {"state": q["state"], "error": "access_denied"})
        self.google(scope="openid"); q = self.begin()
        with self.assertRaises(ValueError): self.o.finish("google", {"state": q["state"], "code": "C"})
        self.assertIsNone(self.o.info("google_search_console"))

    def test_revoked_sign_in_is_marked_and_outage_is_not(self):
        self.google(); q = self.begin(); self.o.finish("google", {"state": q["state"], "code": "C"}); self.o._access.clear()
        self.net.on("googleapis.com/token", {"error": "server"}, 503)
        with self.assertRaises(Exception): self.o.token("google_search_console")
        self.assertFalse(self.o.info("google_search_console")["broken"])
        self.net.on("googleapis.com/token", {"error": "invalid_grant"}, 400)
        with self.assertRaises(NotConfigured) as cm: self.o.token("google_search_console")
        self.assertTrue(self.o.info("google_search_console")["broken"]); self.assertNotIn("RT-secret", str(cm.exception))

    def test_new_client_drops_old_tokens_and_disconnect_revokes(self):
        self.google(); q = self.begin(); self.o.finish("google", {"state": q["state"], "code": "C"})
        self.net.on("/revoke", {}); self.assertTrue(self.o.disconnect("google_search_console")); self.assertIsNone(self.o.info("google_search_console"))
        q = self.begin(); self.o.finish("google", {"state": q["state"], "code": "C"})
        self.o.set_client("google", {"client_id": "other", "client_secret": ""}); self.assertIsNone(self.o.info("google_search_console"))


class GcloudTests(unittest.TestCase):
    def test_match_prefers_known_names_and_ignores_the_rest(self):
        got = gcloud_bridge.match(["zoho-oauth-token", "perplexity-api-key", "GOOGLE_API_KEY", "google-search-api-key", "brave-search-api-key"])
        self.assertEqual(got, {"PERPLEXITY_API_KEY": "perplexity-api-key", "GOOGLE_API_KEY": "GOOGLE_API_KEY", "BRAVE_SEARCH_API_KEY": "brave-search-api-key"})

    def test_project_id_cannot_smuggle_flags(self):
        for bad in ("--impersonate-service-account=x", "a b", "", "P"):
            with self.assertRaises(gcloud_bridge.GcloudError): gcloud_bridge.check_project(bad)


class ServerTests(Base):
    def setUp(self):
        super().setUp()
        self.app = appmod.App(self.dir, port=0)
        self.app.server = appmod._Server(("127.0.0.1", 0), appmod.make_handler(self.app))
        self.app.port = self.app.server.server_address[1]
        threading.Thread(target=self.app.server.serve_forever, kwargs={"poll_interval": .05}, daemon=True).start()
        self.addCleanup(self.app.server.server_close); self.addCleanup(self.app.server.shutdown)

    def req(self, path, body=None, token=True, host=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.app.port}{path}", data=None if body is None else json.dumps(body).encode())
        if token: r.add_header("X-Silo-Token", self.app.token)
        if host: r.add_header("Host", host)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp: return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e: return e.code, e.read().decode()

    def settle(self, timeout: float = 60.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.app.busy and not self.app.cloud["busy"] and not (self.app.run and self.app.run["running"]): return
            time.sleep(.02)
        self.fail("still busy")

    def test_other_sites_cannot_use_it(self):
        self.assertEqual(self.req("/", host="evil.example")[0], 403)
        self.assertEqual(self.req("/api/state", token=False)[0], 403)
        self.assertEqual(self.req("/api/site", {"domain": "a.com"}, token=False)[0], 403)
        self.assertEqual(self.req("/../vault.json")[0], 404)

    def test_state_never_holds_a_value(self):
        self.app.save_keys({"OPENAI_API_KEY": "sk-VALUE-1234567", "NOT_OURS": "x"})
        self.google(); self.app.google_client(CLIENT)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.app.sign_in("google_search_console")["url"]).query))
        self.net.on("webmasters/v3/sites", {"siteEntry": [{"siteUrl": "sc-domain:a.com", "permissionLevel": "siteOwner"}]})
        status, page = self.req(f"/oauth/google/callback?state={q['state']}&code=C", token=False)
        self.assertEqual(status, 200); self.assertIn("Connected", page); self.settle()
        status, text = self.req("/api/state")
        for secret in ("sk-VALUE", "RT-secret", "csecret", '"AT"', "NOT_OURS"): self.assertNotIn(secret, text)
        conns = {c["id"]: c for c in json.loads(text)["connections"]}
        self.assertTrue(conns["openai"]["connected"]); self.assertTrue(conns["google_search_console"]["connected"])
        self.assertEqual(conns["google_search_console"]["tests"][0]["status"], "pass")
        self.assertEqual(json.loads(self.req("/api/properties")[1])["google"], ["sc-domain:a.com"])

    def test_callback_escapes_and_fails_cleanly(self):
        self.assertEqual(self.req("/oauth/google/callback?state=x&code=y")[0], 400)
        q = None; self.app.google_client(CLIENT)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.app.sign_in("google_ads")["url"]).query))
        status, page = self.req(f"/oauth/google/callback?state={q['state']}&error=%3Cscript%3E")
        self.assertEqual(status, 400); self.assertNotIn("<script>&", page); self.assertIn("&lt;script&gt;", page)

    def test_key_window_saves_and_remove_clears(self):
        with mock.patch.object(self.app, "prompt", return_value={"PERPLEXITY_API_KEY": "pplx-abc"}):
            self.assertEqual(self.req("/api/add-key", {"id": "perplexity"})[0], 200); self.settle()
        self.assertEqual(os.environ["PERPLEXITY_API_KEY"], "pplx-abc")
        self.assertFalse([c for c in self.net.calls if "perplexity" in c[1]])       # paid: never tested unasked
        self.req("/api/disconnect", {"id": "perplexity"}); self.assertNotIn("PERPLEXITY_API_KEY", os.environ)

    def test_cloud_import_reads_only_ticked_keys(self):
        self.app.cloud["project"] = "my-project"; read = []
        with mock.patch.object(gcloud_bridge, "find", return_value={"OPENAI_API_KEY": "o", "BRAVE_SEARCH_API_KEY": "b"}), \
             mock.patch.object(gcloud_bridge, "read", side_effect=lambda p, s: read.append(s) or "val"):
            self.req("/api/cloud/import", {"names": ["BRAVE_SEARCH_API_KEY", "ZOHO"]}); self.settle()
        self.assertEqual(read, ["b"]); self.assertEqual(self.app.vault.names("keys"), ["BRAVE_SEARCH_API_KEY"])

    def test_site_run_report(self):
        self.assertEqual(self.req("/api/site", {"domain": "../x"})[0], 400)
        self.assertEqual(self.req("/api/site", {"domain": "https://www.Example.com/a", "keywords": ["one", "one", ""], "engines": ["google"], "steps": ["research", "export_briefs"]})[0], 200)
        site = self.app.sites()[0]; self.assertEqual(site["keywords"], ["one"])
        self.app.save_keys({"SERPER_API_KEY": "k" * 12})
        self.assertEqual(json.loads(self.req("/api/estimate", {"domain": site["domain"]})[1])["total"], 1)
        self.net.on("serper.dev", {"organic": [{"position": 1, "link": "https://rival.com/p", "title": "Rival", "snippet": ""}]})
        with mock.patch("search_silo.competitors.audit_url", return_value={"url": "https://rival.com/p", "domain": "rival.com", "status": "ok"}, create=True):
            self.assertEqual(self.req("/api/run", {"domain": site["domain"]})[0], 200); self.settle()
        steps = {s["name"]: s for s in self.app.run["sites"][0]["steps"]}
        self.assertEqual(steps["research"]["status"], "ok", steps)
        status, html = self.req("/report/" + site["domain"], token=False); self.assertEqual(status, 200); self.assertIn("rival.com", html); self.assertNotIn("python -m", html)
        self.assertEqual(self.req("/report/other.com", token=False)[0], 400)
        names = json.loads(self.req("/api/briefs/" + site["domain"])[1]); self.assertTrue(names)
        self.assertEqual(self.req(f"/api/briefs/{site['domain']}/{names[0]}")[0], 200)
        self.assertEqual(len(self.app.history()), 1)

    def test_bing_sign_in_uses_bearer_and_falls_back_to_key(self):
        self.app.oauth.set_client("bing", {"client_id": "b", "client_secret": "s"})
        self.net.on("bing.com/webmasters/oauth/token", {"access_token": "BT", "refresh_token": "BR", "expires_in": 3599})
        self.net.on("GetUserSites", {"d": [{"Url": "https://a.com/"}]})
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.app.sign_in("bing")["url"]).query))
        self.assertEqual(q["redirect_uri"], f"http://localhost:{self.app.port}/oauth/bing/callback")
        self.app.finish_sign_in("bing", {"state": q["state"], "code": "C"}); self.settle()
        call = [c for c in self.net.calls if "GetUserSites" in c[1]][-1]
        self.assertEqual(call[2]["Authorization"], "Bearer BT"); self.assertNotIn("apikey", call[1])
        self.app.oauth.disconnect("bing"); self.app.save_keys({"BING_WEBMASTER_API_KEY": "kkkkkkkk"})
        self.app.reg.bing.list_sites(); self.assertIn("apikey", self.net.calls[-1][1])


if __name__ == "__main__":
    unittest.main()

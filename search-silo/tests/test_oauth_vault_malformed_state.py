"""Malformed credential state hardening for Search Silo OAuth and Vault. No network."""
import json, os, shutil, tempfile, unittest, urllib.parse
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
from unittest import mock

from search_silo import http, vault as vault_mod
from search_silo.auth import GSC_SCOPE
from search_silo.errors import NotConfigured, ProviderError
from search_silo.oauth import GOOGLE_REVOKE, OAuth
from search_silo.vault import Vault

G_CLIENT = {"client_id": "abc.apps.googleusercontent.com", "client_secret": "s"}
B_CLIENT = {"client_id": "bing-client", "client_secret": "bs"}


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
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.net = FakeServer()
        for p in (mock.patch.object(http, "TRANSPORT", self.net),
                  mock.patch.object(http, "SLEEP", lambda s: None),
                  mock.patch.object(vault_mod, "_dpapi", lambda data, protect: data)):
            p.start(); self.addCleanup(p.stop)

    def oauth(self, now=1000):
        return OAuth(Vault(self.dir), now=lambda: now)

    def begin(self, o, kind="google_search_console"):
        url = o.start(kind, "http://127.0.0.1:8765/oauth/google/callback")
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


class OAuthMalformedStateTests(Base):
    def test_unknown_kind_and_malformed_saved_tokens_are_inert(self):
        o = self.oauth()
        o.set_client("google", G_CLIENT)
        with self.assertRaises(ValueError):
            o.start("unknown_kind", "http://127.0.0.1:8765/oauth/google/callback")
        self.assertIsNone(o.info("unknown_kind"))
        self.assertIsNone(o.token("unknown_kind"))
        for bad in ({"connected_at": 1}, {"refresh_token": 123}, {"refresh_token": ""}, ["bad"], "string", None):
            v = o.vault
            v.drop("tokens", list(v.names("tokens")))
            if bad is None:
                v.put("tokens", {"google_search_console": None})
            else:
                v.put("tokens", {"google_search_console": bad})
            o._access.clear()
            self.assertIsNone(o.info("google_search_console"), bad)
            self.assertIsNone(o.token("google_search_console"), bad)
            self.assertIsNone(o.google_source([GSC_SCOPE]), bad)
            self.assertFalse(o.disconnect("google_search_console"), bad)
            self.assertIsNone(v.get("tokens", "google_search_console"), bad)
        self.assertEqual(self.net.calls, [])

    def test_disconnect_revokes_only_valid_google_tokens_and_cleans_up(self):
        o = self.oauth()
        o.set_client("google", G_CLIENT)
        o.vault.put("tokens", {"google_search_console": {"refresh_token": "RT-secret"}})
        self.net.on("/revoke", {})
        self.assertTrue(o.disconnect("google_search_console"))
        self.assertEqual(len(self.net.calls), 1)
        method, url, _headers, form = self.net.calls[0]
        self.assertEqual((method, url), ("POST", GOOGLE_REVOKE))
        self.assertEqual(form, {"token": "RT-secret"})
        self.assertIsNone(o.vault.get("tokens", "google_search_console"))
        self.assertEqual(o.vault.names("tokens"), [])

        o.set_client("bing", B_CLIENT)
        o.vault.put("tokens", {"bing": {"refresh_token": "BRT"}})
        before = len(self.net.calls)
        self.assertFalse(o.disconnect("bing"))
        self.assertEqual(len(self.net.calls), before)
        self.assertIsNone(o.vault.get("tokens", "bing"))

        for bad in ({"refresh_token": 42}, ["bad"]):
            o.vault.put("tokens", {"google_search_console": bad})
            before = len(self.net.calls)
            self.assertFalse(o.disconnect("google_search_console"))
            self.assertEqual(len(self.net.calls), before)
            self.assertIsNone(o.vault.get("tokens", "google_search_console"))

    def test_remember_falls_back_on_invalid_expiry_and_rejects_bad_access_token(self):
        o = self.oauth(1000)
        self.assertEqual(o._remember("bing", {"access_token": "AT", "expires_in": "not-a-number"}), "AT")
        self.assertEqual(o._access["bing"], ("AT", 1000 + 3600 - 120))
        o._remember("bing", {"access_token": "AT", "expires_in": None})
        self.assertEqual(o._access["bing"], ("AT", 1000 + 3600 - 120))
        o._remember("bing", {"access_token": "AT", "expires_in": "600"})
        self.assertEqual(o._access["bing"], ("AT", 1000 + 600 - 120))
        o._access.clear()
        for data in ({"expires_in": 3600}, {"access_token": ""}, {"access_token": None}, {"access_token": 123}):
            with self.assertRaises(ProviderError) as cm:
                o._remember("bing", data)
            self.assertIn("no access token", str(cm.exception))
            self.assertNotIn("bing", o._access)

    def test_finish_validates_token_response_and_saves_nothing_on_error(self):
        o = self.oauth(1000)
        o.set_client("google", G_CLIENT)

        self.net.on("oauth2.googleapis.com/token", {
            "access_token": "AT", "refresh_token": "RT", "scope": GSC_SCOPE,
            "expires_in": "7200", "refresh_token_expires_in": "3600"})
        q = self.begin(o)
        self.assertEqual(o.finish("google", {"state": q["state"], "code": "C"}), "google_search_console")
        self.assertEqual(o.vault.get("tokens", "google_search_console"),
                         {"refresh_token": "RT", "connected_at": 1000, "expires_at": 4600})
        self.assertEqual(o.info("google_search_console"),
                         {"connected_at": 1000, "expires_at": 4600, "broken": False})
        self.assertEqual(o._access["google_search_console"], ("AT", 1000 + 7200 - 120))

        for bad in ("not-number", [1]):
            self.net.on("oauth2.googleapis.com/token", {
                "access_token": "AT2", "refresh_token": "RT2", "scope": GSC_SCOPE,
                "refresh_token_expires_in": bad})
            q = self.begin(o)
            with self.assertRaises(ProviderError) as cm:
                o.finish("google", {"state": q["state"], "code": "C"})
            self.assertIn("invalid token lifetime", str(cm.exception))
            self.assertEqual(o.vault.get("tokens", "google_search_console")["refresh_token"], "RT")
            self.assertEqual(o._access["google_search_console"], ("AT", 1000 + 7200 - 120))

        for bad in ({"access_token": "AT3", "refresh_token": "", "scope": GSC_SCOPE},
                    {"access_token": 123, "refresh_token": "RT3", "scope": GSC_SCOPE}):
            self.net.on("oauth2.googleapis.com/token", bad)
            q = self.begin(o)
            with self.assertRaises(ProviderError) as cm:
                o.finish("google", {"state": q["state"], "code": "C"})
            self.assertIn("no lasting access", str(cm.exception))
            self.assertEqual(o.vault.get("tokens", "google_search_console")["refresh_token"], "RT")
            self.assertEqual(o._access["google_search_console"], ("AT", 1000 + 7200 - 120))

        self.net.on("oauth2.googleapis.com/token", {"access_token": "AT4", "refresh_token": "RT4", "scope": GSC_SCOPE})
        q = self.begin(o)
        self.assertEqual(o.finish("google", {"state": q["state"], "code": "C"}), "google_search_console")
        saved = o.vault.get("tokens", "google_search_console")
        self.assertEqual(saved, {"refresh_token": "RT4", "connected_at": 1000})
        self.assertNotIn("expires_at", saved)
        self.assertEqual(o._access["google_search_console"], ("AT4", 1000 + 3600 - 120))

    def test_refresh_malformed_state_and_expired_token(self):
        o = self.oauth(1000)
        o.set_client("google", G_CLIENT)
        o.vault.put("tokens", {"google_search_console": {"refresh_token": "RT-secret", "connected_at": 900}})

        self.net.on("oauth2.googleapis.com/token", {"access_token": None, "refresh_token": "RT-new"})
        with self.assertRaises(ProviderError) as cm:
            o.token("google_search_console")
        self.assertIn("no access token", str(cm.exception))
        self.assertNotIn("RT-secret", str(cm.exception))
        self.assertEqual(o.vault.get("tokens", "google_search_console")["refresh_token"], "RT-secret")
        self.assertNotIn("google_search_console", o._access)

        self.net.on("oauth2.googleapis.com/token", {"access_token": "AT-new", "refresh_token": 99})
        self.assertEqual(o.token("google_search_console"), "AT-new")
        self.assertEqual(o.vault.get("tokens", "google_search_console")["refresh_token"], "RT-secret")

        o._access.clear()
        self.net.on("oauth2.googleapis.com/token", {"access_token": "AT-2", "refresh_token": "RT-new"})
        self.assertEqual(o.token("google_search_console"), "AT-2")
        self.assertEqual(o.vault.get("tokens", "google_search_console")["refresh_token"], "RT-new")

        o._access.clear()
        self.net.on("googleapis.com/token", {"error": "invalid_grant"}, 400)
        with self.assertRaises(NotConfigured) as cm:
            o.token("google_search_console")
        self.assertNotIn("RT-new", str(cm.exception))
        self.assertTrue(o.info("google_search_console")["broken"])

        other = Vault(os.path.join(self.dir, "nocli"))
        other.put("tokens", {"google_search_console": {"refresh_token": "RT-secret"}})
        no_client = OAuth(other, now=lambda: 1000)
        before = len(self.net.calls)
        self.assertIsNone(no_client.token("google_search_console"))
        self.assertEqual(len(self.net.calls), before)


class VaultMalformedSectionTests(Base):
    def raw(self, v, payload):
        with open(v.path, "wb") as fh:
            fh.write(json.dumps(payload).encode("utf-8"))

    def read_raw(self, v):
        with open(v.path, "rb") as fh:
            return json.loads(fh.read().decode("utf-8"))

    def test_malformed_sections_behave_like_empty(self):
        v = Vault(self.dir)
        self.raw(v, {"google": ["bad-list"], "bing": "bad-str", "keys": {"A": "1"}, "other": 5})
        for section in ("google", "bing", "other", "missing"):
            self.assertIsNone(v.get(section, "x"))
            self.assertEqual(v.section(section), {})
            self.assertEqual(v.names(section), [])
        self.assertEqual(v.section("keys"), {"A": "1"})

    def test_put_replaces_malformed_section_and_preserves_others(self):
        v = Vault(self.dir)
        self.raw(v, {"google": ["bad-list"], "bing": "bad-str", "keys": {"A": "1"}, "other": 5})
        v.put("google", {"client_id": "x"})
        self.assertEqual(self.read_raw(v), {"google": {"client_id": "x"}, "bing": "bad-str",
                                            "keys": {"A": "1"}, "other": 5})
        v.put("google", {"client_secret": "y"})
        self.assertEqual(v.section("google"), {"client_id": "x", "client_secret": "y"})
        v.put("bing", {"refresh_token": "BRT"})
        self.assertEqual(self.read_raw(v), {"google": {"client_id": "x", "client_secret": "y"},
                                            "bing": {"refresh_token": "BRT"}, "keys": {"A": "1"}, "other": 5})

    def test_drop_normalizes_malformed_sections_and_preserves_names(self):
        v = Vault(self.dir)
        self.raw(v, {"google": ["bad-list"], "bing": "bad-str", "keys": {"A": "1"}})
        v.drop("google", ["x"])
        v.drop("bing", ["x"])
        v.drop("missing", ["x"])
        self.assertEqual(self.read_raw(v), {"google": {}, "bing": {}, "keys": {"A": "1"}})
        v.put("keys", {"B": "2"})
        v.drop("keys", ["A", "nope"])
        self.assertEqual(v.section("keys"), {"B": "2"})

    def test_top_level_non_dict_is_treated_as_empty_and_recoverable(self):
        v = Vault(self.dir)
        for payload in (["bad"], [], "string", 123):
            self.raw(v, payload)
            self.assertIsNone(v.get("keys", "A"))
            self.assertEqual(v.section("keys"), {})
            v.put("keys", {"A": "1"})
            self.assertEqual(self.read_raw(v), {"keys": {"A": "1"}})

    def test_damaged_file_still_raises_and_is_preserved(self):
        v = Vault(self.dir)
        with open(v.path, "wb") as fh:
            fh.write(b"junk")
        for call in (lambda: v.get("keys", "A"), lambda: v.section("keys"),
                     lambda: v.put("keys", {"A": "1"}), lambda: v.drop("keys", ["A"])):
            with self.assertRaises(RuntimeError):
                call()
        with open(v.path, "rb") as fh:
            self.assertEqual(fh.read(), b"junk")


if __name__ == "__main__":
    unittest.main()

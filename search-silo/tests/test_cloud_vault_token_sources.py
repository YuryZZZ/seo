from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from search_silo import api, auth, cloud_vault, jobs
from search_silo.providers import bing as bing_mod
from search_silo.store import Store, resolve_db_target


class _FakeResp:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self) -> "_FakeResp":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


class TestDbTargetResolution(unittest.TestCase):
    _ENV_VARS = (
        "SEARCH_SILO_DB",
        "DATABASE_URL",
        "VAULT_ENCRYPTION_KEY",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "BING_CLIENT_ID",
        "BING_CLIENT_SECRET",
    )

    def setUp(self) -> None:
        self._backup: dict[str, str | None] = {}
        for var in self._ENV_VARS:
            self._backup[var] = os.environ.pop(var, None)
        self.tmp = tempfile.mkdtemp(prefix="silo-task134-db-")

    def tearDown(self) -> None:
        for var, old in self._backup.items():
            if old is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_resolve_db_target_precedence(self) -> None:
        self.assertEqual(resolve_db_target(), "search_silo.db")
        os.environ["DATABASE_URL"] = " from-db.db "
        self.assertEqual(resolve_db_target(), "from-db.db")
        os.environ["SEARCH_SILO_DB"] = " from-silo.db "
        self.assertEqual(resolve_db_target(), "from-silo.db")
        self.assertEqual(resolve_db_target("  explicit.db  "), "explicit.db")
        self.assertEqual(resolve_db_target("   "), "from-silo.db")

    def test_jobs_db_path_for_uses_database_url(self) -> None:
        self.assertEqual(jobs.db_path_for(None, "a.example"), "search_silo.a.example.db")
        sqlite_path = os.path.join(self.tmp, "data.db")
        os.environ["DATABASE_URL"] = sqlite_path
        root, ext = os.path.splitext(sqlite_path)
        self.assertEqual(jobs.db_path_for(None, "a.example"), f"{root}.a.example{ext}")
        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmp, "silo.db")
        root2, _ = os.path.splitext(os.environ["SEARCH_SILO_DB"])
        self.assertEqual(jobs.db_path_for(None, "a.example"), f"{root2}.a.example.db")
        self.assertEqual(jobs.db_path_for("explicit.db", "a.example"), "explicit.a.example.db")

    def test_jobs_db_path_for_keeps_postgres_dsn_from_database_url(self) -> None:
        dsn = "postgresql://user:pass@localhost:5432/silo"
        os.environ["DATABASE_URL"] = dsn
        self.assertEqual(jobs.db_path_for(None, "a.example"), dsn)
        os.environ["DATABASE_URL"] = "postgresql://user:pass@localhost:5432/{domain}"
        self.assertEqual(
            jobs.db_path_for(None, "a.example"),
            "postgresql://user:pass@localhost:5432/a.example",
        )

    def test_store_uses_database_url_fallback(self) -> None:
        sqlite_path = os.path.join(self.tmp, "store.db")
        os.environ["DATABASE_URL"] = sqlite_path
        store = Store()
        try:
            self.assertEqual(store.path, sqlite_path)
            self.assertFalse(store.is_postgres)
        finally:
            store.close()
        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmp, "silo.db")
        store2 = Store()
        try:
            self.assertEqual(store2.path, os.environ["SEARCH_SILO_DB"])
        finally:
            store2.close()


class TestCloudVaultDbTargetAndTokenSources(unittest.TestCase):
    _ENV_VARS = (
        "SEARCH_SILO_DB",
        "DATABASE_URL",
        "VAULT_ENCRYPTION_KEY",
        "SESSION_SECRET_KEY",
        "SEARCH_SILO_API_TOKEN",
        "SERPER_API_KEY",
        "BING_WEBMASTER_API_KEY",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "BING_CLIENT_ID",
        "BING_CLIENT_SECRET",
        "MS_CLIENT_ID",
        "MS_CLIENT_SECRET",
        "K_SERVICE",
        "CLOUD_RUN_JOB",
        "SEARCH_SILO_ENV",
        "SEARCH_SILO_STRICT_VAULT",
        "SEARCH_SILO_ALLOW_DEV_VAULT",
    )

    def setUp(self) -> None:
        self._backup: dict[str, str | None] = {}
        for var in self._ENV_VARS:
            self._backup[var] = os.environ.pop(var, None)
        os.environ["VAULT_ENCRYPTION_KEY"] = "task-134-test-vault-key"
        self._orig_token_sources = list(auth.TOKEN_SOURCES)
        self._orig_bing_source = bing_mod.TOKEN_SOURCE
        self.tmp = tempfile.mkdtemp(prefix="silo-task134-vault-")

    def tearDown(self) -> None:
        auth.TOKEN_SOURCES[:] = self._orig_token_sources
        bing_mod.TOKEN_SOURCE = self._orig_bing_source
        for var, old in self._backup.items():
            if old is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _init_db(self, name: str = "vault.db") -> str:
        path = os.path.join(self.tmp, name)
        store = Store(path)
        store.close()
        return path

    # --- DB target resolution in vault / api / token sources ---

    def test_open_existing_vault_store_none_when_unconfigured_and_creates_no_file(self) -> None:
        old_cwd = os.getcwd()
        os.chdir(self.tmp)
        try:
            self.assertIsNone(cloud_vault._open_existing_vault_store())
            self.assertFalse(os.path.exists(os.path.join(self.tmp, "search_silo.db")))
        finally:
            os.chdir(old_cwd)

    def test_open_existing_vault_store_uses_existing_search_silo_db(self) -> None:
        db = self._init_db("silo.db")
        os.environ["SEARCH_SILO_DB"] = db
        store = cloud_vault._open_existing_vault_store()
        self.assertIsNotNone(store)
        try:
            self.assertEqual(store.path, db)
        finally:
            store.close()

    def test_open_existing_vault_store_falls_back_to_database_url(self) -> None:
        db = self._init_db("pg_fallback.db")
        os.environ["DATABASE_URL"] = db
        store = cloud_vault._open_existing_vault_store()
        self.assertIsNotNone(store)
        try:
            self.assertEqual(store.path, db)
        finally:
            store.close()

    def test_open_existing_vault_store_prefers_search_silo_db_over_database_url(self) -> None:
        db1 = self._init_db("preferred.db")
        db2 = self._init_db("other.db")
        os.environ["SEARCH_SILO_DB"] = db1
        os.environ["DATABASE_URL"] = db2
        store = cloud_vault._open_existing_vault_store()
        self.assertIsNotNone(store)
        try:
            self.assertEqual(store.path, db1)
        finally:
            store.close()

    def test_open_existing_vault_store_returns_none_for_missing_sqlite_file(self) -> None:
        os.environ["DATABASE_URL"] = os.path.join(self.tmp, "does-not-exist.db")
        self.assertIsNone(cloud_vault._open_existing_vault_store())

    def test_open_existing_vault_store_passes_postgres_dsn_from_database_url(self) -> None:
        dsn = "postgresql://user:pass@localhost:5432/silo"
        os.environ["DATABASE_URL"] = dsn
        sentinel = object()
        with mock.patch.object(cloud_vault, "Store", return_value=sentinel) as patched:
            got = cloud_vault._open_existing_vault_store()
        self.assertIs(got, sentinel)
        patched.assert_called_once_with(dsn)

    def test_api_vault_store_honors_database_url_and_precedence(self) -> None:
        db = self._init_db("api_vault.db")
        os.environ["DATABASE_URL"] = db
        store = api._vault_store()
        try:
            self.assertEqual(store.path, db)
        finally:
            store.close()
        db2 = self._init_db("api_vault_preferred.db")
        os.environ["SEARCH_SILO_DB"] = db2
        store2 = api._vault_store()
        try:
            self.assertEqual(store2.path, db2)
        finally:
            store2.close()

    # --- OAuth refresh / token sources ---

    def test_refresh_oauth_record_returns_unexpired_access_token(self) -> None:
        db = self._init_db("unexpired.db")
        store = Store(db)
        try:
            cloud_vault.put_secret(store, "oauth_tokens", "google_search_console", {
                "access_token": "still-valid",
                "refresh_token": "r",
                "expires_at": int(time.time()) + 3600,
                "family": "google",
            })
            with mock.patch.object(cloud_vault, "no_redirect_urlopen", side_effect=AssertionError("network must not be called")):
                self.assertEqual(cloud_vault._refresh_oauth_record(store, "google_search_console"), "still-valid")
        finally:
            store.close()

    def test_refresh_oauth_record_refreshes_expired_google_and_bing_tokens(self) -> None:
        db = self._init_db("refresh.db")
        store = Store(db)
        try:
            cloud_vault.save_oauth_client(store, "google", "g-cid", "g-secret")
            cloud_vault.save_oauth_client(store, "bing", "b-cid", "b-secret")
            cloud_vault.put_secret(store, "oauth_tokens", "google_search_console", {
                "access_token": "old-google",
                "refresh_token": "g-refresh",
                "expires_at": int(time.time()) - 60,
                "family": "google",
            })
            cloud_vault.put_secret(store, "oauth_tokens", "bing", {
                "access_token": "old-bing",
                "refresh_token": "b-refresh",
                "expires_at": int(time.time()) - 60,
                "family": "bing",
            })

            calls: list[tuple[str, str]] = []

            def fake_open(req, timeout=None):
                body = req.data.decode("utf-8")
                calls.append((req.full_url, body))
                if req.full_url == cloud_vault.GOOGLE_TOKEN_URL:
                    return _FakeResp({"access_token": "new-google", "expires_in": 3600, "refresh_token": "g-refresh-2"})
                if req.full_url == cloud_vault.BING_TOKEN_URL:
                    return _FakeResp({"access_token": "new-bing", "expires_in": 3600})
                raise AssertionError(f"unexpected URL: {req.full_url}")

            with mock.patch.object(cloud_vault, "no_redirect_urlopen", side_effect=fake_open):
                g = cloud_vault._refresh_oauth_record(store, "google_search_console")
                b = cloud_vault._refresh_oauth_record(store, "bing")

            self.assertEqual(g, "new-google")
            self.assertEqual(b, "new-bing")
            self.assertEqual(calls[0][0], cloud_vault.GOOGLE_TOKEN_URL)
            self.assertIn("grant_type=refresh_token", calls[0][1])
            self.assertIn("client_id=g-cid", calls[0][1])
            self.assertEqual(calls[1][0], cloud_vault.BING_TOKEN_URL)
            self.assertIn("client_id=b-cid", calls[1][1])

            g_rec = cloud_vault.get_secret(store, "oauth_tokens", "google_search_console")
            self.assertEqual(g_rec["access_token"], "new-google")
            self.assertEqual(g_rec["refresh_token"], "g-refresh-2")
            self.assertGreater(g_rec["expires_at"], time.time())
            b_rec = cloud_vault.get_secret(store, "oauth_tokens", "bing")
            self.assertEqual(b_rec["access_token"], "new-bing")
            self.assertEqual(b_rec["refresh_token"], "b-refresh")
            self.assertGreater(b_rec["expires_at"], time.time())
        finally:
            store.close()

    def test_refresh_oauth_record_returns_none_on_missing_or_invalid_inputs(self) -> None:
        db = self._init_db("invalid.db")
        store = Store(db)
        try:
            self.assertIsNone(cloud_vault._refresh_oauth_record(store, "google_search_console"))

            cloud_vault.put_secret(store, "oauth_tokens", "google_search_console", {
                "access_token": "old",
                "refresh_token": "",
                "expires_at": int(time.time()) - 60,
                "family": "google",
            })
            self.assertIsNone(cloud_vault._refresh_oauth_record(store, "google_search_console"))

            cloud_vault.put_secret(store, "oauth_tokens", "google_search_console", {
                "access_token": "old",
                "refresh_token": "r",
                "expires_at": int(time.time()) - 60,
                "family": "google",
            })
            # No client in vault or env.
            self.assertIsNone(cloud_vault._refresh_oauth_record(store, "google_search_console"))

            cloud_vault.save_oauth_client(store, "google", "g-cid", "g-secret")
            with mock.patch.object(cloud_vault, "no_redirect_urlopen", side_effect=OSError("boom")):
                self.assertIsNone(cloud_vault._refresh_oauth_record(store, "google_search_console"))

            with mock.patch.object(cloud_vault, "no_redirect_urlopen", return_value=_FakeResp({"error": "invalid_grant"})):
                self.assertIsNone(cloud_vault._refresh_oauth_record(store, "google_search_console"))
        finally:
            store.close()

    def test_google_token_source_maps_scopes_and_uses_database_url_vault(self) -> None:
        db = self._init_db("token_source.db")
        store = Store(db)
        try:
            cloud_vault.put_secret(store, "oauth_tokens", "google_search_console", {
                "access_token": "gsc-tok",
                "refresh_token": "r",
                "expires_at": int(time.time()) + 3600,
                "family": "google",
            })
            cloud_vault.put_secret(store, "oauth_tokens", "google_ads", {
                "access_token": "ads-tok",
                "refresh_token": "r",
                "expires_at": int(time.time()) + 3600,
                "family": "google",
            })
        finally:
            store.close()
        os.environ["DATABASE_URL"] = db
        self.assertEqual(
            cloud_vault._cloud_google_token_source(["https://www.googleapis.com/auth/webmasters.readonly"]),
            "gsc-tok",
        )
        self.assertEqual(
            cloud_vault._cloud_google_token_source(["https://www.googleapis.com/auth/adwords"]),
            "ads-tok",
        )
        with mock.patch.object(cloud_vault, "_open_existing_vault_store", side_effect=AssertionError("should not open store")):
            self.assertIsNone(cloud_vault._cloud_google_token_source(["openid", "email"]))
        os.environ.pop("DATABASE_URL", None)
        self.assertIsNone(
            cloud_vault._cloud_google_token_source(["https://www.googleapis.com/auth/webmasters.readonly"])
        )

    def test_bing_token_source_uses_database_url_vault(self) -> None:
        db = self._init_db("bing_source.db")
        store = Store(db)
        try:
            cloud_vault.put_secret(store, "oauth_tokens", "bing", {
                "access_token": "bing-tok",
                "refresh_token": "r",
                "expires_at": int(time.time()) + 3600,
                "family": "bing",
            })
        finally:
            store.close()
        os.environ["DATABASE_URL"] = db
        self.assertEqual(cloud_vault._cloud_bing_token_source(), "bing-tok")
        os.environ.pop("DATABASE_URL", None)
        self.assertIsNone(cloud_vault._cloud_bing_token_source())

    def test_install_token_sources_is_idempotent_and_wires_bing(self) -> None:
        auth.TOKEN_SOURCES[:] = [src for src in auth.TOKEN_SOURCES if src is not cloud_vault._cloud_google_token_source]
        dummy = lambda scopes: None  # noqa: E731
        auth.TOKEN_SOURCES.append(dummy)
        cloud_vault.install_token_sources()
        cloud_vault.install_token_sources()
        self.assertIs(auth.TOKEN_SOURCES[0], cloud_vault._cloud_google_token_source)
        self.assertEqual(auth.TOKEN_SOURCES.count(cloud_vault._cloud_google_token_source), 1)
        self.assertIn(dummy, auth.TOKEN_SOURCES)
        self.assertIs(bing_mod.TOKEN_SOURCE, cloud_vault._cloud_bing_token_source)

    # --- save_api_keys / sync_cloud_credentials_to_env ---

    def test_save_api_keys_delete_removes_vault_row_and_stale_env(self) -> None:
        db = self._init_db("keys.db")
        store = Store(db)
        try:
            saved = cloud_vault.save_api_keys(store, {"serper_api_key": "secret-1"})
            self.assertEqual(saved, ["SERPER_API_KEY"])
            self.assertIsNotNone(store.get_cloud_credential("keys", "SERPER_API_KEY"))
            self.assertEqual(os.environ.get("SERPER_API_KEY"), "secret-1")

            removed = cloud_vault.save_api_keys(store, {"SERPER_API_KEY": "   "})
            self.assertEqual(removed, [])
            self.assertIsNone(store.get_cloud_credential("keys", "SERPER_API_KEY"))
            self.assertNotIn("SERPER_API_KEY", os.environ)

            # Env-injected secret (not present in vault) is preserved on empty save.
            os.environ["BING_WEBMASTER_API_KEY"] = "env-injected"
            cloud_vault.save_api_keys(store, {"BING_WEBMASTER_API_KEY": ""})
            self.assertEqual(os.environ.get("BING_WEBMASTER_API_KEY"), "env-injected")

            # Unknown names skipped; sensitive destination keys rejected.
            self.assertEqual(cloud_vault.save_api_keys(store, {"NOT_A_REAL_KEY": "x"}), [])
            with self.assertRaises(ValueError):
                cloud_vault.save_api_keys(store, {"LANGFUSE_HOST": "https://cloud.langfuse.com"})
        finally:
            store.close()

    def test_sync_cloud_credentials_to_env_preserves_injected_env_and_wires_sources(self) -> None:
        db = self._init_db("sync.db")
        store = Store(db)
        try:
            cloud_vault.save_api_keys(store, {"SERPER_API_KEY": "from-vault"})
        finally:
            store.close()
        os.environ.pop("SERPER_API_KEY", None)
        os.environ["BING_WEBMASTER_API_KEY"] = "injected"
        auth.TOKEN_SOURCES[:] = [src for src in auth.TOKEN_SOURCES if src is not cloud_vault._cloud_google_token_source]

        store2 = Store(db)
        try:
            loaded = cloud_vault.sync_cloud_credentials_to_env(store2)
        finally:
            store2.close()
        self.assertEqual(loaded, ["SERPER_API_KEY"])
        self.assertEqual(os.environ.get("SERPER_API_KEY"), "from-vault")
        self.assertEqual(os.environ.get("BING_WEBMASTER_API_KEY"), "injected")
        self.assertIn(cloud_vault._cloud_google_token_source, auth.TOKEN_SOURCES)
        self.assertIs(bing_mod.TOKEN_SOURCE, cloud_vault._cloud_bing_token_source)


if __name__ == "__main__":
    unittest.main()

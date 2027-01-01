"""Regression tests verifying that EVERY search, audit, and run is automatically
recorded in DB (serp_snapshots, page_audits, and job_runs) and exposed via GET /silo/runs.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api as silo_api
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store

TOKEN = "db-recording-test-token"


class TestSearchAndRunDbRecording(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="silo_db_rec_")
        self.db_path = os.path.join(self.tmp, "search_silo.db")
        self._saved_env = {
            k: os.environ.get(k)
            for k in ("SEARCH_SILO_DB", "SEARCH_SILO_API_TOKEN", "SESSION_SECRET_KEY")
        }
        os.environ["SEARCH_SILO_DB"] = self.db_path
        os.environ["SEARCH_SILO_API_TOKEN"] = TOKEN
        os.environ["SESSION_SECRET_KEY"] = "test-session-secret"
        self.client = TestClient(silo_api.app)
        self.headers = {"X-Silo-Token": TOKEN}

    def tearDown(self):
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_serp_and_audit_record_in_db_even_when_save_false(self):
        fake_resp = SerpResponse(
            engine="brave",
            provider="brave",
            query="jct payment notice uk",
            status="ok",
            items=[SerpItem(position=1, title="Rival", url="https://rival.co.uk/pay", snippet="...")],
        )
        fake_audit = {
            "url": "https://rival.co.uk/pay",
            "domain": "rival.co.uk",
            "status": "ok",
            "status_code": 200,
            "word_count": 1850,
            "h2_count": 8,
            "schema_types": ["Article"],
        }
        with (
            patch.object(silo_api.reg, "serp_multi", return_value=[fake_resp]),
            patch.object(silo_api, "audit_url", return_value=fake_audit),
        ):
            # save=false default STILL persists SERP & job_runs
            r_serp = self.client.get(
                "/serp",
                params={"q": "jct payment notice uk", "engines": "brave", "own_domain": "costsandcontracts.co.uk"},
                headers=self.headers,
            )
            self.assertEqual(r_serp.status_code, 200)

            r_audit = self.client.get(
                "/audit",
                params={"url": "https://rival.co.uk/pay", "own_domain": "costsandcontracts.co.uk"},
                headers=self.headers,
            )
            self.assertEqual(r_audit.status_code, 200)

            # save=true without own_domain preserves existing 422 guard
            r_bad = self.client.get(
                "/serp",
                params={"q": "jct payment notice uk", "engines": "brave", "save": "true"},
                headers=self.headers,
            )
            self.assertEqual(r_bad.status_code, 422)

        r_runs = self.client.get(
            "/silo/runs",
            params={"own_domain": "costsandcontracts.co.uk", "limit": 20},
            headers=self.headers,
        )
        self.assertEqual(r_runs.status_code, 200)
        body = r_runs.json()
        steps = [r["steps"][0] for r in body["runs"] if r.get("steps")]
        self.assertIn("serp", steps)
        self.assertIn("page_audit", steps)

        # Verify actual DB tables contain both the SERP snapshot and page audit
        store = Store(os.path.join(self.tmp, "search_silo.costsandcontracts.co.uk.db"), site_domain="costsandcontracts.co.uk")
        try:
            snaps = store.query("SELECT keyword, engine FROM serp_snapshots")
            auds = store.query("SELECT url, word_count FROM page_audits")
            self.assertEqual(len(snaps), 1)
            self.assertEqual(snaps[0]["keyword"], "jct payment notice uk")
            self.assertEqual(len(auds), 1)
            self.assertEqual(auds[0]["word_count"], 1850)
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()

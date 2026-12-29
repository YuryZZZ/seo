"""Tests for PostgreSQL Store support, interval scheduling, and leadenrich secret aliases."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from search_silo import app as appmod, gcloud_bridge, jobs
from search_silo.store import SCHEMA_POSTGRES, _qmark_to_pyformat, is_postgres_dsn


class PostgresAndScheduleTests(unittest.TestCase):
    def test_postgres_dsn_detection_and_db_path_for(self) -> None:
        dsn = "postgresql://user:pass@127.0.0.1:5432/search_silo"
        self.assertTrue(is_postgres_dsn(dsn))
        self.assertTrue(is_postgres_dsn("postgres://localhost/db"))
        self.assertFalse(is_postgres_dsn("search_silo.db"))
        self.assertEqual(jobs.db_path_for(dsn, "example.com"), dsn)
        self.assertEqual(
            jobs.db_path_for("postgresql://u:p@h/{domain}", "example.com"),
            "postgresql://u:p@h/example.com",
        )

    def test_qmark_to_pyformat_preserves_quoted_literals(self) -> None:
        sql = "SELECT * FROM t WHERE url = 'https://a.com/?x=1' AND id = ? AND note = 'it''s ? ok' AND k = ?"
        expected = "SELECT * FROM t WHERE url = 'https://a.com/?x=1' AND id = %s AND note = 'it''s ? ok' AND k = %s"
        self.assertEqual(_qmark_to_pyformat(sql), expected)

    def test_schema_postgres_uses_bigserial(self) -> None:
        self.assertIn("BIGSERIAL PRIMARY KEY", SCHEMA_POSTGRES)
        self.assertNotIn("AUTOINCREMENT", SCHEMA_POSTGRES)

    def test_gcloud_bridge_matches_leadenrich_secret_names(self) -> None:
        found = gcloud_bridge.match([
            "BRAVE_API_KEY",
            "GEMINI_API_KEY",
            "OPENAI_API_KEY",
            "PERPLEXITY_API_KEY",
            "google-search-api-key",
        ])
        self.assertEqual(found["BRAVE_SEARCH_API_KEY"], "BRAVE_API_KEY")
        self.assertEqual(found["GOOGLE_API_KEY"], "google-search-api-key")
        self.assertEqual(found["GEMINI_API_KEY"], "GEMINI_API_KEY")
        self.assertEqual(found["OPENAI_API_KEY"], "OPENAI_API_KEY")
        self.assertEqual(found["PERPLEXITY_API_KEY"], "PERPLEXITY_API_KEY")

    def test_interval_schedule_every_15_minutes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            a = appmod.App(folder=tmp, port=0)
            captured: list[list[str]] = []

            def fake_run(args, **kwargs):
                captured.append(args)
                return subprocess.CompletedProcess(args, 0, "", "")

            with patch.object(sys, "platform", "win32"), patch.object(subprocess, "run", side_effect=fake_run):
                a.set_schedule("every:15")
                self.assertEqual(a.vault.get("settings", "schedule"), "every:15")
                self.assertIn("MINUTE", captured[-1])
                self.assertIn("15", captured[-1])

                a.set_schedule("07:30")
                self.assertEqual(a.vault.get("settings", "schedule"), "07:30")
                self.assertIn("DAILY", captured[-1])
                self.assertIn("07:30", captured[-1])

                with self.assertRaises(appmod.UserError):
                    a.set_schedule("every:2")


if __name__ == "__main__":
    unittest.main()

"""Tests for search_silo.jobs queue polling, Postgres schema alignment, deploy script hardening, and flow JSON hygiene."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from search_silo import jobs
from search_silo.store import Store

SEARCH_SILO_ROOT = Path(__file__).resolve().parent.parent


class JobsQueueTests(unittest.TestCase):
    def _write_config(self, tmpdir: str, sites: list[dict], db_name: str = "silo.db") -> str:
        cfg_path = os.path.join(tmpdir, "sites.json")
        db_path = os.path.join(tmpdir, db_name)
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"db": db_path, "sites": sites}, fh)
        return cfg_path

    def _run_cli(self, argv: list[str]) -> tuple[int, dict]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = jobs.main(argv)
        return rc, json.loads(buf.getvalue())

    def test_poll_queue_creates_missing_table_and_reports_idle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            site_db = os.path.join(tmp, "silo.example.com.db")
            conn = sqlite3.connect(site_db)
            try:
                # Simulate legacy DB created without job_runs table.
                conn.execute("CREATE TABLE IF NOT EXISTS legacy_meta (k TEXT PRIMARY KEY)")
                conn.commit()
            finally:
                conn.close()

            cfg_path = self._write_config(tmp, [{"domain": "example.com"}])
            rc, out = self._run_cli(["--config", cfg_path, "--poll-queue"])
            self.assertEqual(rc, 0)
            self.assertEqual(out["status"], "idle")
            self.assertEqual(out["queued_jobs"], 0)
            self.assertEqual(out["external_api_calls"], 0)
            self.assertEqual(out["sites_checked"], 1)

            conn = sqlite3.connect(site_db)
            try:
                tbl = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='job_runs'"
                ).fetchone()
                self.assertIsNotNone(tbl)
            finally:
                conn.close()

    def test_poll_queue_counts_queued_jobs_and_ignores_finished(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = self._write_config(
                tmp,
                [{"domain": "alpha.co.uk"}, {"domain": "bravo.co.uk"}],
            )
            st_a = Store(jobs.db_path_for(os.path.join(tmp, "silo.db"), "alpha.co.uk"), site_domain="alpha.co.uk")
            st_b = Store(jobs.db_path_for(os.path.join(tmp, "silo.db"), "bravo.co.uk"), site_domain="bravo.co.uk")
            try:
                st_a.enqueue_job("alpha.co.uk", ["research"])
                st_a._exec(
                    "INSERT INTO job_runs (site_domain, steps_json, status, created_at) VALUES (?,?,?,?)",
                    ("alpha.co.uk", "[]", "done", "2026-12-28T00:00:00Z"),
                )
                st_a.db.commit()
            finally:
                st_a.close()
                st_b.close()

            rc, out = self._run_cli(["--config", cfg_path, "--poll-queue"])
            self.assertEqual(rc, 0)
            self.assertEqual(out["status"], "queued")
            self.assertEqual(out["queued_jobs"], 1)
            self.assertEqual(out["external_api_calls"], 0)
            self.assertEqual(out["sites_checked"], 2)

            rc_b, out_b = self._run_cli(["--config", cfg_path, "--only-domain", "bravo.co.uk", "--poll-queue"])
            self.assertEqual(rc_b, 0)
            self.assertEqual(out_b["status"], "idle")
            self.assertEqual(out_b["queued_jobs"], 0)

    def test_poll_queue_surfaces_unexpected_db_errors_instead_of_idle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = self._write_config(tmp, [{"domain": "example.com"}])
            with patch.object(Store, "queued_jobs", side_effect=sqlite3.OperationalError("database disk image is malformed")):
                rc, out = self._run_cli(["--config", cfg_path, "--poll-queue"])
            self.assertEqual(rc, 1)
            self.assertEqual(out["status"], "error")
            self.assertEqual(out["external_api_calls"], 0)
            self.assertIn("malformed", out["detail"])
            self.assertEqual(len(out["errors"]), 1)
            self.assertEqual(out["errors"][0]["domain"], "example.com")

    def test_poll_queue_missing_config_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "missing.json")
            rc, out = self._run_cli(["--config", missing, "--poll-queue"])
            self.assertEqual(rc, 2)
            self.assertEqual(out["status"], "error")
            self.assertEqual(out["external_api_calls"], 0)

    def test_schema_postgres_defines_job_runs_table(self) -> None:
        sql = (SEARCH_SILO_ROOT / "docs" / "schema_postgres.sql").read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS job_runs", sql)
        self.assertIn("site_domain TEXT NOT NULL", sql)
        self.assertRegex(sql, r"steps_json\s+(?:TEXT|JSONB)\s+NOT NULL")
        self.assertIn("status TEXT NOT NULL", sql)
        self.assertIn("CREATE INDEX IF NOT EXISTS ix_job_runs_status ON job_runs(status, site_domain)", sql)

    def test_flow_json_structure_description_and_default_model(self) -> None:
        flow_path = SEARCH_SILO_ROOT / "flows" / "search_silo_2027_content_flow.json"
        flow = json.loads(flow_path.read_text(encoding="utf-8"))

        self.assertIn("Search Silo API", flow["description"])
        self.assertIn("ChatInput", flow["description"])
        self.assertNotIn("reads persisted site silo map + 2027 GEO briefs from Search Silo Cloud SQL API", flow["description"])

        data = flow["data"]
        nodes = {n["id"]: n for n in data["nodes"]}
        self.assertEqual(len(nodes), 6)
        self.assertIn("ChatInput-b6UCc", nodes)
        self.assertIn("Prompt-t2oaK", nodes)
        self.assertIn("LanguageModelComponent-FLeYF", nodes)
        self.assertIn("ChatOutput-yK0AU", nodes)
        self.assertEqual(len(data["edges"]), 3)

        lm = nodes["LanguageModelComponent-FLeYF"]["data"]["node"]
        self.assertIn("Carbon", lm["display_name"])
        tpl = lm["template"]
        self.assertEqual(tpl["model"]["value"][0]["name"], "gemini-4-carbon")
        self.assertEqual(tpl["model_name"]["value"], "gemini-4-carbon")
        self.assertIn("'gemini-4-carbon'", tpl["code"]["value"])
        self.assertNotIn("gemini-4-neon", json.dumps(flow))

    def test_deploy_script_hardening_defaults_and_vault_param(self) -> None:
        ps1 = (SEARCH_SILO_ROOT / "deploy-leadenrich.ps1").read_text(encoding="utf-8")
        self.assertIn('$Project -eq $leadenrichProject', ps1)
        self.assertIn('$VertexProject = $Project', ps1)
        self.assertNotIn('legalai-480809', ps1)
        self.assertRegex(ps1, r'\[string\]\$Schedule\s*=\s*"\d+\s+\d+\s+\*\s+\*\s+\*"')
        self.assertNotIn('[string]$Schedule = "*/15 * * * *"', ps1)
        self.assertIn('[string]$QueuePollSchedule = "*/15 * * * *"', ps1)
        self.assertIn('"search-silo-queue-poll"', ps1)
        self.assertIn('"--poll-queue"', ps1)
        self.assertIn('$VaultEncryptionKeySecret', ps1)
        self.assertIn('VAULT_ENCRYPTION_KEY=$vaultRef', ps1)


if __name__ == "__main__":
    unittest.main()

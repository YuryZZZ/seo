"""Regression and accessibility tests for polished Search Silo Studio UI (studio.html)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from search_silo.store import SCHEMA_POSTGRES, _SITE_INDEXES

ROOT = Path(__file__).resolve().parents[1]
STUDIO_HTML_PATH = ROOT / "search_silo" / "web" / "studio.html"
SCHEMA_PG_PATH = ROOT / "docs" / "schema_postgres.sql"


class HydrogenStudioUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        cls.script = re.findall(r"<script>(.*?)</script>", cls.html, flags=re.DOTALL)[0]

    def test_no_stale_popup_label_or_neon_defaults(self) -> None:
        self.assertNotIn("Sign in with Gmail (Popup)", self.html)
        self.assertIn("Sign in with Google (Choose Any Email)", self.html)

        # Default Vertex badge, welcome copy, and JS fallbacks should use gemini-4-carbon
        self.assertIn('id="vertex-badge">Vertex AI: gemini-4-carbon (Keyless)<', self.html)
        self.assertNotIn("Vertex AI: gemini-4-neon (Keyless)", self.html)
        self.assertIn("Keyless Vertex AI (gemini-4-carbon)", self.html)
        self.assertNotIn("Keyless Vertex AI (gemini-4-neon)", self.html)
        self.assertNotIn('|| "gemini-4-neon"', self.script)
        self.assertIn('$("llm-model").value || "gemini-4-carbon"', self.script)

        # gemini-4-neon remains available as a selectable option in #llm-model
        self.assertIn('<option value="gemini-4-neon">', self.html)

    def test_fetch_response_ok_checked_before_json_and_handlers_hardened(self) -> None:
        # readJsonResponse checks !res.ok before res.json()
        fn_match = re.search(
            r"async function readJsonResponse\(res,\s*fallbackMsg\)\s*\{(.*?)\n\}",
            self.script,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(fn_match, "readJsonResponse helper missing")
        assert fn_match is not None
        fn_body = fn_match.group(1)
        self.assertLess(fn_body.index("if (!res.ok)"), fn_body.index("res.json()"))

        # refreshUiConfig also checks !r.ok before r.json()
        cfg_match = re.search(
            r"async function refreshUiConfig\(\)\s*\{(.*?)\n\}",
            self.script,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(cfg_match)
        assert cfg_match is not None
        self.assertLess(cfg_match.group(1).index("if (!r.ok)"), cfg_match.group(1).index("r.json()"))

        # Every interactive fetch caller uses readJsonResponse (never raw res.json() before res.ok)
        for fn_name in (
            "loadSitePack",
            "generatePageForNode",
            "startServicePopup",
            "saveOAuthClient",
            "saveVaultKey",
            "runLiveSelfcheck",
            "updateBudgetCap",
            "sendChat",
            "exportBriefJson",
        ):
            self.assertIn(fn_name, self.script)
        self.assertGreaterEqual(len(re.findall(r"await\s+readJsonResponse\(", self.script)), 10)

        # runLiveSelfcheck has finally block restoring button state
        selfcheck_match = re.search(
            r"window\.runLiveSelfcheck\s*=\s*async function\([^)]*\)\s*\{(.*?)\n\};",
            self.script,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(selfcheck_match)
        assert selfcheck_match is not None
        sc_body = selfcheck_match.group(1)
        self.assertIn("try {", sc_body)
        self.assertIn("catch (e)", sc_body)
        self.assertIn("finally {", sc_body)
        self.assertIn("b.disabled = false", sc_body)

        # Vault, OAuth client, and budget save handlers all have try/catch
        for handler_name in ("saveOAuthClient", "saveVaultKey", "updateBudgetCap"):
            m = re.search(
                rf"window\.{handler_name}\s*=\s*async function\([^)]*\)\s*\{{(.*?)\n\}};",
                self.script,
                flags=re.DOTALL,
            )
            self.assertIsNotNone(m, f"{handler_name} missing")
            assert m is not None
            self.assertIn("try {", m.group(1), f"{handler_name} missing try block")
            self.assertIn("catch (e)", m.group(1), f"{handler_name} missing catch block")

    def test_fallback_reason_surfaced_in_generate_and_chat(self) -> None:
        self.assertIn("page.fallback_reason", self.script)
        self.assertIn("data.fallback_reason", self.script)

    def test_accessibility_landmarks_tabs_aria_live_and_labels(self) -> None:
        self.assertIn('<main class="grid">', self.html)
        self.assertIn("</main>", self.html)
        self.assertIn('id="build-status" role="status" aria-live="polite"', self.html)
        self.assertIn('id="chat-log" role="log" aria-live="polite"', self.html)
        self.assertIn('role="tablist"', self.html)
        self.assertIn('role="tab"', self.html)
        self.assertIn('aria-selected="true"', self.html)
        self.assertIn('id="view-out" role="tabpanel" aria-live="polite"', self.html)

        # Associated labels for static HTML and DOM-built dynamic controls
        for control_id in (
            "token",
            "brand",
            "domain",
            "country",
            "live",
            "services",
            "brief-keyword",
            "llm-model",
            "flow-id",
            "chat-input",
        ):
            self.assertIn(f'for="{control_id}"', self.html, f"Missing <label for='{control_id}'>")
        for control_id in (
            "oauth-cid-google",
            "oauth-csec-google",
            "oauth-cid-bing",
            "oauth-csec-bing",
            "vault-key-name",
            "vault-key-val",
            "budget-prov",
            "budget-cap",
        ):
            has_static_or_dom_label = (
                f'for="{control_id}"' in self.html
                or f'for: "{control_id}"' in self.html
            )
            self.assertTrue(has_static_or_dom_label, f"Missing <label for='{control_id}'>")

    def test_js_syntax_and_security_invariants_preserved(self) -> None:
        self.assertEqual(re.findall(r"\bon[a-z]+\s*=", self.html, flags=re.IGNORECASE), [])
        self.assertNotIn("localStorage.setItem", self.html)
        self.assertNotIn("localStorage.getItem", self.html)

        node_bin = shutil.which("node")
        if node_bin:
            with tempfile.TemporaryDirectory() as tmp:
                js_path = os.path.join(tmp, "studio.js")
                with open(js_path, "w", encoding="utf-8") as fh:
                    fh.write(self.script)
                res = subprocess.run([node_bin, "--check", js_path], capture_output=True, text=True, check=False)
                self.assertEqual(res.returncode, 0, res.stderr)

    def test_schema_postgres_sql_synced_with_store(self) -> None:
        pg_sql = SCHEMA_PG_PATH.read_text(encoding="utf-8")
        tables = re.findall(r"CREATE TABLE IF NOT EXISTS\s+([a-z_]+)\s*\(", SCHEMA_POSTGRES)
        self.assertEqual(len(tables), 17)
        for tbl in tables:
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {tbl}", pg_sql)
        for idx_sql in _SITE_INDEXES:
            idx_name = idx_sql.split()[5]
            self.assertIn(idx_name, pg_sql)
        self.assertIn("ix_job_runs_status", pg_sql)
        self.assertIn("ALTER TABLE owned_metrics ADD COLUMN IF NOT EXISTS site_domain", pg_sql)
        self.assertIn("ALTER TABLE keyword_volumes ADD COLUMN IF NOT EXISTS site_domain", pg_sql)
        self.assertIn("ALTER TABLE keywords ADD COLUMN IF NOT EXISTS site_domain", pg_sql)
        # Integer boolean-flags & text dates match store.py inserts (0/1 and ISO/empty strings)
        self.assertIn("has_author INT", pg_sql)
        self.assertIn("field_data_available INT", pg_sql)
        self.assertIn("ai_overview_present INT", pg_sql)
        self.assertIn("is_own INT", pg_sql)
        self.assertIn("start_date TEXT", pg_sql)

    def test_set_active_tab_updates_aria_selected_and_build_uses_read_json(self) -> None:
        self.assertIn("function setActiveTab(viewName)", self.script)
        self.assertIn('b.setAttribute("aria-selected", isActive ? "true" : "false")', self.script)
        self.assertIn('setActiveTab("pages")', self.script)
        self.assertIn('setActiveTab("tree")', self.script)
        self.assertIn('readJsonResponse(res, "Request failed")', self.script)


if __name__ == "__main__":
    unittest.main()

"""TASK-206 verification tests: Search Silo Studio Waterfall handoff, /brief export, and zero-innerHTML XSS hardening."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from search_silo import api
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store

STUDIO_HTML_PATH = Path(__file__).resolve().parents[1] / "search_silo" / "web" / "studio.html"


class TestStudioWaterfallHandoffAndXss(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", cls.html, flags=re.DOTALL)
        assert len(scripts) == 1, "Expected exactly one inline <script> block in studio.html"
        cls.script = scripts[0]

    def test_zero_innerhtml_and_no_dangerous_dom_sinks(self) -> None:
        # Strictly zero innerHTML, outerHTML, insertAdjacentHTML, document.write, eval, or inline on*= handlers
        self.assertNotIn("innerHTML", self.html)
        self.assertNotIn("outerHTML", self.html)
        self.assertNotIn("insertAdjacentHTML", self.html)
        self.assertNotIn("document.write", self.html)
        self.assertEqual(re.findall(r"\bon[a-z]+\s*=", self.html, flags=re.IGNORECASE), [])
        # Safe DOM APIs are used throughout
        self.assertIn("document.createElement", self.script)
        self.assertIn("document.createTextNode", self.script)
        self.assertIn("replaceChildren", self.script)

    def test_brief_export_and_waterfall_studio_handoff_hooks(self) -> None:
        # Header and sidebar links to Local Waterfall Studio (127.0.0.1:8082/v2/studio)
        self.assertIn('id="waterfall-studio-link"', self.html)
        self.assertIn('id="btn-open-waterfall"', self.html)
        self.assertIn("http://127.0.0.1:8082/v2/studio", self.html)
        self.assertIn('const WATERFALL_STUDIO_URL = "http://127.0.0.1:8082/v2/studio";', self.script)

        # GET /brief export input + button + function + delegated per-brief button
        self.assertIn('id="brief-keyword"', self.html)
        self.assertIn('for="brief-keyword"', self.html)
        self.assertIn('id="btn-export-brief"', self.html)
        self.assertIn("async function exportBriefJson(", self.script)
        self.assertIn("/brief?own_domain=", self.script)
        self.assertIn('action: "export-brief"', self.script)
        self.assertIn('action === "export-brief"', self.script)

    def test_inline_js_passes_node_syntax_check(self) -> None:
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, "Node.js is required to syntax-check studio.html JS")
        with tempfile.TemporaryDirectory() as tmp:
            js_path = os.path.join(tmp, "studio_task206.js")
            with open(js_path, "w", encoding="utf-8") as fh:
                fh.write(self.script)
            chk = subprocess.run([node_bin, "--check", js_path], capture_output=True, text=True, check=False)
            self.assertEqual(chk.returncode, 0, f"Inline JS syntax error:\n{chk.stderr}")

    def test_studio_and_brief_endpoints_serve_cleanly_over_testclient(self) -> None:
        tmp = tempfile.mkdtemp()
        saved_db = os.environ.get("SEARCH_SILO_DB")
        saved_tok = os.environ.get("SEARCH_SILO_API_TOKEN")
        try:
            db_path = os.path.join(tmp, "silo.db")
            os.environ["SEARCH_SILO_DB"] = db_path
            os.environ["SEARCH_SILO_API_TOKEN"] = "task206-token"

            st = Store(db_path, site_domain="acme.example.com")
            try:
                st.save_serp(
                    SerpResponse(
                        "google",
                        "synthetic_demo",
                        "construction adjudication uk",
                        items=[SerpItem(1, "Guide", "https://acme.example.com/guide", "Snippet")],
                    ),
                    "gb",
                    site_domain="acme.example.com",
                )
            finally:
                st.close()

            client = TestClient(api.app)
            r_ui = client.get("/")
            self.assertEqual(r_ui.status_code, 200)
            self.assertNotIn("innerHTML", r_ui.text)
            self.assertIn("http://127.0.0.1:8082/v2/studio", r_ui.text)
            self.assertIn('id="btn-export-brief"', r_ui.text)

            r_brief = client.get(
                "/brief",
                params={"own_domain": "acme.example.com", "keyword": "construction adjudication uk"},
                headers={"X-Silo-Token": "task206-token"},
            )
            self.assertEqual(r_brief.status_code, 200, r_brief.text)
            body = r_brief.json()
            self.assertEqual(body["keyword"], "construction adjudication uk")
            self.assertEqual(body["own_domain"], "acme.example.com")
        finally:
            if saved_db is None:
                os.environ.pop("SEARCH_SILO_DB", None)
            else:
                os.environ["SEARCH_SILO_DB"] = saved_db
            if saved_tok is None:
                os.environ.pop("SEARCH_SILO_API_TOKEN", None)
            else:
                os.environ["SEARCH_SILO_API_TOKEN"] = saved_tok
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

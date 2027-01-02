"""Cycle 2 verification tests: HANDOFF.md export map UI, DB runs audit log UI, XSS hygiene, and API wiring."""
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

STUDIO_HTML_PATH = Path(__file__).resolve().parents[1] / "search_silo" / "web" / "studio.html"


class TestStudioHandoffAndRunsUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", cls.html, flags=re.DOTALL)
        assert len(scripts) == 1, "Expected exactly one inline <script> block in studio.html"
        cls.script = scripts[0]

    def test_get_root_serves_handoff_and_runs_controls_with_no_store(self) -> None:
        client = TestClient(api.app)
        res = client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("cache-control"), "no-store")

        body = res.text
        for token in (
            'data-view="handoff"',
            "load-handoff-map",
            "download-handoff-zip",
            "btn-download-handoff-zip",
            "Download All (ZIP)",
            "download-handoff-page",
            "load-silo-runs",
            "/handoff-map",
            "/handoff-bundle.zip",
            "/handoff-pages/",
            "/silo/runs",
            "X-Handoff-Total-Pages",
            "handoff-priority-filter",
            "handoff-search-input",
            "Total Pages:",
            "Valid Pages:",
            "Handoff Problems:",
            "page-${safeSlug}.json",
            "handoff-${safeDom}.zip",
        ):
            self.assertIn(token, body, f"Missing expected UI hook/endpoint: {token}")

    def test_xss_hygiene_session_storage_and_preserved_defaults(self) -> None:
        # Zero inline on*= handlers, zero dangerous DOM sinks
        self.assertEqual(re.findall(r"\bon[a-z]+\s*=", self.html, flags=re.IGNORECASE), [])
        for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
            self.assertNotIn(forbidden, self.html)

        # sessionStorage-only token auth (never localStorage.getItem/setItem)
        self.assertNotIn("localStorage.getItem", self.html)
        self.assertNotIn("localStorage.setItem", self.html)
        self.assertIn('sessionStorage.getItem("silo_token")', self.html)
        self.assertIn('sessionStorage.setItem("silo_token"', self.html)

        # Accessible landmarks, aria-live, and role=tab / role=tabpanel preserved
        self.assertIn('<main class="grid">', self.html)
        self.assertIn('id="build-status" role="status" aria-live="polite"', self.html)
        self.assertIn('role="tablist"', self.html)
        self.assertIn('id="view-out" role="tabpanel" aria-live="polite"', self.html)
        for view in ("tree", "keywords", "schema", "pages", "briefs", "handoff", "connections", "raw"):
            self.assertIn(f'data-view="{view}"', self.html)

        # gemini-4-carbon remains the default model option
        sel = re.search(r'<select\s+id="llm-model">(.*?)</select>', self.html, flags=re.DOTALL)
        self.assertIsNotNone(sel)
        assert sel is not None
        first_opt = re.search(r'<option\s+value="([^"]+)"', sel.group(1))
        self.assertIsNotNone(first_opt)
        assert first_opt is not None
        self.assertEqual(first_opt.group(1), "gemini-4-carbon")

    def test_async_handlers_use_read_json_response_and_try_catch_finally(self) -> None:
        for fn_name in ("loadHandoffMap", "downloadHandoffPage", "loadSiloRuns"):
            m = re.search(
                rf"async function {fn_name}\([^)]*\)\s*\{{(.*?)\n\}}",
                self.script,
                flags=re.DOTALL,
            )
            self.assertIsNotNone(m, f"Missing async function {fn_name}")
            assert m is not None
            body = m.group(1)
            self.assertIn("await readJsonResponse(", body, f"{fn_name} must check res.ok via readJsonResponse")
            self.assertIn("try {", body, f"{fn_name} missing try block")
            self.assertIn("catch (e)", body, f"{fn_name} missing catch block")
            self.assertIn("finally {", body, f"{fn_name} missing finally block")

        # Delegated handlers wired for new actions, select, and search input
        self.assertIn('action === "load-handoff-map"', self.script)
        self.assertIn('action === "download-handoff-zip"', self.script)
        self.assertIn('action === "download-handoff-page"', self.script)
        self.assertIn('action === "load-silo-runs"', self.script)
        self.assertIn('$("view-out").addEventListener("change"', self.script)
        self.assertIn('$("view-out").addEventListener("input"', self.script)

    def test_download_handoff_zip_handler_and_safety_guards(self) -> None:
        m = re.search(
            r"async function downloadHandoffZip\([^)]*\)\s*\{(.*?)\n\}",
            self.script,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(m, "Missing async function downloadHandoffZip")
        assert m is not None
        body = m.group(1)
        self.assertIn("/handoff-bundle.zip", body)
        self.assertIn("headers: headers()", body)
        self.assertIn("if (!res.ok)", body)
        self.assertIn("await res.blob()", body)
        self.assertLess(body.index("if (!res.ok)"), body.index("await res.blob()"))
        self.assertIn("URL.revokeObjectURL", body)
        self.assertIn("X-Handoff-Total-Pages", body)
        self.assertIn("try {", body)
        self.assertIn("catch (e)", body)
        self.assertIn("finally {", body)
        self.assertIn('"aria-label": "Download all HANDOFF export files as a ZIP archive"', self.script)
        self.assertEqual(re.findall(r"\bon[a-z]+\s*=", self.html, flags=re.IGNORECASE), [])
        self.assertNotIn("innerHTML", self.html)
        self.assertNotIn("localStorage.getItem", self.html)
        self.assertNotIn("localStorage.setItem", self.html)

    def test_inline_js_syntax_and_filter_detail_helpers_via_node(self) -> None:
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, "Node.js is required to syntax-check studio.html JS")
        assert node_bin is not None
        with tempfile.TemporaryDirectory() as tmp:
            js_path = os.path.join(tmp, "studio_handoff_runs.js")
            with open(js_path, "w", encoding="utf-8") as fh:
                fh.write(self.script)
            chk = subprocess.run([node_bin, "--check", js_path], capture_output=True, text=True, check=False)
            self.assertEqual(chk.returncode, 0, f"Inline JS syntax error:\n{chk.stderr}")

            m_filter = re.search(r"function getFilteredHandoffPages\(\)\s*\{.*?\n\}", self.script, flags=re.DOTALL)
            m_fmt = re.search(r"function fmtVal\(v\)\s*\{.*?\n\}", self.script, flags=re.DOTALL)
            m_detail = re.search(r"function formatRunDetail\(detail\)\s*\{.*?\n\}", self.script, flags=re.DOTALL)
            self.assertIsNotNone(m_filter)
            self.assertIsNotNone(m_fmt)
            self.assertIsNotNone(m_detail)
            assert m_filter is not None and m_fmt is not None and m_detail is not None

            probe_js = (
                f"{m_fmt.group(0)}\n"
                f"{m_filter.group(0)}\n"
                f"{m_detail.group(0)}\n"
                "let HANDOFF_MAP = { pages: [\n"
                '  { page_id: "p1", priority: "high", keyword: "adjudication costs", label: "Costs" },\n'
                '  { page_id: "p2", priority: "low", keyword: "jct contract", label: "JCT" }\n'
                "] };\n"
                'let HANDOFF_PRIORITY_FILTER = "high";\n'
                'let HANDOFF_SEARCH_QUERY = "costs";\n'
                "const res1 = getFilteredHandoffPages();\n"
                'if (res1.length !== 1 || res1[0].page_id !== "p1") process.exit(2);\n'
                'HANDOFF_PRIORITY_FILTER = "all";\n'
                'HANDOFF_SEARCH_QUERY = "p2";\n'
                "const res2 = getFilteredHandoffPages();\n"
                'if (res2.length !== 1 || res2[0].page_id !== "p2") process.exit(3);\n'
                'const longDet = formatRunDetail({ msg: "x".repeat(300) });\n'
                'if (longDet.length !== 180 || !longDet.endsWith("...")) process.exit(4);\n'
                'console.log("ok");\n'
            )
            probe = subprocess.run([node_bin, "-e", probe_js], capture_output=True, text=True, check=False)
            self.assertEqual(probe.returncode, 0, probe.stderr or probe.stdout)
            self.assertEqual(probe.stdout.strip(), "ok")

    def test_handoff_map_page_and_runs_endpoints_end_to_end(self) -> None:
        tmp = tempfile.mkdtemp()
        saved_db = os.environ.get("SEARCH_SILO_DB")
        saved_tok = os.environ.get("SEARCH_SILO_API_TOKEN")
        try:
            db_path = os.path.join(tmp, "silo.db")
            os.environ["SEARCH_SILO_DB"] = db_path
            os.environ["SEARCH_SILO_API_TOKEN"] = "cycle2-ui-token"

            st = api.store_for("acme.example.com")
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
                st.save_content_brief(
                    "acme.example.com",
                    "construction adjudication uk",
                    "gb",
                    "/adjudication-uk",
                    {"keyword": "construction adjudication uk", "url_path": "/adjudication-uk"},
                    {},
                )
                st.record_run(
                    "handoff-export",
                    detail={"pages": 1},
                    status="completed",
                    site_domain="acme.example.com",
                )
            finally:
                st.close()

            client = TestClient(api.app)
            hdrs = {"X-Silo-Token": "cycle2-ui-token"}

            r_map = client.get("/silo/site/acme.example.com/handoff-map", headers=hdrs)
            self.assertEqual(r_map.status_code, 200, r_map.text)
            m_body = r_map.json()
            self.assertEqual(m_body["site_domain"], "acme.example.com")
            self.assertEqual(m_body["counts"]["total_pages"], 1)
            page_id = m_body["pages"][0]["page_id"]

            r_page = client.get(f"/silo/site/acme.example.com/handoff-pages/{page_id}", headers=hdrs)
            self.assertEqual(r_page.status_code, 200, r_page.text)
            p_body = r_page.json()
            self.assertIn("_meta", p_body)
            self.assertIn("user_input", p_body)
            self.assertIn("research_brief", p_body)

            r_runs = client.get("/silo/runs", params={"own_domain": "acme.example.com", "limit": 50}, headers=hdrs)
            self.assertEqual(r_runs.status_code, 200, r_runs.text)
            runs_body = r_runs.json()
            self.assertEqual(runs_body["count"], 1)
            self.assertEqual(runs_body["runs"][0]["status"], "completed")
            self.assertEqual(runs_body["runs"][0]["steps"], ["handoff-export"])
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

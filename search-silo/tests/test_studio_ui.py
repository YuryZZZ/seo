"""Security and UI regression tests for Search Silo Studio (studio.html)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from search_silo import api

STUDIO_HTML_PATH = Path(__file__).resolve().parents[1] / "search_silo" / "web" / "studio.html"


class StudioUiSecurityAndControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = STUDIO_HTML_PATH.read_text(encoding="utf-8")

    def test_no_inline_event_handlers_or_json_stringify_xss(self) -> None:
        # S7: No inline HTML event handlers (onclick=..., onchange=..., etc.) anywhere in studio.html.
        inline_handlers = re.findall(r"""\bon[a-z]+\s*=\s*['"]""", self.html, flags=re.IGNORECASE)
        self.assertEqual(inline_handlers, [], f"Found inline event handlers: {inline_handlers}")
        self.assertNotRegex(self.html, re.compile(r"onclick\s*=.*JSON\.stringify", re.IGNORECASE))

        # Tree view generate buttons must use escaped data-* attributes + delegated click handler.
        self.assertIn('data-action="generate-page"', self.html)
        self.assertIn('data-service="${escapeHtml(s.service)}"', self.html)
        self.assertIn('data-title="${escapeHtml(st.title)}"', self.html)
        self.assertIn('data-slug="${escapeHtml(st.slug)}"', self.html)
        self.assertIn('data-keyword="${escapeHtml(st.primary_keyword)}"', self.html)
        self.assertIn('data-title="${escapeHtml(p.title)}"', self.html)
        self.assertIn('$("view-out").addEventListener("click"', self.html)

        # Connections view actions must also use delegated data-action attributes.
        for action in (
            "start-service-popup",
            "save-oauth-client",
            "run-selfcheck",
            "save-vault-key",
            "update-budget-cap",
        ):
            self.assertIn(f'data-action="{action}"', self.html)

    def test_session_storage_used_instead_of_local_storage(self) -> None:
        # S14: Machine token must never be read from or persisted to localStorage.
        self.assertNotIn("localStorage.setItem", self.html)
        self.assertNotIn("localStorage.getItem", self.html)
        self.assertIn('localStorage.removeItem("silo_token")', self.html)
        self.assertIn('sessionStorage.getItem("silo_token")', self.html)
        self.assertIn('sessionStorage.setItem("silo_token"', self.html)
        # Cookie-session authenticated flow hides token box cleanly.
        self.assertIn("if (cfg.authenticated && cfg.user_email)", self.html)
        self.assertIn('$("token-box").style.display = "none"', self.html)

    def test_required_ui_controls_and_model_options_present(self) -> None:
        self.assertRegex(
            self.html,
            re.compile(
                r'<button\s+id="btn-gmail-popup"[^>]*>Sign in with Google \(Choose Any Email\)</button>'
            ),
        )
        self.assertIn("Choose Any Email", self.html)
        self.assertNotIn("Sign in with Gmail (Popup)", self.html)

        select_match = re.search(
            r'<select\s+id="llm-model">(.*?)</select>', self.html, flags=re.DOTALL
        )
        self.assertIsNotNone(select_match, "#llm-model select element missing")
        select_body = select_match.group(1)

        # Default first option is gemini-4-carbon, with both Top-Level and Flash optgroups intact.
        first_option = re.search(r'<option\s+value="([^"]+)"', select_body)
        self.assertIsNotNone(first_option)
        self.assertEqual(first_option.group(1), "gemini-4-carbon")
        self.assertIn("Top-Level Flagship Models", select_body)
        self.assertIn("Fast / Cheaper Flash &amp; Lite Models", select_body)

        for expected_model in (
            "gemini-4-carbon",
            "gemini-4-neon",
            "gemini-4-argon",
            "claude-opus-5-5",
            "deepseek-v4-pro",
            "glm-5.4",
            "kimi-k3.1-pro",
            "gpt-6.2-astra",
            "qwen4-max",
            "gemini-4-hydrogen",
            "deepseek-v4.1-flash",
            "glm-5.3-flash",
            "claude-sonnet-5-5",
            "qwen3.8-flash",
        ):
            self.assertIn(f'<option value="{expected_model}">', select_body)

    def test_studio_endpoint_serves_hardened_html(self) -> None:
        client = TestClient(api.app)
        res = client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn('id="btn-gmail-popup"', res.text)
        self.assertIn("Sign in with Google (Choose Any Email)", res.text)
        self.assertNotIn("localStorage.setItem", res.text)
        self.assertNotIn("onclick=", res.text.lower())

    def test_inline_script_js_syntax_and_escape_html(self) -> None:
        scripts = re.findall(r"<script>(.*?)</script>", self.html, flags=re.DOTALL)
        self.assertEqual(len(scripts), 1, "Expected exactly one inline <script> block")
        script_src = scripts[0]

        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, "Node.js is required to syntax-check studio.html JS")

        with tempfile.TemporaryDirectory() as tmp:
            js_path = os.path.join(tmp, "studio_inline.js")
            with open(js_path, "w", encoding="utf-8") as fh:
                fh.write(script_src)

            chk = subprocess.run(
                [node_bin, "--check", js_path],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(chk.returncode, 0, f"JS syntax error:\n{chk.stderr}")

            # Verify escapeHtml neutralizes single/double quotes and angle brackets against XSS breakout.
            escape_fn_match = re.search(
                r"function escapeHtml\(s\)\s*\{.*?\n\}", script_src, flags=re.DOTALL
            )
            self.assertIsNotNone(escape_fn_match)
            probe_js = (
                escape_fn_match.group(0)
                + '\nconst payload = "Roofing \'\\");alert(1)// \\" <img onerror=alert(2)> &";\n'
                + "const escaped = escapeHtml(payload);\n"
                + "console.log(escaped);\n"
            )
            probe = subprocess.run(
                [node_bin, "-e", probe_js],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(probe.returncode, 0, probe.stderr)
            escaped = probe.stdout.strip()
            self.assertNotIn("'", escaped)
            self.assertNotIn('"', escaped)
            self.assertNotIn("<", escaped)
            self.assertNotIn(">", escaped)
            self.assertIn("&#39;", escaped)
            self.assertIn("&quot;", escaped)
            self.assertIn("&lt;", escaped)
            self.assertIn("&gt;", escaped)
            self.assertIn("&amp;", escaped)


if __name__ == "__main__":
    unittest.main()

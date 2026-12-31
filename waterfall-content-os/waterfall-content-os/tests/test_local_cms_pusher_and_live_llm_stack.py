"""Regression tests for Draft-Only CMS Push Connector & --live-llm local stack flag."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
for p in (SCRIPTS_DIR, REPO_ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import local_cms_pusher as pusher  # noqa: E402
import local_studio_ui as ui_mod  # noqa: E402
import run_local_stack as stack_mod  # noqa: E402
import run_local_waterfall_server as server_runner  # noqa: E402
from local_state_store import LocalStateStore  # noqa: E402


class TestDraftOnlyCMSPusher(unittest.TestCase):
    def test_enforce_draft_only_overrides_live_publish_flags_for_all_targets(self) -> None:
        wp = pusher.enforce_draft_only("wordpress_rest_v2", {"title": "Test", "status": "publish"})
        self.assertEqual(wp["status"], "draft")

        wf = pusher.enforce_draft_only("webflow_cms_v2", {"isDraft": False, "isArchived": True, "fieldData": {"name": "A"}})
        self.assertTrue(wf["isDraft"])
        self.assertFalse(wf["isArchived"])

        sh = pusher.enforce_draft_only("shopify_os2", {"title": "Shop", "published": True, "published_at": "2026-12-31T00:00:00Z"})
        self.assertFalse(sh["published"])
        self.assertNotIn("published_at", sh)

        nj = pusher.enforce_draft_only(
            "nextjs_app_router",
            {"metadata": {"title": "Next", "draft": False}, "mdx_frontmatter": '---\ntitle: "Next"\n---', "html_body": "<p>Hi</p>"},
        )
        self.assertTrue(nj["metadata"]["draft"])
        self.assertIn("draft: true", nj["mdx_frontmatter"])

    def test_ssrf_and_credential_url_validation_fail_closed(self) -> None:
        for bad_url in (
            "http://169.254.169.254/latest/meta-data",
            "https://169.254.169.254/latest",
            "https://10.0.0.5/wp-json/wp/v2/posts",
            "https://192.168.1.10/api",
            "https://user:pass@costsandcontracts.co.uk",
            "http://costsandcontracts.co.uk",
            "file:///etc/passwd",
            "https://service.internal/wp-json",
            "https://[::1/bad",
        ):
            with self.assertRaises(pusher.CMSPushValidationError):
                pusher.validate_cms_endpoint_url(bad_url)

    def test_wordpress_dry_run_and_live_mocked_push_redacts_secrets(self) -> None:
        secret_tok = "wp-app-pass-supersecret-999111"
        preview = pusher.push_cms_draft(
            "wordpress_rest_v2",
            {"title": "UK Payment Notices", "status": "publish", "content": "<p>Body</p>"},
            endpoint_url="https://costsandcontracts.co.uk",
            auth_username="editor",
            auth_token=secret_tok,
            dry_run=True,
        )
        self.assertTrue(preview["draft_locked"])
        self.assertTrue(preview["dry_run"])
        self.assertEqual(preview["target_url"], "https://costsandcontracts.co.uk/wp-json/wp/v2/posts")
        self.assertEqual(preview["payload_preview"]["status"], "draft")
        self.assertEqual(preview["headers"]["Authorization"], "[REDACTED]")
        self.assertNotIn(secret_tok, json.dumps(preview))

        seen: list[tuple[str, dict[str, str], dict[str, Any]]] = []

        def fake_transport(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> tuple[int, dict[str, Any]]:
            seen.append((url, dict(headers), dict(body)))
            return 201, {"id": 42, "status": "draft"}

        live = pusher.push_cms_draft(
            "wordpress_rest_v2",
            {"title": "UK Payment Notices", "status": "publish", "content": "<p>Body</p>"},
            endpoint_url="https://costsandcontracts.co.uk",
            auth_username="editor",
            auth_token=secret_tok,
            dry_run=False,
            transport=fake_transport,
        )
        self.assertEqual(live["mode"], "pushed_draft")
        self.assertEqual(live["http_status"], 201)
        self.assertEqual(seen[0][2]["status"], "draft")
        self.assertNotIn(secret_tok, json.dumps(live))

    def test_nextjs_local_draft_write_and_traversal_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "cms_exports"
            with self.assertRaises(pusher.CMSPushValidationError):
                pusher.push_cms_draft(
                    "nextjs_app_router",
                    {"metadata": {"title": "Bad"}, "html_body": "<p>x</p>"},
                    output_dir="../../escape",
                    dry_run=False,
                    allowed_output_root=root,
                )

            res = pusher.push_cms_draft(
                "nextjs_app_router",
                {
                    "metadata": {"title": "Contract Admin", "alternates": {"canonical": "https://costsandcontracts.co.uk/contract-admin"}},
                    "mdx_frontmatter": '---\ntitle: "Contract Admin"\n---',
                    "json_ld_graph": {"@context": "https://schema.org", "@graph": []},
                    "html_body": "<article><h1>Contract Admin</h1></article>",
                },
                output_dir="costsandcontracts",
                slug="contract-admin",
                dry_run=False,
                allowed_output_root=root,
            )
            self.assertEqual(res["mode"], "written_local_draft")
            out_dir = Path(res["output_dir"])
            self.assertTrue((out_dir / "page.mdx").is_file())
            self.assertTrue((out_dir / "metadata.json").is_file())
            self.assertTrue((out_dir / "json_ld_graph.json").is_file())
            self.assertIn("draft: true", (out_dir / "page.mdx").read_text(encoding="utf-8"))

    def test_dispatch_push_cms_draft_endpoint_and_ui_presence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = LocalStateStore(Path(td) / "state")
            server_mod = server_runner.load_local_server_module(store)

            code_get, _ = server_runner.dispatch_local_request(server_mod, store, "GET", "/v2/push-cms-draft")
            self.assertEqual(code_get, 405)

            code_ok, data_ok = server_runner.dispatch_local_request(
                server_mod,
                store,
                "POST",
                "/v2/push-cms-draft",
                body={
                    "target": "nextjs_app_router",
                    "payload": {"metadata": {"title": "Test"}, "html_body": "<p>ok</p>"},
                    "slug": "test-page",
                    "dry_run": True,
                },
            )
            self.assertEqual(code_ok, 200)
            self.assertTrue(data_ok["draft_locked"])
            self.assertEqual(data_ok["mode"], "dry_run_preview")

            code_bad, _ = server_runner.dispatch_local_request(
                server_mod,
                store,
                "POST",
                "/v2/push-cms-draft",
                body={
                    "target": "wordpress_rest_v2",
                    "payload": {"title": "SSRF"},
                    "endpoint_url": "http://169.254.169.254/latest",
                    "dry_run": True,
                },
            )
            self.assertEqual(code_bad, 400)

        html = ui_mod.render_studio_html()
        self.assertIn('id="cms_push_card"', html)
        self.assertIn('id="btn_push_cms_draft"', html)
        self.assertIn("/v2/push-cms-draft", html)


class TestRunLocalStackLiveLlmFlag(unittest.TestCase):
    def test_live_llm_flag_preserves_llm_keys_only_for_waterfall_while_default_strips(self) -> None:
        base_env = {
            "OPENAI_API_KEY": "sk-proj-test-key-123456",
            "DEEPSEEK_API_KEY": "sk-deepseek-test-123456",
            "GCP_PROJECT": "should-always-strip",
        }
        with tempfile.TemporaryDirectory() as td:
            rt = Path(td)
            default_wf = stack_mod.build_local_env("waterfall_v2_runner", runtime_dir=rt, base_env=base_env)
            self.assertNotIn("OPENAI_API_KEY", default_wf)
            self.assertEqual(default_wf["WATERFALL_OFFLINE_LOCAL"], "1")

            live_wf = stack_mod.build_local_env(
                "waterfall_v2_runner",
                runtime_dir=rt,
                base_env=base_env,
                live_llm=True,
                llm_proxy_url="https://stateless-llm-proxy-lbrrkcqwvq-uc.a.run.app/v1",
            )
            self.assertEqual(live_wf["OPENAI_API_KEY"], "sk-proj-test-key-123456")
            self.assertEqual(live_wf["STATELESS_LLM_PROXY_URL"], "https://stateless-llm-proxy-lbrrkcqwvq-uc.a.run.app/v1")
            self.assertNotIn("WATERFALL_OFFLINE_LOCAL", live_wf)
            self.assertNotIn("GCP_PROJECT", live_wf)

            live_root = stack_mod.build_local_env("root_seo_api", runtime_dir=rt, base_env=base_env, live_llm=True)
            self.assertNotIn("OPENAI_API_KEY", live_root)


if __name__ == "__main__":
    unittest.main()

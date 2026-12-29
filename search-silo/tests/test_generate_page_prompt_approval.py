"""Offline FastAPI tests for /silo/generate-page prompt-approval gating (review gap W14)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

try:
    from fastapi.testclient import TestClient
    from search_silo import api as api_module
except ImportError as exc:  # pragma: no cover
    raise unittest.SkipTest(f"fastapi not installed: {exc}")

from search_silo import (
    cloud_vault,
    fastapi_llm,
    http,
    page_audit,
)

TOKEN = "prompt-approval-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}

ENV_KEYS = [
    "SEARCH_SILO_DB",
    "SEARCH_SILO_API_TOKEN",
    "SEARCH_SILO_BRIEFS_DIR",
    "SEARCH_SILO_ENV",
    "SESSION_SECRET_KEY",
    "OAUTH_STATE_SIGNING_KEY",
    "VAULT_ENCRYPTION_KEY",
    "VAULT_ENCRYPTION_KEY_PREV",
    "VAULT_PREVIOUS_ENCRYPTION_KEY",
    "SEARCH_SILO_ALLOW_INSECURE_DEV_KEY",
    "ALLOWED_GOOGLE_EMAILS",
    "PUBLIC_BASE_URL",
    "TRUST_PROXY_HEADERS",
    "ALLOWED_PUBLIC_HOSTS",
    "K_SERVICE",
    "CLOUD_RUN_JOB",
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "VERTEX_PROJECT",
    "VERTEX_LOCATION",
    "GEMINI_SEARCH_MODEL",
    "GEMINI_API_KEY",
    "STATELESS_LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_API_KEY",
    "LANGFLOW_URL",
    "LANGFLOW_API_KEY",
    "DEFAULT_LANGFLOW_FLOW_ID",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "SEO_LANGFUSE_PUBLIC_KEY",
    "SEO_LANGFUSE_SECRET_KEY",
    "SEO_LANGFUSE_HOST",
    "SEO_LANGFUSE_BASE_URL",
    "PROMPT_APPROVAL_STRICT",
    "PROMPT_APPROVAL_MANIFEST",
    "WATERFALL_PROMPT_APPROVAL_MANIFEST",
    "PROMPT_APPROVAL_TIMEOUT",
]

PAYLOAD = {
    "own_domain": "acme.example",
    "keyword": "roofing cost",
    "slug": "/services/roofing-cost/",
    "title": "Roofing Cost Guide",
    "service": "Roofing",
    "country": "gb",
}


class GeneratePagePromptApprovalTests(unittest.TestCase):
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(api_module.app)

    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        self.hooks = (
            http.TRANSPORT,
            http.SLEEP,
            page_audit.FETCH,
            page_audit.RESOLVE,
            page_audit.allowed_by_robots,
            page_audit._default_fetch,
        )
        http.SLEEP = lambda s: None
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        self.client.cookies.clear()
        self._live_patcher = patch("search_silo.http.no_redirect_urlopen")
        self.mock_live_open = self._live_patcher.start()

        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmp, "silo.db")
        os.environ["SEARCH_SILO_API_TOKEN"] = TOKEN
        os.environ["SESSION_SECRET_KEY"] = "prompt-approval-session-secret"
        os.environ["VAULT_ENCRYPTION_KEY"] = "prompt-approval-vault-secret"
        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "flow-123"

    def tearDown(self) -> None:
        self._live_patcher.stop()
        (
            http.TRANSPORT,
            http.SLEEP,
            page_audit.FETCH,
            page_audit.RESOLVE,
            page_audit.allowed_by_robots,
            page_audit._default_fetch,
        ) = self.hooks
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        self.client.cookies.clear()
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_advisory_default_allows_generation_and_reports_manifest_status(self):
        fake_lf = {"outputs": [{"outputs": [{"results": {"message": {"text": "# Roofing Cost\\n\\nDirect BLUF."}}}]}]}
        with patch("search_silo.silo_mapper.trigger_langflow", return_value=fake_lf) as mock_lf:
            r = self.client.post("/silo/generate-page", headers=AUTH, json=PAYLOAD)
        self.assertEqual(r.status_code, 200, r.text)
        mock_lf.assert_called_once()
        body = r.json()
        self.assertEqual(body["backend"], "langflow")
        approval = body["prompt_approval"]
        self.assertEqual(approval["mode"], "advisory")
        self.assertFalse(approval["approved"])
        self.assertFalse(approval["blocked"])
        self.assertEqual(approval["status"], "unapproved")
        self.assertEqual(approval["source"], "manifest")
        self.assertEqual(self.mock_live_open.call_count, 0)

    def test_strict_mode_blocks_generation_with_409_and_skips_langflow(self):
        os.environ["PROMPT_APPROVAL_STRICT"] = "1"
        with patch("search_silo.silo_mapper.trigger_langflow", return_value={}) as mock_lf:
            r = self.client.post("/silo/generate-page", headers=AUTH, json=PAYLOAD)
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("Prompt approval required", r.json()["detail"])
        mock_lf.assert_not_called()

    def test_invalid_domain_still_returns_422_in_strict_mode(self):
        os.environ["PROMPT_APPROVAL_STRICT"] = "1"
        with patch("search_silo.silo_mapper.trigger_langflow", return_value={}) as mock_lf:
            r = self.client.post(
                "/silo/generate-page",
                headers=AUTH,
                json={**PAYLOAD, "own_domain": "../evil"},
            )
        self.assertEqual(r.status_code, 422, r.text)
        mock_lf.assert_not_called()

    def test_auth_required_before_approval_check(self):
        os.environ["PROMPT_APPROVAL_STRICT"] = "1"
        r = self.client.post("/silo/generate-page", json=PAYLOAD)
        self.assertEqual(r.status_code, 401, r.text)


if __name__ == "__main__":
    unittest.main()

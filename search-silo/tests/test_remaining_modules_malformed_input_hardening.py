"""Offline malformed-input hardening tests for page_audit.py, trends.py, langfuse_tracer.py, and fastapi_llm.py (TASK-186)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import os
import shutil
import tempfile
import unittest

from search_silo import fastapi_llm, langfuse_tracer, page_audit, trends
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store


class TestPageAuditMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.orig_resolve = page_audit.RESOLVE
        self.orig_robots = dict(page_audit._robots)

    def tearDown(self) -> None:
        page_audit.RESOLVE = self.orig_resolve
        page_audit._robots.clear()
        page_audit._robots.update(self.orig_robots)

    def test_validate_public_url_rejects_malformed_ipv6_bad_port_and_non_string_as_unsafe_url(self) -> None:
        for bad in ("http://[::1", "https://example.com:99999/page", None, 123, ""):
            with self.assertRaises(page_audit.UnsafeUrl, msg=repr(bad)):
                page_audit.validate_public_url(bad)  # type: ignore[arg-type]

        page_audit.RESOLVE = lambda host, port: ["not-a-valid-ip"]
        with self.assertRaises(page_audit.UnsafeUrl):
            page_audit.validate_public_url("https://example.com/")

    def test_domain_of_handles_malformed_ipv6_and_non_strings(self) -> None:
        for bad in ("http://[::1", "https://[bad::host]/x", "", "   ", None, 42):
            self.assertEqual(page_audit.domain_of(bad), "")  # type: ignore[arg-type]
        self.assertEqual(page_audit.domain_of("https://www.Example.COM/page"), "example.com")

    def test_allowed_by_robots_raises_unsafe_url_on_malformed_ipv6_and_non_string(self) -> None:
        for bad in ("http://[::1/page", "ftp://example.com/a", None, 123):
            with self.assertRaises(page_audit.UnsafeUrl, msg=repr(bad)):
                page_audit.allowed_by_robots(bad)  # type: ignore[arg-type]


class TestTrendsMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"), site_domain="example.com")

    def tearDown(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_trends_functions_handle_malformed_ipv6_own_domain_and_bad_top_n(self) -> None:
        self.store.save_serp(
            SerpResponse("google", "serper", "seo audit", items=[SerpItem(1, "T", "https://example.com/p")]),
            "gb",
        )
        self.store.save_ai_answer(
            "seo audit", "perplexity", "perplexity", "ok", "ans",
            ["https://example.com/p"], "example.com",
        )
        # Inject a malformed domain string directly into ai_citations to verify resilience
        self.store._exec("UPDATE ai_citations SET domain = 'http://[::1'")
        self.store.db.commit()

        rc = trends.rank_changes(self.store, "http://[::1", top_n=True)  # type: ignore[arg-type]
        self.assertEqual(rc["own_domain"], "")
        self.assertEqual(rc["top_n"], 10)

        cm = trends.competitor_movement(self.store, "http://[::1", top_n="bad")  # type: ignore[arg-type]
        self.assertEqual(cm["own_domain"], "")
        self.assertEqual(cm["top_n"], 10)

        ai = trends.ai_citation_trend(self.store, "http://[::1")
        self.assertEqual(ai["own_domain"], "")

        full = trends.full_trends(self.store, "example.com", top_n=float("nan"))  # type: ignore[arg-type]
        self.assertEqual(full["own_domain"], "example.com")
        self.assertEqual(full["top_n"], 10)


class TestLangfuseTracerMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.env_keys = (
            "ALLOWED_EGRESS_HOSTS",
            "TRUSTED_LANGFUSE_HOSTS",
            "LANGFUSE_HOST",
            "LANGFUSE_PUBLIC_KEY",
            "LANGFUSE_SECRET_KEY",
        )
        self.saved = {k: os.environ.pop(k, None) for k in self.env_keys}

    def tearDown(self) -> None:
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_is_trusted_host_returns_false_without_crashing_on_malformed_ipv6(self) -> None:
        os.environ["TRUSTED_LANGFUSE_HOSTS"] = "https://[::1, cloud.langfuse.com"
        for bad in ("https://[::1", "http://[bad::host]/x", None, 123, ""):
            self.assertFalse(langfuse_tracer._is_trusted_host(bad))  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                langfuse_tracer.validate_langfuse_url(bad)  # type: ignore[arg-type]

        # Valid host still works despite malformed entry in allowlist env var
        self.assertTrue(langfuse_tracer._is_trusted_host("https://cloud.langfuse.com"))


class TestFastApiLlmMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.env_keys = (
            "ALLOWED_EGRESS_HOSTS",
            "TRUSTED_PROXY_HOSTS",
            "STATELESS_LLM_PROXY_URL",
            "STATELESS_LLM_PROXY_API_KEY",
        )
        self.saved = {k: os.environ.pop(k, None) for k in self.env_keys}

    def tearDown(self) -> None:
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_proxy_allowlist_and_validate_handle_malformed_ipv6_and_non_strings(self) -> None:
        os.environ["TRUSTED_PROXY_HOSTS"] = "https://[::1, proxy.example.run.app"
        hosts, _suffixes = fastapi_llm._trusted_proxy_allowlist()
        self.assertIn("proxy.example.run.app", hosts)

        for bad in ("https://[::1", "http://[bad::host]/v1", None, 42, ""):
            with self.assertRaises(ValueError):
                fastapi_llm.validate_proxy_url(bad)  # type: ignore[arg-type]

        os.environ["STATELESS_LLM_PROXY_URL"] = "https://[::1"
        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "test-key"
        self.assertFalse(fastapi_llm.is_configured())

    def test_extract_proxy_text_handles_malformed_shapes(self) -> None:
        for payload in (
            None,
            [],
            {"choices": "not-a-list"},
            {"choices": [None]},
            {"choices": ["not-a-dict"]},
            {"choices": [{"message": "not-a-dict"}]},
            {"choices": [{"message": {"content": ["bad", {"type": "text", "text": 123}]}}]},
            {"content": ["bad", {"type": "text", "text": None}]},
        ):
            self.assertEqual(fastapi_llm._extract_proxy_text(payload), "")  # type: ignore[arg-type]

        ok = {"choices": [{"message": {"content": [{"type": "text", "text": "hello "}, {"type": "text", "text": "world"}]}}]}
        self.assertEqual(fastapi_llm._extract_proxy_text(ok), "hello world")


if __name__ == "__main__":
    unittest.main()

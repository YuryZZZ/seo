#!/usr/bin/env python3
"""Tests for `.env.local.example` template safety and `docs/LOCAL_PC_QUICKSTART.md` accuracy."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_env_loader  # noqa: E402

ENV_EXAMPLE_PATH = REPO_ROOT / ".env.local.example"
QUICKSTART_PATH = REPO_ROOT / "docs" / "LOCAL_PC_QUICKSTART.md"

REQUIRED_ENV_KEYS = (
    "STATELESS_LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_API_KEY",
    "QWEN_TOKEN_PLAN_API_KEY",
    "DEEPSEEK_API_KEY",
    "SEARCH_SILO_URL",
    "SEARCH_SILO_API_TOKEN",
    "WATERFALL_LOCAL_STATE_DIR",
    "WP_SITE_URL",
    "WP_USER",
    "WP_APP_PASSWORD",
    "WEBFLOW_API_TOKEN",
    "WEBFLOW_COLLECTION_ID",
    "SHOPIFY_STORE_DOMAIN",
    "SHOPIFY_ADMIN_TOKEN",
    "SHOPIFY_BLOG_ID",
)

SECRET_KEY_PLACEHOLDERS = (
    "STATELESS_LLM_PROXY_API_KEY",
    "QWEN_TOKEN_PLAN_API_KEY",
    "QWEN_API_KEY",
    "DEEPSEEK_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "ZAI_API_KEY",
    "SEARCH_SILO_API_TOKEN",
    "WP_APP_PASSWORD",
    "WEBFLOW_API_TOKEN",
    "SHOPIFY_ADMIN_TOKEN",
)

FORBIDDEN_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{10,}"),
    re.compile(r"pk-lf-[A-Za-z0-9_-]{6,}"),
    re.compile(r"sk-lf-[A-Za-z0-9_-]{6,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{10,}"),
    re.compile(r"ghp_[A-Za-z0-9]{10,}"),
    re.compile(r"shpat_[A-Za-z0-9]{10,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
)


class TestLocalEnvTemplateAndDocs(unittest.TestCase):
    def test_env_local_example_has_all_required_keys_and_no_secrets(self) -> None:
        self.assertTrue(ENV_EXAMPLE_PATH.is_file(), f"Missing {ENV_EXAMPLE_PATH}")
        raw_text = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")
        parsed = local_env_loader.parse_env_text(raw_text)

        for key in REQUIRED_ENV_KEYS:
            self.assertIn(key, parsed, f".env.local.example missing key: {key}")

        for sec_key in SECRET_KEY_PLACEHOLDERS:
            if sec_key in parsed:
                self.assertEqual(
                    parsed[sec_key],
                    "",
                    f"Secret key {sec_key} in .env.local.example must be blank, not populated.",
                )

        for pat in FORBIDDEN_SECRET_PATTERNS:
            self.assertIsNone(
                pat.search(raw_text),
                f".env.local.example matched forbidden secret pattern {pat.pattern}",
            )

    def test_quickstart_has_no_secrets_and_documents_live_stack(self) -> None:
        self.assertTrue(QUICKSTART_PATH.is_file(), f"Missing {QUICKSTART_PATH}")
        doc_text = QUICKSTART_PATH.read_text(encoding="utf-8")

        for pat in FORBIDDEN_SECRET_PATTERNS:
            self.assertIsNone(
                pat.search(doc_text),
                f"LOCAL_PC_QUICKSTART.md matched forbidden secret pattern {pat.pattern}",
            )

        required_references = (
            "Start-FullSeoLocalStack.ps1",
            "-OpenBrowser",
            "-Status",
            "-Stop",
            "-Restart",
            "-SiloPort",
            "-StudioPort",
            "Start-WaterfallLocalStudio.ps1",
            ".env.local.example",
            "stateless-llm-proxy",
            "QWEN_TOKEN_PLAN_API_KEY",
            "/v2/local-config",
            "/v2/local-providers",
            "/v2/local-models",
            "/v2/silo/status",
            "/v2/silo/brief",
            "/v2/silo/serp",
            "/v2/silo/site-audit",
            "/v2/silo/geo2027",
            "/v2/silo/content-pack",
            "v2.5.0",
            "/v2/studio",
            "#silo_header_badge",
            "#panel_silo",
            "local_cms_pusher.py",
            "/v2/push-cms-draft",
            "local_generate_article.py",
            "local_cms_exporter.py",
            "local_quality_benchmark.py",
            "run_local_langflow_article_graph.py",
            "run_local_council_graph.py",
            "run_local_all_graphs_smoke.py",
        )
        for ref in required_references:
            self.assertIn(ref, doc_text, f"LOCAL_PC_QUICKSTART.md missing reference: {ref}")

    def test_quickstart_referenced_python_scripts_exist_on_disk(self) -> None:
        doc_text = QUICKSTART_PATH.read_text(encoding="utf-8")
        referenced_scripts = sorted(set(re.findall(r"scripts/[a-zA-Z0-9_]+\.py", doc_text)))
        self.assertGreaterEqual(len(referenced_scripts), 8)
        for rel_path in referenced_scripts:
            self.assertTrue(
                (REPO_ROOT / rel_path).is_file() or (REPO_ROOT.parent.parent / rel_path).is_file(),
                f"LOCAL_PC_QUICKSTART.md references missing script: {rel_path}",
            )


if __name__ == "__main__":
    unittest.main()

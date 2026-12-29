"""Tests for deploy-leadenrich.ps1 (S6, S8, S11) and flows/search_silo_2027_content_flow.json (S12)."""
from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY_SCRIPT = ROOT / "deploy-leadenrich.ps1"
FLOW_JSON = ROOT / "flows" / "search_silo_2027_content_flow.json"

_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"\bsk-[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bghp_[0-9A-Za-z]{20,}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b"),
]


class DeployLeadenrichConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ps_text = DEPLOY_SCRIPT.read_text(encoding="utf-8")

    def test_schedule_defaults_and_queue_poll_separation(self) -> None:
        self.assertRegex(self.ps_text, r'\[string\]\$Schedule\s*=\s*"0 6 \* \* \*"')
        self.assertRegex(self.ps_text, r'\[string\]\$QueuePollSchedule\s*=\s*"\*/15 \* \* \* \*"')
        # Ensure full sweep schedule is not reverted to */15
        self.assertNotRegex(self.ps_text, r'\[string\]\$Schedule\s*=\s*"\*/15 \* \* \* \*"')
        # Header documents daily full sweep and lightweight queue poll
        self.assertIn('default: "0 6 * * *"', self.ps_text)
        self.assertIn("--poll-queue", self.ps_text)
        # Separate scheduler jobs for full sweep and lightweight queue poll
        self.assertIn("search-silo-schedule", self.ps_text)
        self.assertIn("search-silo-queue-poll", self.ps_text)
        self.assertIn('Sync-SchedulerHttpJob -JobName "search-silo-schedule" -CronSchedule $Schedule', self.ps_text)
        self.assertIn('Sync-SchedulerHttpJob -JobName "search-silo-queue-poll" -CronSchedule $QueuePollSchedule -MessageBody $pollBody', self.ps_text)

    def test_vault_encryption_key_and_session_secret_distinct_from_api_token(self) -> None:
        self.assertIn("seo-silo-vault-key", self.ps_text)
        self.assertIn("seo-silo-session-secret", self.ps_text)
        self.assertIn('"VAULT_ENCRYPTION_KEY=', self.ps_text)
        self.assertIn('"VAULT_ENCRYPTION_KEY must use a dedicated secret, never \'seo-silo-api-token\'."', self.ps_text)

        # Ensure VAULT_ENCRYPTION_KEY fallback list does not reference seo-silo-api-token
        vault_match = re.search(r'foreach\s*\(\$secName\s+in\s+@\(([^)]+)\)\)\s*\{[^}]*VAULT_ENCRYPTION_KEY', self.ps_text, flags=re.DOTALL)
        self.assertIsNotNone(vault_match, "VAULT_ENCRYPTION_KEY secret binding loop not found")
        assert vault_match is not None
        self.assertIn("seo-silo-vault-key", vault_match.group(1))
        self.assertNotIn("seo-silo-api-token", vault_match.group(1))

        # Ensure SESSION_SECRET_KEY candidate list does not fall back to seo-silo-api-token
        sess_match = re.search(r'"SESSION_SECRET_KEY"\s*=\s*@\(([^)]+)\)', self.ps_text)
        self.assertIsNotNone(sess_match, "SESSION_SECRET_KEY candidate list not found")
        assert sess_match is not None
        self.assertNotIn("seo-silo-api-token", sess_match.group(1))

    def test_vault_encryption_key_fail_closed_and_legacy_keys_support(self) -> None:
        # Must fail closed instead of warning & skipping VAULT_ENCRYPTION_KEY in production
        self.assertNotIn("skipping VAULT_ENCRYPTION_KEY binding", self.ps_text)
        self.assertIn("Failed to create required VAULT_ENCRYPTION_KEY secret", self.ps_text)
        self.assertIn("Failed to add initial version to required VAULT_ENCRYPTION_KEY secret", self.ps_text)
        self.assertIn("has no ENABLED version", self.ps_text)
        self.assertIn("Fail-closed guard: VAULT_ENCRYPTION_KEY binding is missing", self.ps_text)

        # Optional VaultLegacyKeysSecret / VAULT_LEGACY_KEYS support without using seo-silo-api-token
        self.assertIn("$VaultLegacyKeysSecret", self.ps_text)
        self.assertIn("VAULT_LEGACY_KEYS_SECRET", self.ps_text)
        self.assertIn('"VAULT_LEGACY_KEYS=', self.ps_text)
        self.assertIn("VAULT_LEGACY_KEYS must not use 'seo-silo-api-token'", self.ps_text)

    def test_deploy_script_contains_no_hardcoded_secrets(self) -> None:
        for pat in _SECRET_PATTERNS:
            self.assertIsNone(pat.search(self.ps_text), f"Secret-like pattern matched: {pat.pattern}")

    def test_leadenrich_urls_not_unconditionally_defaulted_in_param_block(self) -> None:
        param_match = re.search(r"param\s*\((.*?)\n\)", self.ps_text, flags=re.DOTALL)
        self.assertIsNotNone(param_match)
        assert param_match is not None
        param_block = param_match.group(1)
        for leadenrich_literal in (
            "langflow-v2-30591337479.us-central1.run.app",
            "stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app",
            "search-silo-api-lbrrkcqwvq-nw.a.run.app",
            "project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app",
            "e79c95f7-5dba-4b08-b9c6-514447949982",
            "legalai-480809-eb863",
        ):
            self.assertNotIn(
                leadenrich_literal,
                param_block,
                f"Hardcoded leadenrich value {leadenrich_literal!r} must not appear in param() defaults",
            )

    def test_vertex_project_guard_and_cross_project_guard_present(self) -> None:
        # VERTEX_PROJECT=legalai-480809-eb863 is scoped strictly to leadenrich-a2b9d
        branch_match = re.search(
            r'if\s*\(\$Project\s*-eq\s*\$leadenrichProject\)\s*\{(.*?)\}\s*else\s*\{(.*?)\n\}',
            self.ps_text,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(branch_match, "Expected leadenrich vs non-leadenrich branch in deploy script")
        assert branch_match is not None
        leadenrich_branch, other_branch = branch_match.group(1), branch_match.group(2)

        self.assertIn("$VertexProject = $Project", leadenrich_branch)
        self.assertNotIn("legalai-", leadenrich_branch)
        self.assertNotIn("legalai-", other_branch)
        self.assertIn("$VertexProject = $Project", other_branch)

        # Non-leadenrich branch rejects leadenrich URLs/flow ID and fails fast on missing URLs
        for marker in (
            "langflow-v2-30591337479.us-central1.run.app",
            "stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app",
            "search-silo-api-lbrrkcqwvq-nw.a.run.app",
            "Cross-project guard:",
            "-LangflowUrl",
            "-FastapiLlmUrl",
            "-PublicBaseUrl",
            "-DefaultLangflowFlowId",
        ):
            self.assertIn(marker, other_branch)

    def test_oauth_broker_base_url_scoped_to_leadenrich_and_wired_to_env(self) -> None:
        self.assertRegex(
            self.ps_text,
            r'\[string\]\$OAuthBrokerBaseUrl\s*=\s*\$\(if\s*\(\$env:OAUTH_BROKER_BASE_URL\)\s*\{\s*\$env:OAUTH_BROKER_BASE_URL\s*\}\s*else\s*\{\s*""\s*\}\)',
        )
        branch_match = re.search(
            r'if\s*\(\$Project\s*-eq\s*\$leadenrichProject\)\s*\{(.*?)\}\s*else\s*\{(.*?)\n\}',
            self.ps_text,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(branch_match)
        assert branch_match is not None
        leadenrich_branch, other_branch = branch_match.group(1), branch_match.group(2)
        self.assertIn(
            '$OAuthBrokerBaseUrl = "https://project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app"',
            leadenrich_branch,
        )
        self.assertIn("project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app", other_branch)
        self.assertIn("OAUTH_BROKER_BASE_URL=$OAuthBrokerBaseUrl", self.ps_text)

    def test_vault_encryption_key_fail_closed_and_legacy_keys_wired(self) -> None:
        self.assertNotIn("skipping VAULT_ENCRYPTION_KEY", self.ps_text)
        self.assertNotIn("Optional secret '$vaultKeySecret' not created", self.ps_text)
        self.assertIn("Failed to list Secret Manager secrets", self.ps_text)
        self.assertIn("Failed to create required VAULT_ENCRYPTION_KEY secret", self.ps_text)
        self.assertIn("Failed to add initial version to required VAULT_ENCRYPTION_KEY secret", self.ps_text)
        self.assertIn("Failed to provision required VAULT_ENCRYPTION_KEY secret", self.ps_text)
        self.assertIn('--filter="state=ENABLED"', self.ps_text)
        self.assertIn("has no ENABLED version.", self.ps_text)
        self.assertIn("Fail-closed guard: VAULT_ENCRYPTION_KEY binding is missing", self.ps_text)
        self.assertIn("VAULT_LEGACY_KEYS=$vaultLegacyRef", self.ps_text)
        self.assertIn("VAULT_LEGACY_KEYS=${legacySecName}:latest", self.ps_text)
        self.assertIn("VAULT_LEGACY_KEYS must not use 'seo-silo-api-token'.", self.ps_text)

    def test_gemini_carbon_default_and_job_env_parity(self) -> None:
        self.assertRegex(self.ps_text, r'\[string\]\$GeminiSearchModel\s*=\s*"gemini-4-carbon"')
        self.assertNotIn('"gemini-4-neon"', self.ps_text)
        job_block = re.search(r"# 6\. Create or update Cloud Run Job(.*?)# 7\.", self.ps_text, flags=re.DOTALL)
        self.assertIsNotNone(job_block, "Expected Cloud Run Job block (# 6) in deploy script")
        assert job_block is not None
        self.assertIn("DEFAULT_LANGFLOW_FLOW_ID=$DefaultLangflowFlowId", job_block.group(1))
        self.assertIn("OAUTH_BROKER_BASE_URL=$OAuthBrokerBaseUrl", job_block.group(1))


class FlowJsonConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.raw_text = FLOW_JSON.read_text(encoding="utf-8")
        self.flow = json.loads(self.raw_text)

    def test_valid_json_and_node_edge_structure(self) -> None:
        self.assertIsInstance(self.flow, dict)
        self.assertEqual(self.flow.get("endpoint_name"), "search-silo-2027-content")
        data = self.flow.get("data")
        self.assertIsInstance(data, dict)

        nodes = data["nodes"]
        edges = data["edges"]
        self.assertEqual(len(nodes), 6)
        self.assertEqual(len(edges), 3)
        note_nodes = [n for n in nodes if n.get("type") == "noteNode"]
        self.assertEqual(len(note_nodes), 2)

        node_map = {n["id"]: n for n in nodes}
        self.assertIn("ChatInput-b6UCc", node_map)
        self.assertIn("Prompt-t2oaK", node_map)
        self.assertIn("LanguageModelComponent-FLeYF", node_map)
        self.assertIn("ChatOutput-yK0AU", node_map)

        edge_pairs = {(e["source"], e["target"]) for e in edges}
        self.assertIn(("ChatInput-b6UCc", "LanguageModelComponent-FLeYF"), edge_pairs)
        self.assertIn(("Prompt-t2oaK", "LanguageModelComponent-FLeYF"), edge_pairs)
        self.assertIn(("LanguageModelComponent-FLeYF", "ChatOutput-yK0AU"), edge_pairs)
        for edge in edges:
            self.assertIn(edge["source"], node_map)
            self.assertIn(edge["target"], node_map)

    def test_description_matches_actual_langflow_pipeline(self) -> None:
        desc = self.flow.get("description", "")
        self.assertIn("1.14.1", desc)
        self.assertIn("6-node", desc)
        self.assertIn("ChatInput", desc)
        self.assertIn("LanguageModelComponent", desc)
        self.assertIn("ChatOutput", desc)
        self.assertIn("model_name", desc)
        self.assertIn("gemini-4-carbon", desc)
        # Must not falsely claim the flow itself queries Cloud SQL or traces directly via Langfuse
        self.assertNotIn("reads persisted site silo map", desc.lower())
        self.assertNotIn("traces via langfuse", desc.lower())

    def test_language_model_provider_and_model_name_defaults_aligned(self) -> None:
        nodes = {n["id"]: n for n in self.flow["data"]["nodes"]}
        lm_node = nodes["LanguageModelComponent-FLeYF"]
        self.assertIn("Gemini 4 Carbon", lm_node["data"]["node"]["display_name"])
        template = lm_node["data"]["node"]["template"]

        selected = template["model"]["value"][0]
        self.assertEqual(selected["name"], "gemini-4-carbon")
        self.assertEqual(selected["provider"], "Google Generative AI")

        self.assertEqual(template["model_name"]["value"], "gemini-4-carbon")
        self.assertEqual(template["provider"]["value"], "Google Generative AI")
        self.assertEqual(template["api_key"]["value"], "")

        code_val = template["code"]["value"]
        ast.parse(code_val)
        self.assertIn("'gemini-4-carbon'", code_val)
        self.assertNotIn("'gemini-4-neon'", code_val)

    def test_flow_json_contains_no_secrets(self) -> None:
        for pat in _SECRET_PATTERNS:
            self.assertIsNone(pat.search(self.raw_text), f"Secret-like pattern matched: {pat.pattern}")


if __name__ == "__main__":
    unittest.main()

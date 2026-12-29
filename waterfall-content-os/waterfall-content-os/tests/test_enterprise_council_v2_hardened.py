"""Enterprise Hardened Verification Suite for Waterfall v2 5-Model Council.

Adversarial QA & contract-enforcement tests covering all 8 enterprise failure modes
audited in `export_langflow_v2_5model_council_flow.py` and
`langflow_v2_5model_council_flow.json`:

  1. Authoritative Embedded 60-Field Catalog Without `FIELD_LIBRARY_PATH` (C0)
     + runtime `input_value` override (plain field ID and JSON payload).
  2. Proxy `/v1` URL Normalization, Multi-Env Fallback (`STATELESS_LLM_PROXY_*`),
     Dynamic `/models` Vendor Discovery & Markdown-Fenced JSON Parsing (C1..C5).
  3. Stage S2 Cross-Critique & Anti-Last-Write-Wins Consensus + True Divergence
     Scoring (C6).
  4. Real Draft 2020-12 Schema, Boolean-vs-Integer Instance Validation, Invalid
     Regex Pattern Detection & Multi-Level Forward / Same-Level Cycle DAG Audit (C7).
  5. Authoritative & Semantic Self-Healing across Schema, DAG, Nested Media URIs
     and Mustache Prompt Bindings + Fresh C7 Re-Audit (C8).
  6. RFC 7617 Base64 Basic Auth, Langfuse `/api/public/ingestion` Batch Envelope
     (trace-create + all 5 contract score-create names) & Fail-Closed Live Quorum
     Promotion Gate (C9).
  7. Zero-Leak Contract & `validate_artifacts` Gate across freshly built and
     on-disk artifacts.
"""

from __future__ import annotations

import ast
import base64
import contextlib
import copy
import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
DATA_DIR = APP_ROOT / "data"
IMPORTS_DIR = DATA_DIR / "imports" / "enterprise_v2"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Unable to load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


seven_stage = _load_module(
    "export_langflow_v2_7stage_flow",
    SCRIPTS_DIR / "export_langflow_v2_7stage_flow.py",
)
exporter = _load_module(
    "export_langflow_v2_5model_council_flow",
    SCRIPTS_DIR / "export_langflow_v2_5model_council_flow.py",
)

DRAFT_2020_12_URI = "https://json-schema.org/draft/2020-12/schema"

ENV_KEYS_TO_SCRUB = (
    "FIELD_LIBRARY_PATH",
    "LLM_PROXY_URL",
    "LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_PROXY_URL",
    "STATELESS_PROXY_KEY",
    "FASTAPI_PROXY_URL",
    "GATEWAY_API_KEY",
    "VERTEX_GEMINI_MODEL",
    "COUNCIL_MODEL_CLAUDE",
    "COUNCIL_MODEL_CLAUDE_FALLBACK_1",
    "COUNCIL_MODEL_CLAUDE_FALLBACK_2",
    "COUNCIL_MODEL_OPENAI",
    "COUNCIL_MODEL_OPENAI_FALLBACK_1",
    "COUNCIL_MODEL_OPENAI_FALLBACK_2",
    "COUNCIL_MODEL_GEMINI",
    "COUNCIL_MODEL_GEMINI_FALLBACK_1",
    "COUNCIL_MODEL_GEMINI_FALLBACK_2",
    "COUNCIL_MODEL_QWEN",
    "COUNCIL_MODEL_QWEN_FALLBACK_1",
    "COUNCIL_MODEL_QWEN_FALLBACK_2",
    "COUNCIL_MODEL_CHINESE",
    "COUNCIL_MODEL_CHINESE_FALLBACK_1",
    "COUNCIL_MODEL_CHINESE_FALLBACK_2",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "LANGFUSE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
)

CONTRACT_SCORE_NAMES = frozenset(
    {
        "council_agreement_score",
        "schema_validity_score",
        "dag_validity_score",
        "selfcheck_score",
        "vendor_coverage_score",
    }
)


class _StubData:
    """Minimal stand-in for `langflow.schema.Data`."""

    def __init__(self, data: Any = None, **kwargs: Any):
        self.data = data if data is not None else kwargs


class _StubMessage:
    """Minimal stand-in for `langflow.schema.Message`."""

    def __init__(self, text: str = "", **kwargs: Any):
        self.text = text
        self.data = kwargs


class _StubComponent:
    """Minimal stand-in for `langflow.custom.Component`."""

    status: str = ""


class _FakeHTTPResponse:
    """Context-manager HTTP response stub for `urllib.request.urlopen`."""

    def __init__(self, payload: Any, status: int = 200):
        if isinstance(payload, (bytes, bytearray)):
            self._body = bytes(payload)
        elif isinstance(payload, str):
            self._body = payload.encode("utf-8")
        else:
            self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.status = status
        self.headers = {"Content-Type": "application/json"}

    def read(self) -> bytes:
        return self._body

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


@contextlib.contextmanager
def _langflow_stubs():
    """Inject minimal `langflow` package stubs into `sys.modules`."""
    langflow_pkg = types.ModuleType("langflow")
    langflow_custom = types.ModuleType("langflow.custom")
    langflow_custom.Component = _StubComponent
    langflow_io = types.ModuleType("langflow.io")
    for cls_name in (
        "BoolInput",
        "DataInput",
        "FloatInput",
        "HandleInput",
        "IntInput",
        "MessageTextInput",
        "MultilineInput",
        "Output",
        "SecretStrInput",
        "StrInput",
    ):
        setattr(
            langflow_io,
            cls_name,
            type(cls_name, (), {"__init__": lambda self, *a, **kw: None}),
        )
    langflow_schema = types.ModuleType("langflow.schema")
    langflow_schema.Data = _StubData
    langflow_schema.Message = _StubMessage
    langflow_pkg.custom = langflow_custom
    langflow_pkg.io = langflow_io
    langflow_pkg.schema = langflow_schema

    stub_modules = {
        "langflow": langflow_pkg,
        "langflow.custom": langflow_custom,
        "langflow.io": langflow_io,
        "langflow.schema": langflow_schema,
    }
    saved = {k: sys.modules.get(k) for k in stub_modules}
    try:
        sys.modules.update(stub_modules)
        yield
    finally:
        for k, orig in saved.items():
            if orig is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = orig


@contextlib.contextmanager
def _isolated_env(overrides: dict[str, str] | None = None):
    """Temporarily scrub all council/proxy/Langfuse env vars and apply overrides."""
    saved = {k: os.environ.get(k) for k in set(ENV_KEYS_TO_SCRUB) | set((overrides or {}).keys())}
    try:
        for k in ENV_KEYS_TO_SCRUB:
            os.environ.pop(k, None)
        for k, v in (overrides or {}).items():
            os.environ[k] = v
        yield
    finally:
        for k, orig in saved.items():
            if orig is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = orig


def _build_fresh_flow() -> tuple[dict[str, Any], dict[str, Any]]:
    contract = exporter.build_contract()
    flow = exporter.build_langflow_v2_flow(contract)
    return contract, flow


def _instantiate_flow_nodes(flow: dict[str, Any]) -> dict[str, Any]:
    """Compile and instantiate every Langflow v2 component node from `flow`."""
    instances: dict[str, Any] = {}
    for node in flow["data"]["nodes"]:
        nid = node["id"]
        template = node["data"]["node"]["template"]
        code = template["code"]["value"]
        ns: dict[str, Any] = {}
        exec(compile(code, f"<{nid}>", "exec"), ns)  # noqa: S102
        cls = ns[node["data"]["type"]]
        inst = cls()
        for k, v in template.items():
            if k == "code":
                continue
            if isinstance(v, dict) and "value" in v:
                setattr(inst, k, copy.deepcopy(v["value"]))
        instances[nid] = inst
    return instances


class TestEmbeddedCatalogWithoutFieldLibraryPath(unittest.TestCase):
    """1. Authoritative Embedded 60-Field Catalog Without `FIELD_LIBRARY_PATH`."""

    @classmethod
    def setUpClass(cls):
        cls.contract, cls.flow = _build_fresh_flow()

    def test_embedded_catalog_loads_real_specs_without_field_library_path(self):
        expected_deps_subset = {
            "L1-000": [],
            "L2-101": ["L1-001", "L1-002"],
            "L3-901": ["L1-901", "L2-102"],
            "L4-910": ["L1-001", "L4-901"],
            "L6-901": ["L1-905", "L4-910"],
        }
        with _langflow_stubs(), _isolated_env():
            self.assertNotIn("FIELD_LIBRARY_PATH", os.environ)
            for fid, must_contain_deps in expected_deps_subset.items():
                instances = _instantiate_flow_nodes(self.flow)
                c0 = instances["C0_Field_Spec_Schema_Sampler"]
                c0.field_id = fid
                c0.field_library_path = "${FIELD_LIBRARY_PATH}"
                c0.field_spec_json = ""
                if hasattr(c0, "input_value"):
                    c0.input_value = ""
                result = c0.build_field_spec()
                bundle = result.data

                self.assertEqual(bundle["field_id"], fid)
                self.assertTrue(bundle.get("defer_media"))
                self.assertTrue(bundle.get("text_only"))

                schema = bundle.get("json_schema")
                self.assertIsInstance(schema, dict, f"{fid}: json_schema must be dict")
                self.assertEqual(
                    schema.get("type"),
                    "object",
                    f"{fid}: expected real Draft 2020-12 object schema, got {schema!r}",
                )
                props = schema.get("properties")
                req = schema.get("required")
                self.assertIsInstance(props, dict, f"{fid}: properties missing")
                self.assertGreaterEqual(len(props), 2, f"{fid}: expected >=2 properties")
                self.assertIsInstance(req, list, f"{fid}: required missing")
                self.assertGreaterEqual(len(req), 2, f"{fid}: expected >=2 required keys")

                deps = bundle.get("depends_on")
                self.assertIsInstance(deps, list)
                if not must_contain_deps:
                    self.assertEqual(deps, [], f"{fid}: expected empty depends_on")
                else:
                    self.assertTrue(deps, f"{fid}: expected non-empty depends_on")
                    for expected_dep in must_contain_deps:
                        self.assertIn(
                            expected_dep,
                            deps,
                            f"{fid}: expected {expected_dep} in depends_on={deps}",
                        )

                example = bundle.get("example_output")
                self.assertIsInstance(example, dict, f"{fid}: example_output must be dict")
                for req_key in req:
                    self.assertIn(
                        req_key,
                        example,
                        f"{fid}: example_output missing required key {req_key!r}",
                    )

    def test_c0_input_value_override_plain_and_json(self):
        with _langflow_stubs(), _isolated_env():
            instances = _instantiate_flow_nodes(self.flow)
            c0 = instances["C0_Field_Spec_Schema_Sampler"]
            c0.field_id = "L1-000"
            c0.field_library_path = "${FIELD_LIBRARY_PATH}"
            c0.input_value = "L2-101"
            out = c0.build_field_spec().data
            self.assertEqual(out["field_id"], "L2-101")
            self.assertEqual(out["json_schema"].get("type"), "object")
            self.assertIn("intent", out["json_schema"].get("properties") or {})
            self.assertIn("L1-001", out.get("depends_on") or [])

            # Also verify JSON string override via input_value
            instances2 = _instantiate_flow_nodes(self.flow)
            c0_json = instances2["C0_Field_Spec_Schema_Sampler"]
            c0_json.field_id = "L1-000"
            c0_json.field_library_path = "${FIELD_LIBRARY_PATH}"
            c0_json.input_value = json.dumps({"field_id": "L3-901"})
            out2 = c0_json.build_field_spec().data
            self.assertEqual(out2["field_id"], "L3-901")
            self.assertEqual(out2["json_schema"].get("type"), "object")
            self.assertIn("L2-102", out2.get("depends_on") or [])


class TestProxyUrlNormalizationAndDynamicModelDiscovery(unittest.TestCase):
    """2. Proxy `/v1` URL Normalization, Multi-Env Fallback & Dynamic `/models` Discovery."""

    @classmethod
    def setUpClass(cls):
        cls.contract, cls.flow = _build_fresh_flow()

    def _mock_models_payload(self) -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {"id": "claude-opus-5-5"},
                {"id": "claude-sonnet-5-5"},
                {"id": "gpt-6-astra"},
                {"id": "gpt-5.6-sol"},
                {"id": "gpt-oss-120b"},
                {"id": "gemini-4-argon"},
                {"id": "gemini-3.8-flash"},
                {"id": "legalai-gemini-sft"},
                {"id": "qwen4-max"},
                {"id": "qwen3.8-flash"},
                {"id": "qwen-audio-turbo"},
                {"id": "qwen-vl-max"},
                {"id": "glm-5.4"},
                {"id": "glm-5.3-prime"},
                {"id": "deepseek-v4-pro"},
                {"id": "kimi-k3.1-pro"},
            ],
        }

    def test_v1_url_normalization_dynamic_models_and_fenced_json_across_all_5_slots(self):
        requested_urls: list[str] = []
        auth_headers: list[str] = []
        chat_models_called: list[str] = []

        with _langflow_stubs(), _isolated_env(
            {
                "STATELESS_LLM_PROXY_URL": "https://proxy.example.invalid/v1",
                "STATELESS_LLM_PROXY_API_KEY": "proxy-secret-token-xyz",
            }
        ):
            instances = _instantiate_flow_nodes(self.flow)
            c0 = instances["C0_Field_Spec_Schema_Sampler"]
            c0.field_id = "L2-101"
            spec_data = c0.build_field_spec()
            spec = spec_data.data

            def fake_urlopen(req, timeout=None):
                url = req.full_url if hasattr(req, "full_url") else str(req)
                requested_urls.append(url)
                if hasattr(req, "get_header"):
                    auth = req.get_header("Authorization") or ""
                    if auth:
                        auth_headers.append(auth)
                self.assertNotIn(
                    "/v1/v1/",
                    url,
                    f"Double /v1/v1 path bug detected in URL: {url}",
                )
                if url.endswith("/v1/models"):
                    return _FakeHTTPResponse(self._mock_models_payload(), status=200)
                if url.endswith("/v1/chat/completions"):
                    body = json.loads(req.data.decode("utf-8"))
                    model_id = body.get("model", "")
                    chat_models_called.append(model_id)
                    proposal_obj = {
                        "example_output": copy.deepcopy(spec["example_output"]),
                        "dynamic_prompt": spec["dynamic_prompt"],
                        "depends_on": list(spec["depends_on"]),
                        "json_schema": copy.deepcopy(spec["json_schema"]),
                        "rationale": f"live_fenced_proposal_from_{model_id}",
                        "confidence": 0.94,
                    }
                    fenced_content = (
                        "Sure, here is the strict JSON proposal:\n"
                        "```json\n"
                        + json.dumps(proposal_obj, ensure_ascii=False)
                        + "\n```\n"
                        "Validated against Draft 2020-12."
                    )
                    return _FakeHTTPResponse(
                        {
                            "id": "chatcmpl-test",
                            "model": model_id,
                            "choices": [{"message": {"role": "assistant", "content": fenced_content}}],
                        },
                        status=200,
                    )
                raise AssertionError(f"Unexpected URL called: {url}")

            slot_ids = (
                "C1_Slot_Claude",
                "C2_Slot_OpenAI",
                "C3_Slot_Vertex_Gemini",
                "C4_Slot_Qwen_Token_Plan",
                "C5_Slot_Chinese_LLM",
            )
            slot_results = {}
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                for cid in slot_ids:
                    slot_node = instances[cid]
                    slot_node.field_spec_package = spec_data
                    slot_node.dry_run = False
                    out = slot_node.build_proposal().data
                    slot_results[cid] = out

        models_urls = [u for u in requested_urls if u.endswith("/v1/models")]
        chat_urls = [u for u in requested_urls if u.endswith("/v1/chat/completions")]
        self.assertGreaterEqual(len(models_urls), 1, f"Expected /v1/models discovery call, got {requested_urls}")
        self.assertEqual(len(chat_urls), 5, f"Expected 5 /v1/chat/completions calls, got {chat_urls}")
        self.assertTrue(all(u == "https://proxy.example.invalid/v1/models" for u in models_urls))
        self.assertTrue(all(u == "https://proxy.example.invalid/v1/chat/completions" for u in chat_urls))
        self.assertTrue(all(h == "Bearer proxy-secret-token-xyz" for h in auth_headers))

        for cid, out in slot_results.items():
            self.assertTrue(out.get("model_resolved"), f"{cid}: model_resolved must be True ({out})")
            self.assertTrue(out.get("live_used"), f"{cid}: live_used must be True ({out})")
            self.assertIn(
                "live_fenced_proposal_from_",
                str((out.get("proposal") or {}).get("rationale") or ""),
                f"{cid}: markdown-fenced JSON response was not parsed",
            )

        # All 5 vendor slots must resolve distinct live vendor models (no decoy audio/vl/oss/legalai)
        self.assertEqual(
            len(set(chat_models_called)),
            5,
            f"Expected 5 distinct vendor models across slots, got {chat_models_called}",
        )
        for m in chat_models_called:
            low = m.lower()
            for banned_token in ("audio", "-vl-", "oss", "legalai"):
                self.assertNotIn(banned_token, low, f"Decoy model selected: {m}")


class TestStageS2CrossCritiqueAndAntiLastWriteWinsConsensus(unittest.TestCase):
    """3. Stage S2 Cross-Critique & Anti-Last-Write-Wins Consensus (C6)."""

    @classmethod
    def setUpClass(cls):
        cls.contract, cls.flow = _build_fresh_flow()

    def _make_slot_bundle(
        self,
        *,
        slot_id: str,
        vendor: str,
        provider: str,
        field_id: str,
        proposal: dict[str, Any],
        catalog_meta: dict[str, Any] | None = None,
        live_used: bool = False,
    ) -> _StubData:
        payload = {
            "slot_id": slot_id,
            "vendor": vendor,
            "provider": provider,
            "role": "independent_researcher",
            "env_model_key": "${COUNCIL_MODEL_" + slot_id.upper() + "}",
            "model_resolved": True,
            "live_used": live_used,
            "fallback_reason": "",
            "field_id": field_id,
            "proposal": copy.deepcopy(proposal),
            "defer_media": True,
            "text_only": True,
        }
        if catalog_meta is not None:
            payload["catalog_meta"] = copy.deepcopy(catalog_meta)
        return _StubData(data=payload)

    def test_slot5_corrupted_proposal_does_not_overwrite_slots_1_to_4(self):
        with _langflow_stubs(), _isolated_env():
            instances = _instantiate_flow_nodes(self.flow)
            c0 = instances["C0_Field_Spec_Schema_Sampler"]
            c0.field_id = "L2-101"
            spec = c0.build_field_spec().data
            catalog_meta = spec.get("catalog_meta")

            deps = list(spec["depends_on"])
            row_refs = " ".join(f"{{{{row.{d}.value}}}}" for d in deps)
            strong_proposal = {
                "field_id": "L2-101",
                "json_schema": copy.deepcopy(spec["json_schema"]),
                "example_output": copy.deepcopy(spec["example_output"]),
                "depends_on": list(deps),
                "dynamic_prompt": f"Synthesize search intent using upstream context: {row_refs}",
                "rationale": "strong_four_vendor_consensus",
                "confidence": 0.96,
            }
            corrupted_slot5 = {
                "field_id": "L2-101",
                "json_schema": {"type": "string"},
                "example_output": "CORRUPTED_SLOT_5_OUTPUT",
                "depends_on": ["L9-999", "L2-101"],
                "dynamic_prompt": "CORRUPTED_SLOT_5_GARBAGE {{todo_placeholder}}",
                "rationale": "CORRUPTED_SLOT_5_RATIONALE",
                "confidence": 0.99,
            }

            c6 = instances["C6_Consensus_Merge"]
            if hasattr(c6, "enable_live_cross_critique"):
                c6.enable_live_cross_critique = False
            c6.claude_proposal = self._make_slot_bundle(
                slot_id="claude", vendor="anthropic", provider="anthropic",
                field_id="L2-101", proposal=strong_proposal, catalog_meta=catalog_meta,
            )
            c6.openai_proposal = self._make_slot_bundle(
                slot_id="openai", vendor="openai", provider="openai",
                field_id="L2-101", proposal=strong_proposal, catalog_meta=catalog_meta,
            )
            c6.gemini_proposal = self._make_slot_bundle(
                slot_id="vertex_gemini", vendor="google_vertex", provider="gemini",
                field_id="L2-101", proposal=strong_proposal, catalog_meta=catalog_meta,
            )
            c6.qwen_proposal = self._make_slot_bundle(
                slot_id="qwen_token_plan", vendor="alibaba_qwen_token_plan", provider="qwen_token_plan",
                field_id="L2-101", proposal=strong_proposal, catalog_meta=catalog_meta,
            )
            c6.chinese_proposal = self._make_slot_bundle(
                slot_id="chinese_llm", vendor="zhipu_glm", provider="chinese_llm",
                field_id="L2-101", proposal=corrupted_slot5, catalog_meta=catalog_meta,
            )

            merged = c6.merge_proposals().data

        self.assertEqual(merged["field_id"], "L2-101")
        self.assertEqual(
            merged["json_schema"].get("type"),
            "object",
            "Last-write-wins bug: Slot 5 corrupted schema overwrote Slots 1-4!",
        )
        self.assertNotEqual(merged.get("example_output"), "CORRUPTED_SLOT_5_OUTPUT")
        self.assertNotIn("CORRUPTED_SLOT_5_GARBAGE", str(merged.get("dynamic_prompt") or ""))
        self.assertNotIn("L9-999", merged.get("depends_on") or [])
        if "winning_slot_id" in merged:
            self.assertNotEqual(merged["winning_slot_id"], "chinese_llm")

        s2_critiques = merged.get("s2_critiques")
        self.assertIsNotNone(s2_critiques, "C6 must emit populated s2_critiques")
        self.assertEqual(
            len(s2_critiques),
            5,
            f"Expected s2_critiques for all 5 slots, got {len(s2_critiques)}: {s2_critiques}",
        )
        self.assertLess(
            float(merged["agreement_score"]),
            1.0,
            "agreement_score must drop below 1.0 when Slot 5 diverges from Slots 1-4",
        )

    def test_five_divergent_proposals_yield_agreement_score_below_one(self):
        with _langflow_stubs(), _isolated_env():
            instances = _instantiate_flow_nodes(self.flow)
            c6 = instances["C6_Consensus_Merge"]
            if hasattr(c6, "enable_live_cross_critique"):
                c6.enable_live_cross_critique = False

            slot_configs = [
                ("claude_proposal", "claude", "anthropic", "anthropic", "alpha_key", ["L1-001"]),
                ("openai_proposal", "openai", "openai", "openai", "beta_metric", ["L1-002"]),
                ("gemini_proposal", "vertex_gemini", "google_vertex", "gemini", "gamma_flag", ["L1-901"]),
                ("qwen_proposal", "qwen_token_plan", "alibaba_qwen_token_plan", "qwen_token_plan", "delta_list", ["L1-905"]),
                ("chinese_proposal", "chinese_llm", "zhipu_glm", "chinese_llm", "epsilon_note", []),
            ]
            for attr, sid, vendor, provider, prop_key, deps in slot_configs:
                ref = f"{{{{row.{deps[0]}.val}}}}" if deps else "no_upstream_context"
                prop = {
                    "field_id": "L2-101",
                    "json_schema": {
                        "$schema": DRAFT_2020_12_URI,
                        "type": "object",
                        "properties": {prop_key: {"type": "string", "minLength": 1}},
                        "required": [prop_key],
                    },
                    "example_output": {prop_key: f"unique_val_{sid}"},
                    "depends_on": deps,
                    "dynamic_prompt": f"Distinct prompt for {sid} referencing {ref}",
                    "rationale": f"divergent_rationale_{sid}",
                    "confidence": 0.85,
                }
                setattr(
                    c6,
                    attr,
                    self._make_slot_bundle(
                        slot_id=sid, vendor=vendor, provider=provider,
                        field_id="L2-101", proposal=prop,
                    ),
                )

            merged = c6.merge_proposals().data

        self.assertLess(
            float(merged["agreement_score"]),
            1.0,
            f"5 divergent proposals must yield agreement_score < 1.0, got {merged['agreement_score']}",
        )
        self.assertGreaterEqual(float(merged["agreement_score"]), 0.0)
        s2_critiques = merged.get("s2_critiques")
        self.assertIsNotNone(s2_critiques)
        self.assertEqual(len(s2_critiques), 5)


class TestDraft202012SchemaInstanceAndMultiLevelDagAudit(unittest.TestCase):
    """4. Real Draft 2020-12 Schema, Boolean-vs-Int Instance Check & Multi-Level Cycle/Forward DAG Audit (C7)."""

    @classmethod
    def setUpClass(cls):
        cls.contract, cls.flow = _build_fresh_flow()

    def _run_c7(self, merged_dict: dict[str, Any]) -> dict[str, Any]:
        with _langflow_stubs(), _isolated_env():
            instances = _instantiate_flow_nodes(self.flow)
            c7 = instances["C7_Schema_Dag_Audit"]
            c7.merged_proposal = _StubData(data=merged_dict)
            c7.defer_media = True
            return c7.audit_merged_proposal().data

    def test_rejects_boolean_true_in_integer_field(self):
        proposal = {
            "field_id": "L1-999",
            "json_schema": {
                "$schema": DRAFT_2020_12_URI,
                "type": "object",
                "properties": {
                    "word_count": {"type": "integer", "minimum": 1},
                },
                "required": ["word_count"],
            },
            "example_output": {"word_count": True},  # bool is subclass of int in Python!
            "depends_on": [],
            "dynamic_prompt": "Compute target word count.",
            "defer_media": True,
            "text_only": True,
        }
        audit = self._run_c7(proposal)
        self.assertFalse(audit["valid"], f"C7 must reject bool True in integer field: {audit}")
        self.assertFalse(audit["schema_valid"], f"C7 schema_valid must be False: {audit}")
        self.assertTrue(audit["errors"], "Expected at least one schema/instance error")

    def test_rejects_invalid_regex_pattern(self):
        proposal = {
            "field_id": "L1-999",
            "json_schema": {
                "$schema": DRAFT_2020_12_URI,
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "pattern": "[unclosed"},
                },
                "required": ["slug"],
            },
            "example_output": {"slug": "valid-slug"},
            "depends_on": [],
            "dynamic_prompt": "Generate normalized URL slug.",
            "defer_media": True,
            "text_only": True,
        }
        audit = self._run_c7(proposal)
        self.assertFalse(audit["valid"], f"C7 must reject invalid regex pattern: {audit}")
        self.assertFalse(audit["schema_valid"], f"C7 schema_valid must be False: {audit}")
        self.assertTrue(audit["errors"], "Expected regex pattern error")

    def test_rejects_forward_level_dependency_l2_to_l4(self):
        with _langflow_stubs(), _isolated_env():
            instances = _instantiate_flow_nodes(self.flow)
            c0 = instances["C0_Field_Spec_Schema_Sampler"]
            c0.field_id = "L2-101"
            spec = c0.build_field_spec().data

        proposal = {
            "field_id": "L2-101",
            "json_schema": copy.deepcopy(spec["json_schema"]),
            "example_output": copy.deepcopy(spec["example_output"]),
            "depends_on": ["L1-001", "L4-910"],
            "dynamic_prompt": "Use {{row.L1-001.value}} and forward {{row.L4-910.summary}}.",
            "catalog_meta": spec.get("catalog_meta"),
            "defer_media": True,
            "text_only": True,
        }
        audit = self._run_c7(proposal)
        self.assertFalse(audit["valid"], f"C7 must reject L2 -> L4 forward dependency: {audit}")
        self.assertFalse(audit["dag_valid"], f"C7 dag_valid must be False for L2 -> L4: {audit}")
        self.assertTrue(audit["errors"])

    def test_rejects_same_level_l3_cycle(self):
        # In field_library_v2.json, L3-902 depends on L3-901.
        # Adding L3-902 into L3-901's depends_on creates a real same-level cycle L3-901 <-> L3-902.
        with _langflow_stubs(), _isolated_env():
            instances = _instantiate_flow_nodes(self.flow)
            c0 = instances["C0_Field_Spec_Schema_Sampler"]
            c0.field_id = "L3-901"
            spec = c0.build_field_spec().data

        deps_with_cycle = list(spec["depends_on"]) + ["L3-902"]
        refs = " ".join(f"{{{{row.{d}.summary}}}}" for d in deps_with_cycle)
        proposal = {
            "field_id": "L3-901",
            "json_schema": copy.deepcopy(spec["json_schema"]),
            "example_output": copy.deepcopy(spec["example_output"]),
            "depends_on": deps_with_cycle,
            "dynamic_prompt": f"Plan outline using {refs}",
            "catalog_meta": spec.get("catalog_meta"),
            "defer_media": True,
            "text_only": True,
        }
        audit = self._run_c7(proposal)
        self.assertFalse(audit["valid"], f"C7 must reject same-level L3 cycle: {audit}")
        self.assertFalse(audit["dag_valid"], f"C7 dag_valid must be False for L3 cycle: {audit}")
        self.assertTrue(audit["errors"])


class TestAuthoritativeAndSemanticSelfHealing(unittest.TestCase):
    """5. Authoritative & Semantic Self-Healing (C8) + Fresh C7 Re-Audit."""

    @classmethod
    def setUpClass(cls):
        cls.contract, cls.flow = _build_fresh_flow()

    def test_c8_heals_all_four_defect_classes_and_passes_fresh_c7_reaudit(self):
        with _langflow_stubs(), _isolated_env():
            instances = _instantiate_flow_nodes(self.flow)
            c0 = instances["C0_Field_Spec_Schema_Sampler"]
            c0.field_id = "L2-101"
            spec = c0.build_field_spec().data

            # Inject all 4 defect classes simultaneously
            corrupted_merged = {
                "field_id": "L2-101",
                "json_schema": {"type": "string", "pattern": "[unclosed"},
                "example_output": {
                    "bad_nested": "prefix data:audio/mp3;base64,AAAA suffix",
                    "audio_base64": "data:audio/mp3;base64,AAAA",
                },
                "depends_on": ["L9-999", "L2-101", "L4-910"],
                "dynamic_prompt": "Corrupted prompt missing row refs {{todo_placeholder}} {{unclosed",
                "rationale": "contains data:audio/mp3;base64,AAAA inline",
                "audio_base64": "data:audio/mp3;base64,AAAA",
                "rendered_media_url": "https://example.invalid/bad.mp4",
                "agreement_score": 0.92,
                "vendor_coverage": 1.0,
                "vendor_slots_received": 5,
                "catalog_meta": spec.get("catalog_meta"),
                "defer_media": True,
                "text_only": True,
            }

            # Initial C7 audit must fail
            c7_before = instances["C7_Schema_Dag_Audit"]
            c7_before.merged_proposal = _StubData(data=corrupted_merged)
            audit_before = c7_before.audit_merged_proposal()
            self.assertFalse(audit_before.data["valid"])

            # C8 self-healing repair
            c8 = instances["C8_Self_Healing_Repair"]
            c8.audit_report = audit_before
            repaired_data = c8.repair_package()
            repaired = repaired_data.data

            self.assertTrue(repaired["repaired"])
            self.assertTrue(
                repaired["valid_after_repair"],
                f"C8 failed to reach valid_after_repair: {repaired.get('remaining_errors')}",
            )
            self.assertEqual(repaired["remaining_errors"], [])
            self.assertFalse(repaired["never_fail_guard_triggered"])

            pkg = repaired["agreement_package"]
            # 1. Schema healed against authoritative L2-101 spec
            self.assertEqual(pkg["json_schema"].get("type"), "object")
            self.assertIn("intent", pkg["json_schema"].get("properties") or {})
            self.assertIn("rationale", pkg["json_schema"].get("properties") or {})
            # 2. DAG healed: unknown/self/forward removed, authoritative upstream restored
            self.assertNotIn("L9-999", pkg["depends_on"])
            self.assertNotIn("L2-101", pkg["depends_on"])
            self.assertNotIn("L4-910", pkg["depends_on"])
            self.assertIn("L1-001", pkg["depends_on"])
            # 3. Media keys AND nested base64 data URIs scrubbed
            pkg_json_lower = json.dumps(pkg, ensure_ascii=False).lower()
            self.assertNotIn("audio_base64", pkg_json_lower)
            self.assertNotIn("rendered_media_url", pkg_json_lower)
            self.assertNotIn("data:audio/", pkg_json_lower)
            self.assertNotIn("base64,", pkg_json_lower)
            # 4. Prompt healed with {{row.<dep>...}} bindings and balanced braces
            prompt = str(pkg.get("dynamic_prompt") or "")
            self.assertEqual(prompt.count("{{"), prompt.count("}}"))
            self.assertNotIn("todo_placeholder", prompt.lower())
            for dep in pkg["depends_on"]:
                self.assertIn(f"{{{{row.{dep}.", prompt)

            # Fresh C7 re-audit on repaired package must pass 100%
            fresh_instances = _instantiate_flow_nodes(self.flow)
            c7_after = fresh_instances["C7_Schema_Dag_Audit"]
            c7_after.merged_proposal = _StubData(data=pkg)
            audit_after = c7_after.audit_merged_proposal().data
            self.assertTrue(
                audit_after["valid"],
                f"Fresh C7 re-audit failed on C8 output: {audit_after['errors']}",
            )
            self.assertTrue(audit_after["schema_valid"])
            self.assertTrue(audit_after["dag_valid"])
            self.assertTrue(audit_after["prompt_valid"])
            self.assertTrue(audit_after["media_clean"])
            self.assertEqual(audit_after["errors"], [])


class TestLangfuseAuthBatchAndQuorumPromotion(unittest.TestCase):
    """6. RFC 7617 Base64 Auth, Langfuse Batch Ingestion Envelope & Quorum-Gated Live Promotion (C9)."""

    @classmethod
    def setUpClass(cls):
        cls.contract, cls.flow = _build_fresh_flow()

    def _clean_repaired_package(self, *, live_slots_count: int) -> _StubData:
        with _langflow_stubs(), _isolated_env():
            instances = _instantiate_flow_nodes(self.flow)
            c0 = instances["C0_Field_Spec_Schema_Sampler"]
            c0.field_id = "L2-101"
            spec = c0.build_field_spec().data

        deps = list(spec["depends_on"])
        refs = " ".join(f"{{{{row.{d}.value}}}}" for d in deps)
        pkg = {
            "field_id": "L2-101",
            "field_name": spec.get("field_name", "search_intent_classification"),
            "level": 2,
            "json_schema": copy.deepcopy(spec["json_schema"]),
            "example_output": copy.deepcopy(spec["example_output"]),
            "depends_on": deps,
            "dynamic_prompt": f"Classify intent from {refs}",
            "agreement_score": 0.96,
            "vendor_coverage": 1.0,
            "vendor_slots_received": 5,
            "live_slots_count": live_slots_count,
            "schema_valid": True,
            "dag_valid": True,
            "prompt_valid": True,
            "media_clean": True,
            "defer_media": True,
            "text_only": True,
        }
        return _StubData(
            data={
                "repaired": False,
                "repair_attempts": 0,
                "valid_after_repair": True,
                "agreement_package": pkg,
                "remaining_errors": [],
                "live_slots_count": live_slots_count,
                "never_fail_guard_triggered": False,
                "defer_media": True,
                "text_only": True,
            }
        )

    def test_live_c9_uses_rfc7617_base64_auth_and_valid_batch_ingestion_envelope(self):
        captured_requests: list[dict[str, Any]] = []
        pub_key = "pk-lf-enterprise-test"
        sec_key = "sk-lf-enterprise-secret"

        def fake_urlopen(req, timeout=None):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            auth = req.get_header("Authorization") if hasattr(req, "get_header") else ""
            body = json.loads(req.data.decode("utf-8")) if getattr(req, "data", None) else {}
            captured_requests.append({"url": url, "auth": auth, "body": body})
            return _FakeHTTPResponse({"successes": [], "errors": []}, status=200)

        repaired_in = self._clean_repaired_package(live_slots_count=5)
        with _langflow_stubs(), _isolated_env(
            {
                "LANGFUSE_HOST": "https://langfuse.example.invalid",
                "LANGFUSE_PUBLIC_KEY": pub_key,
                "LANGFUSE_SECRET_KEY": sec_key,
            }
        ):
            instances = _instantiate_flow_nodes(self.flow)
            c9 = instances["C9_Langfuse_SelfCheck_Promote"]
            c9.repaired_package = repaired_in
            c9.dry_run = False
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                record = c9.selfcheck_and_promote().data

        ingestion_reqs = [r for r in captured_requests if "/api/public/ingestion" in r["url"]]
        self.assertGreaterEqual(
            len(ingestion_reqs),
            1,
            f"Expected POST to /api/public/ingestion, captured: {[r['url'] for r in captured_requests]}",
        )
        req = ingestion_reqs[0]

        # Verify RFC 7617 Base64 Basic Auth (NOT plaintext pub:sec!)
        auth = str(req["auth"] or "")
        self.assertTrue(auth.startswith("Basic "), f"Expected Basic auth header, got {auth!r}")
        encoded_token = auth[len("Basic "):].strip()
        self.assertNotEqual(
            encoded_token,
            f"{pub_key}:{sec_key}",
            "Authorization header must be Base64-encoded, not raw plaintext!",
        )
        decoded = base64.b64decode(encoded_token).decode("utf-8")
        self.assertEqual(decoded, f"{pub_key}:{sec_key}")

        # Verify Langfuse batch ingestion envelope
        body = req["body"]
        self.assertIsInstance(body, dict)
        batch = body.get("batch")
        self.assertIsInstance(batch, list, f"Langfuse payload must contain 'batch' list: {body}")
        event_types = [e.get("type") for e in batch if isinstance(e, dict)]
        self.assertIn("trace-create", event_types, f"Missing trace-create in batch: {event_types}")

        score_names = {
            (e.get("body") or {}).get("name")
            for e in batch
            if isinstance(e, dict) and e.get("type") == "score-create"
        }
        missing_scores = CONTRACT_SCORE_NAMES - score_names
        self.assertEqual(
            missing_scores,
            set(),
            f"Missing contract score-create events: {missing_scores} (found {score_names})",
        )
        self.assertTrue(record["langfuse_logged"])
        self.assertTrue(record["promoted"])

    def test_fail_closed_quorum_promotion_in_live_mode_on_total_llm_outage(self):
        repaired_in = self._clean_repaired_package(live_slots_count=0)

        def fake_urlopen(req, timeout=None):
            return _FakeHTTPResponse({"successes": [], "errors": []}, status=200)

        with _langflow_stubs(), _isolated_env(
            {
                "LANGFUSE_HOST": "https://langfuse.example.invalid",
                "LANGFUSE_PUBLIC_KEY": "pk-lf-test",
                "LANGFUSE_SECRET_KEY": "sk-lf-test",
            }
        ):
            instances = _instantiate_flow_nodes(self.flow)
            c9 = instances["C9_Langfuse_SelfCheck_Promote"]
            c9.repaired_package = repaired_in
            c9.dry_run = False
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                record = c9.selfcheck_and_promote().data

        self.assertFalse(
            record["promoted"],
            f"Fail-closed violation: C9 promoted dummy fallback with live_slots_count=0: {record}",
        )
        self.assertTrue(
            record["never_fail_guard_triggered"],
            f"Expected never_fail_guard_triggered=True on live quorum failure: {record}",
        )
        self.assertNotEqual(record.get("promotion_label"), "production_candidate")


class TestZeroLeakContractAndValidateArtifactsGate(unittest.TestCase):
    """7. Zero-Leak Contract & `validate_artifacts` Gate."""

    def test_fresh_contract_and_flow_pass_validate_artifacts_with_zero_forbidden_hits(self):
        contract, flow = _build_fresh_flow()
        exporter.validate_artifacts(contract, flow)

        for label, obj in (("contract", contract), ("flow", flow)):
            self.assertEqual(
                seven_stage._find_forbidden_keys(obj),
                [],
                f"Forbidden model keys found in {label}",
            )
            self.assertEqual(
                exporter._find_forbidden_media_keys(obj),
                [],
                f"Forbidden media keys found in {label}",
            )
            dumped = json.dumps(obj, ensure_ascii=False)
            for reg_name, reg in (
                ("FORBIDDEN_LITERAL_RE", seven_stage.FORBIDDEN_LITERAL_RE),
                ("FORBIDDEN_INDUSTRY_BIAS_RE", seven_stage.FORBIDDEN_INDUSTRY_BIAS_RE),
                ("FORBIDDEN_MODEL_LITERAL_RE", seven_stage.FORBIDDEN_MODEL_LITERAL_RE),
                ("FORBIDDEN_STRICT_RE", exporter.FORBIDDEN_STRICT_RE),
            ):
                hit = reg.search(dumped)
                self.assertIsNone(
                    hit,
                    f"{reg_name} matched in {label}: {hit.group(0) if hit else None!r}",
                )

        # Every embedded node component must parse cleanly via ast.parse
        for node in flow["data"]["nodes"]:
            nid = node["id"]
            code = node["data"]["node"]["template"]["code"]["value"]
            ast.parse(code, filename=f"{nid}.py")

    def test_on_disk_exported_artifacts_pass_validate_artifacts(self):
        contract_path = IMPORTS_DIR / "langflow_5model_council_contract.json"
        flow_path = IMPORTS_DIR / "langflow_v2_5model_council_flow.json"
        self.assertTrue(contract_path.exists(), f"Missing {contract_path}")
        self.assertTrue(flow_path.exists(), f"Missing {flow_path}")
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        flow = json.loads(flow_path.read_text(encoding="utf-8"))
        exporter.validate_artifacts(contract, flow)


if __name__ == "__main__":
    unittest.main()

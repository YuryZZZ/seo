"""Regression tests for the Full FastAPI External Frontier Model Set in Local Waterfall Studio."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_llm_router as router_mod  # noqa: E402
import local_studio_ui as ui_mod  # noqa: E402
import run_local_waterfall_server as server_runner  # noqa: E402
from local_state_store import LocalStateStore  # noqa: E402


class TestFastAPIModelSetRouter(unittest.TestCase):
    def test_full_canonical_fastapi_model_catalog_present(self) -> None:
        router = router_mod.LocalLLMRouter(
            env={
                "OPENAI_API_KEY": "sk-proj-test-openai-0001",
                "ANTHROPIC_API_KEY": "sk-ant-test-anthropic-0002",
                "GEMINI_API_KEY": "AIzaSyTestGeminiKey0000000003",
                "DEEPSEEK_API_KEY": "sk-deepseek-test-0004",
                "MOONSHOT_API_KEY": "sk-moonshot-test-0005",
                "ZAI_API_KEY": "zai-test-token-0006",
                "QWEN_API_KEY": "sk-qwen-test-0007",
            }
        )
        catalog = router.get_model_catalog()
        self.assertEqual(catalog["status"], "ok")
        self.assertTrue(catalog["sft_models_excluded"])
        self.assertEqual(catalog["total_models"], 21)
        self.assertEqual(catalog["ready_models"], 21)
        ids = {m["id"] for m in catalog["models"]}
        for expected in (
            "claude-opus-5-5",
            "claude-fable-5-1",
            "claude-sonnet-5-5",
            "gpt-6-astra",
            "gpt-6.1-sol",
            "gpt-5.6-sol",
            "gpt-5.6-terra",
            "gpt-5.6-luna",
            "gemini-4-argon",
            "gemini-3.1-pro",
            "gemini-3.8-flash",
            "deepseek-v4-pro",
            "deepseek-v4.1-flash",
            "kimi-k3",
            "kimi-k2.7-code-highspeed",
            "glm-5.4",
            "glm-5.3",
            "glm-5.3-flash",
            "qwen3.8-max-token-plan",
            "qwen3.8-flash-token-plan",
            "qwen3.6-plus-token-plan",
        ):
            self.assertIn(expected, ids)

    def test_sft_models_strictly_blocked_from_fastapi_router(self) -> None:
        router = router_mod.LocalLLMRouter(env={"STATELESS_LLM_PROXY_URL": "http://127.0.0.1:9001/v1"})
        for bad in ("v18", "v17", "v15", "v19.6", "v19.7", "dual_19", "legalai-adjudication-v18-lite"):
            self.assertTrue(router_mod.is_prohibited_sft_model(bad))
            with self.assertRaises(ValueError):
                router.complete([{"role": "user", "content": "hi"}], model=bad)

    def test_stateless_proxy_routes_all_models_unthrottled(self) -> None:
        router = router_mod.LocalLLMRouter(
            env={"STATELESS_LLM_PROXY_URL": "http://127.0.0.1:9001/v1"}
        )
        catalog = router.get_model_catalog()
        self.assertTrue(catalog["proxy_ready"])
        self.assertEqual(catalog["ready_models"], 21)
        self.assertTrue(all(m["route_via"] == "stateless_llm_proxy" for m in catalog["models"]))

        seen_payloads: list[dict[str, Any]] = []

        def fake_transport(spec: Any, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
            seen_payloads.append(dict(payload))
            return {"choices": [{"message": {"content": "<think>internal</think>Final answer"}}]}

        # Passing low max_tokens=2048 must be stripped for stateless_llm_proxy (zero throttling).
        res = router.complete(
            [{"role": "user", "content": "Draft"}],
            model="deepseek-v4-pro",
            max_tokens=2048,
            transport=fake_transport,
        )
        self.assertEqual(res["provider"], "stateless_llm_proxy")
        self.assertEqual(res["model"], "deepseek-v4-pro")
        self.assertEqual(res["content"], "Final answer")
        self.assertNotIn("max_tokens", seen_payloads[0])

    def test_direct_model_routing_and_moonshot_temperature_quirk(self) -> None:
        router = router_mod.LocalLLMRouter(
            env={
                "OPENAI_API_KEY": "sk-proj-test-openai-0001",
                "MOONSHOT_API_KEY": "sk-moonshot-test-0005",
                "QWEN_API_KEY": "sk-qwen-test-0007",
            }
        )
        calls: list[tuple[str, dict[str, Any]]] = []

        def fake_transport(spec: Any, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
            calls.append((spec.id, dict(payload)))
            return {"choices": [{"message": {"content": "OK"}}]}

        res_kimi = router.complete(
            [{"role": "user", "content": "Hello"}],
            model="kimi-k3",
            temperature=0.2,
            transport=fake_transport,
        )
        self.assertEqual(res_kimi["provider"], "moonshot")
        self.assertEqual(res_kimi["model"], "kimi-k3")
        self.assertEqual(calls[0][1]["temperature"], 1.0)

        res_qwen = router.complete(
            [{"role": "user", "content": "Hello"}],
            model="qwen3.8-max-token-plan",
            transport=fake_transport,
        )
        self.assertEqual(res_qwen["provider"], "qwen")
        self.assertEqual(res_qwen["model"], "qwen3.8-max")

        router_ds = router_mod.LocalLLMRouter(env={"DEEPSEEK_API_KEY": "sk-deepseek-test-0004"})
        ds_calls: list[dict[str, Any]] = []

        def fake_ds_transport(spec: Any, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
            ds_calls.append(dict(payload))
            return {"choices": [{"message": {"content": "DS OK"}}]}

        res_ds = router_ds.complete(
            [{"role": "user", "content": "Hello"}],
            model="deepseek-v4.1-flash",
            transport=fake_ds_transport,
        )
        self.assertEqual(res_ds["provider"], "deepseek")
        self.assertEqual(res_ds["model"], "deepseek-flash")
        self.assertEqual(ds_calls[0]["model"], "deepseek-flash")

    def test_local_models_endpoint_and_sft_rejection_on_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = LocalStateStore(Path(td) / "state")
            router = router_mod.LocalLLMRouter(env={"DEEPSEEK_API_KEY": "sk-deepseek-test-0004"})
            server_mod = server_runner.load_local_server_module(store, llm_router=router)

            code, data = server_runner.dispatch_local_request(
                server_mod, store, "GET", "/v2/local-models", llm_router=router
            )
            self.assertEqual(code, 200)
            self.assertEqual(data["total_models"], 21)
            self.assertEqual(data["ready_models"], 2)  # deepseek-v4-pro + deepseek-v4.1-flash

            bad_code, bad_data = server_runner.dispatch_local_request(
                server_mod,
                store,
                "POST",
                "/v2/generate-masterpiece",
                body={"keyword": "test", "dry_run": True, "llm_model": "v18"},
                llm_router=router,
            )
            self.assertEqual(bad_code, 400)
            self.assertIn("SFT", bad_data["error"])

    def test_studio_ui_renders_fastapi_model_selector(self) -> None:
        html = ui_mod.render_studio_html()
        self.assertIn('id="llm_model"', html)
        self.assertIn("/v2/local-models", html)
        self.assertIn("FastAPI Frontier Model Set", html)


if __name__ == "__main__":
    unittest.main()

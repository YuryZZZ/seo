"""Malformed-input & non-finite JSON hardening tests for Waterfall local scripts (TASK-215).

Covers all 6 audited local Waterfall scripts (strictly offline, zero GCP, zero network):
1. `scripts/local_cms_exporter.py`
2. `scripts/local_generate_article.py`
3. `scripts/local_quality_benchmark.py`
4. `scripts/local_smoke_demo.py`
5. `scripts/local_graph_endpoints.py`
6. `scripts/local_llm_router.py`
"""

from __future__ import annotations

import ast
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"

TARGET_SCRIPTS = (
    "local_cms_exporter.py",
    "local_generate_article.py",
    "local_quality_benchmark.py",
    "local_smoke_demo.py",
    "local_graph_endpoints.py",
    "local_llm_router.py",
)


def _load_script(stem: str) -> Any:
    path = SCRIPTS_DIR / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(f"wf_hardening_{stem}", str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


cms_exp = _load_script("local_cms_exporter")
gen_art = _load_script("local_generate_article")
qual_bench = _load_script("local_quality_benchmark")
smoke_demo = _load_script("local_smoke_demo")
graph_ep = _load_script("local_graph_endpoints")
llm_router = _load_script("local_llm_router")


class TestWaterfallLocalScriptsStructuralGuards(unittest.TestCase):
    def test_zero_unguarded_urlparse_or_urlsplit_across_all_6_scripts(self) -> None:
        for fname in TARGET_SCRIPTS:
            path = SCRIPTS_DIR / fname
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=fname)
            unguarded: list[int] = []

            def _walk(node: ast.AST, in_try: bool) -> None:
                if isinstance(node, ast.Try):
                    for child in node.body:
                        _walk(child, True)
                    for handler in node.handlers:
                        _walk(handler, in_try)
                    for child in node.orelse + node.finalbody:
                        _walk(child, in_try)
                    return
                if isinstance(node, ast.Call):
                    fn = node.func
                    name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
                    if name in ("urlparse", "urlsplit") and not in_try:
                        unguarded.append(node.lineno)
                for child in ast.iter_child_nodes(node):
                    _walk(child, in_try)

            _walk(tree, False)
            self.assertEqual(unguarded, [], f"Unguarded urlparse/urlsplit in {fname} at line(s): {unguarded}")


class TestLocalCmsExporterHardening(unittest.TestCase):
    def test_origin_and_url_validators_handle_malformed_ipv6_ports_control_chars_and_nonstrings(self) -> None:
        bad_urls: list[Any] = [
            "http://[::1",
            "https://[invalid]/page",
            "http://example.com:99999/a",
            "https://example.com:notaport/a",
            "https://example.com/\x00bad",
            "https://example.com/\r\nX:1",
            "https://example.com/\x7f",
            123,
            ["https://example.com"],
        ]
        for bad in bad_urls:
            self.assertEqual(cms_exp._origin_from_url(bad), "")
            with self.assertRaises(cms_exp.ReleasePackValidationError):
                cms_exp._validate_site_base_url(bad)
            with self.assertRaises(cms_exp.ReleasePackValidationError):
                cms_exp._validate_canonical_url(bad, context="unit-test")

    def test_read_json_file_rejects_nonfinite_corrupt_and_nondict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx, raw in enumerate(
                (
                    '{"score": NaN}',
                    '{"score": Infinity}',
                    '{"score": -Infinity}',
                    "{corrupt json",
                )
            ):
                p = root / f"bad_{idx}.json"
                p.write_text(raw, encoding="utf-8")
                with self.assertRaises(cms_exp.ReleasePackValidationError):
                    cms_exp._read_json_file(p, expect_dict=True)

            arr_path = root / "arr.json"
            arr_path.write_text('["not", "a", "dict"]', encoding="utf-8")
            with self.assertRaises(cms_exp.ReleasePackValidationError):
                cms_exp._read_json_file(arr_path, expect_dict=True)

    def test_export_rejects_null_byte_paths(self) -> None:
        with self.assertRaises(cms_exp.ReleasePackValidationError):
            cms_exp.export_local_cms_release_pack(input_dir="bad\x00input")
        with self.assertRaises(cms_exp.ReleasePackValidationError):
            cms_exp.export_local_cms_release_pack(input_dir=".", output_dir="bad\x00out")


class TestLocalGenerateArticleAndBenchmarkHardening(unittest.TestCase):
    def test_write_json_tracked_enforces_allow_nan_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            written: list[dict[str, Any]] = []
            with self.assertRaises(ValueError):
                gen_art._write_json_tracked(Path(tmp), "bad.json", {"score": float("nan")}, written)
            self.assertFalse((Path(tmp) / "bad.json").exists())

    def test_generate_and_benchmark_reject_null_byte_paths(self) -> None:
        with self.assertRaises(ValueError):
            gen_art._validate_path_str("bad\x00dir", "output_dir")
        with self.assertRaises(ValueError):
            gen_art.generate_batch_articles(batch_path="bad\x00batch.csv")
        with self.assertRaises(ValueError):
            qual_bench.run_local_quality_benchmark(output_dir="bad\x00bench")


class TestLocalSmokeDemoHardening(unittest.TestCase):
    def test_verify_deliverable_dir_handles_corrupt_nonfinite_and_nondict_json_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            (out_dir / "article.html").write_text("<!DOCTYPE html><html><body>kubernetes finops cost allocation</body></html>", encoding="utf-8")
            (out_dir / "article.md").write_text("---\ntitle: test\n---\nkubernetes finops cost allocation\n", encoding="utf-8")
            (out_dir / "seo_head.json").write_text('{"score": NaN}', encoding="utf-8")
            (out_dir / "schema_graph.json").write_text("{corrupt json", encoding="utf-8")
            (out_dir / "deliverable_bundle.json").write_text("{}", encoding="utf-8")
            (out_dir / "audit_and_score.json").write_text('["not-a-dict"]', encoding="utf-8")
            (out_dir / "summary.json").write_text('{"val": Infinity}', encoding="utf-8")

            res = smoke_demo.verify_deliverable_dir(out_dir, keyword="kubernetes finops cost allocation")
            self.assertFalse(res["verified"])
            joined = "\n".join(res["errors"])
            self.assertIn("seo_head.json", joined)
            self.assertIn("schema_graph.json", joined)
            self.assertIn("audit_and_score.json", joined)
            self.assertIn("summary.json", joined)
            # Result itself must be strictly RFC-8259 JSON serializable
            json.dumps(res, allow_nan=False)

    def test_run_smoke_demo_rejects_null_byte_output_dir(self) -> None:
        with self.assertRaises(ValueError):
            smoke_demo.run_smoke_demo(output_dir="bad\x00smoke")


class TestLocalGraphEndpointsHardening(unittest.TestCase):
    def test_inspect_flow_file_flags_nonfinite_nondict_bad_shapes_and_null_byte_paths(self) -> None:
        bad_null = graph_ep._inspect_flow_file("g_null", Path("bad\x00flow.json"), "/v2/local-graphs/run-article")
        self.assertEqual(bad_null["status"], "invalid")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = {
                "nan.json": '{"name": "x", "data": {"nodes": [], "edges": [], "score": NaN}}',
                "list_root.json": '["not", "a", "dict"]',
                "bad_data.json": '{"name": "x", "data": "not-a-dict"}',
                "bad_nodes.json": '{"name": "x", "data": {"nodes": "not-a-list", "edges": []}}',
                "bad_edges.json": '{"name": "x", "data": {"nodes": [], "edges": 42}}',
            }
            for fname, content in cases.items():
                fpath = root / fname
                fpath.write_text(content, encoding="utf-8")
                info = graph_ep._inspect_flow_file(fname, fpath, "/v2/local-graphs/run-article")
                self.assertEqual(info["status"], "invalid", f"Expected invalid for {fname}, got {info}")
                json.dumps(info, allow_nan=False)

    def test_dispatch_rejects_non_dict_payload_with_400(self) -> None:
        for bad_payload in (["list"], 123, "string"):
            code, resp = graph_ep.dispatch_local_graph_request("POST", "/v2/local-graphs/run-article", bad_payload)
            self.assertEqual(code, 400)
            self.assertEqual(resp["status"], "error")

    def test_allowlist_and_endpoint_url_validators_handle_malformed_ipv6(self) -> None:
        with mock.patch.dict("os.environ", {"WATERFALL_LOCAL_GRAPH_ALLOWED_HOSTS": "http://[::1,http://127.0.0.1:99999"}):
            self.assertFalse(graph_ep._is_allowlisted_host("http", "127.0.0.1", 8082))
        for bad_url in ("http://[::1", "http://127.0.0.1:99999"):
            with self.assertRaises(ValueError):
                graph_ep._validate_local_endpoint_url(bad_url, field_name="runner_url")


class TestLocalLlmRouterHardening(unittest.TestCase):
    def test_router_rejects_nonfinite_cooldown_and_temperature(self) -> None:
        for bad_num in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                llm_router.LocalLLMRouter(env={}, cooldown_seconds=bad_num)

        router = llm_router.LocalLLMRouter(env={"OPENAI_API_KEY": "sk-test-1234567890abcdef"})
        spec = llm_router.PROVIDER_SPECS_BY_ID["openai"]
        for bad_temp in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                router._build_request(
                    spec,
                    [{"role": "user", "content": "hi"}],
                    model=None,
                    temperature=bad_temp,
                    max_tokens=64,
                )

    def test_default_transport_rejects_nonfinite_request_and_response_and_nondict_response(self) -> None:
        spec = llm_router.PROVIDER_SPECS_BY_ID["openai"]
        with self.assertRaises(ValueError):
            llm_router.LocalLLMRouter._default_transport(
                spec,
                "http://127.0.0.1:9/v1/chat/completions",
                {"Content-Type": "application/json"},
                {"temperature": float("nan")},
                1.0,
            )

        for raw_body in (b'{"choices": [], "score": NaN}', b'["not-a-dict"]'):
            fake_resp = mock.MagicMock()
            fake_resp.__enter__.return_value = fake_resp
            fake_resp.read.return_value = raw_body
            with mock.patch.object(llm_router.urllib.request, "urlopen", return_value=fake_resp):
                with self.assertRaises(ValueError):
                    llm_router.LocalLLMRouter._default_transport(
                        spec,
                        "http://127.0.0.1:9/v1/chat/completions",
                        {"Content-Type": "application/json"},
                        {"model": "x"},
                        1.0,
                    )

    def test_extract_content_and_sanitize_url_handle_malformed_inputs(self) -> None:
        spec = llm_router.PROVIDER_SPECS_BY_ID["openai"]
        for bad_resp in (None, [], "plain", 123):
            self.assertEqual(llm_router.LocalLLMRouter._extract_content(spec, bad_resp), "")
        cleaned = llm_router._sanitize_url_for_display("https://user:secret@example.com/v1\r\n\x00\x7f?api_key=abc")
        self.assertEqual(cleaned, "https://example.com/v1")
        self.assertNotIn("secret", cleaned)
        self.assertNotIn("\r", cleaned)
        self.assertNotIn("\x00", cleaned)


if __name__ == "__main__":
    unittest.main()

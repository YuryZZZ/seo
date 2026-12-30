#!/usr/bin/env python3
"""Comprehensive verification suite for the Langflow v2 Article Masterpiece Generator flow.

Covers:
  1. Exporter output & JSON schema structure (6 nodes, 5 edges, Langflow 1.14.1 metadata)
  2. Node/edge handle parity (œ-escaped sorted compact JSON, targetHandle.type='other', HandleInput)
  3. Zero node overlaps and >=640px horizontal spacing
  4. Python AST compilation & class/method verification for every component's code template
  5. Zero hardcoded vertical/industry bias, forbidden literals, or hardcoded model IDs (positive + negative)
  6. Deterministic dry_run=True end-to-end 6-node execution across diverse subjects
  7. Local PC runner URL resolution (default port 8088, env override) + mocked live runner & offline fallback
"""

from __future__ import annotations

import ast
import copy
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import types
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
IMPORTS_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"
FLOW_JSON_PATH = IMPORTS_DIR / "langflow_v2_article_masterpiece_flow.json"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Unable to load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


exporter = _load_module(
    "export_langflow_v2_article_masterpiece_flow",
    SCRIPTS_DIR / "export_langflow_v2_article_masterpiece_flow.py",
)
graph_runner = _load_module(
    "run_local_langflow_article_graph",
    SCRIPTS_DIR / "run_local_langflow_article_graph.py",
)


class _LangflowStubData:
    def __init__(self, data: Any = None, **kwargs: Any) -> None:
        self.data = data if data is not None else kwargs


class _LangflowStubComponent:
    pass


class _LangflowStubIO:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


def _make_langflow_stubs() -> dict[str, types.ModuleType]:
    lf = types.ModuleType("langflow")
    lf_custom = types.ModuleType("langflow.custom")
    lf_io = types.ModuleType("langflow.io")
    lf_schema = types.ModuleType("langflow.schema")

    lf_custom.Component = _LangflowStubComponent
    for cls_name in (
        "BoolInput",
        "DataInput",
        "DropdownInput",
        "FloatInput",
        "IntInput",
        "MultilineInput",
        "Output",
        "SecretStrInput",
        "StrInput",
    ):
        setattr(lf_io, cls_name, _LangflowStubIO)
    lf_schema.Data = _LangflowStubData

    lf.custom = lf_custom
    lf.io = lf_io
    lf.schema = lf_schema
    return {
        "langflow": lf,
        "langflow.custom": lf_custom,
        "langflow.io": lf_io,
        "langflow.schema": lf_schema,
    }


class _FakeHttpResponse(io.BytesIO):
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        super().__init__(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        self.status = status

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class TestLangflowArticleMasterpieceFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.flow = exporter.build_langflow_v2_article_masterpiece_flow()
        exporter.validate_flow(cls.flow)
        if FLOW_JSON_PATH.exists():
            cls.disk_flow = json.loads(FLOW_JSON_PATH.read_text(encoding="utf-8"))
        else:
            cls.disk_flow = None

    def _instantiate_nodes(self, flow: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        stubs = _make_langflow_stubs()
        saved = {k: sys.modules.get(k) for k in stubs}
        sys.modules.update(stubs)
        instances: dict[str, Any] = {}
        try:
            for node in flow["data"]["nodes"]:
                nid = node["id"]
                template = node["data"]["node"]["template"]
                code = template["code"]["value"]
                ns: dict[str, Any] = {}
                exec(compile(code, f"<{nid}>", "exec"), ns)  # noqa: S102
                node_type = node["data"]["type"]
                cls_obj = ns[node_type]
                inst = cls_obj()
                for k, v in template.items():
                    if k == "code":
                        continue
                    if isinstance(v, dict) and "value" in v:
                        setattr(inst, k, copy.deepcopy(v["value"]))
                instances[nid] = inst
        except Exception:
            for k, orig in saved.items():
                if orig is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = orig
            raise
        return instances, saved

    def _restore_modules(self, saved: dict[str, Any]) -> None:
        for k, orig in saved.items():
            if orig is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = orig

    def test_exported_json_file_exists_and_matches_builder(self) -> None:
        self.assertTrue(FLOW_JSON_PATH.exists(), f"Missing exported flow JSON: {FLOW_JSON_PATH}")
        self.assertIsNotNone(self.disk_flow)
        self.assertEqual(self.disk_flow, self.flow)
        self.assertEqual(self.disk_flow["name"], "Enterprise Waterfall v2 - Article Masterpiece Generator")
        self.assertEqual(self.disk_flow["last_tested_version"], "1.14.1")
        self.assertFalse(self.disk_flow["is_component"])

    def test_six_node_connected_topology_and_handle_parity(self) -> None:
        nodes = self.flow["data"]["nodes"]
        edges = self.flow["data"]["edges"]
        self.assertEqual(len(nodes), 6)
        self.assertEqual(len(edges), 5)
        self.assertEqual(
            [n["id"] for n in nodes],
            [
                "Brief_Input",
                "A1_Brief_Normalizer",
                "A2_Waterfall_7Stage_Runner",
                "A3_Prose_And_SEO_Audit",
                "A4_PrePublish_Gate_And_CMS_Pack",
                "Article_Output",
            ],
        )

        nodes_by_id = {n["id"]: n for n in nodes}
        expected_pairs = [
            ("Brief_Input", "A1_Brief_Normalizer"),
            ("A1_Brief_Normalizer", "A2_Waterfall_7Stage_Runner"),
            ("A2_Waterfall_7Stage_Runner", "A3_Prose_And_SEO_Audit"),
            ("A3_Prose_And_SEO_Audit", "A4_PrePublish_Gate_And_CMS_Pack"),
            ("A4_PrePublish_Gate_And_CMS_Pack", "Article_Output"),
        ]
        self.assertEqual([(e["source"], e["target"]) for e in edges], expected_pairs)

        for edge in edges:
            src_raw = edge["sourceHandle"]
            tgt_raw = edge["targetHandle"]
            self.assertIn("œ", src_raw)
            self.assertIn("œ", tgt_raw)
            src_h = json.loads(src_raw.replace("œ", '"'))
            tgt_h = json.loads(tgt_raw.replace("œ", '"'))
            self.assertEqual(src_raw, exporter._encode_reactflow_handle(src_h))
            self.assertEqual(tgt_raw, exporter._encode_reactflow_handle(tgt_h))

            src_node = nodes_by_id[edge["source"]]
            tgt_node = nodes_by_id[edge["target"]]
            self.assertEqual(src_h["id"], edge["source"])
            self.assertEqual(src_h["dataType"], src_node["data"]["type"])
            self.assertIn(src_h["name"], [o["name"] for o in src_node["data"]["node"]["outputs"]])

            self.assertEqual(tgt_h["id"], edge["target"])
            self.assertEqual(tgt_h["type"], "other")
            self.assertEqual(tgt_h["inputTypes"], ["Data"])
            tgt_field = tgt_h["fieldName"]
            tgt_tpl = tgt_node["data"]["node"]["template"]
            self.assertIn(tgt_field, tgt_tpl)
            self.assertIn(tgt_field, tgt_node["data"]["node"]["field_order"])
            self.assertEqual(tgt_tpl[tgt_field]["type"], "other")
            self.assertEqual(tgt_tpl[tgt_field]["_input_type"], "HandleInput")
            self.assertEqual(tgt_tpl[tgt_field]["input_types"], ["Data"])
            self.assertIs(tgt_tpl[tgt_field]["list"], False)
            self.assertEqual(tgt_tpl[tgt_field]["value"], "")

    def test_zero_node_overlaps_and_min_640px_spacing(self) -> None:
        nodes = self.flow["data"]["nodes"]
        node_w, node_h = 420, 560
        for idx in range(len(nodes) - 1):
            dx = int(nodes[idx + 1]["position"]["x"]) - int(nodes[idx]["position"]["x"])
            self.assertGreaterEqual(dx, 640, f"Spacing < 640px between {nodes[idx]['id']} and {nodes[idx + 1]['id']}")

        for i in range(len(nodes)):
            ax, ay = int(nodes[i]["position"]["x"]), int(nodes[i]["position"]["y"])
            for j in range(i + 1, len(nodes)):
                bx, by = int(nodes[j]["position"]["x"]), int(nodes[j]["position"]["y"])
                overlap_x = ax < bx + node_w and bx < ax + node_w
                overlap_y = ay < by + node_h and by < ay + node_h
                self.assertFalse(
                    overlap_x and overlap_y,
                    f"Bounding box overlap between {nodes[i]['id']} and {nodes[j]['id']}",
                )

    def test_python_ast_compilation_and_declared_methods(self) -> None:
        for node in self.flow["data"]["nodes"]:
            nid = node["id"]
            node_type = node["data"]["type"]
            code = node["data"]["node"]["template"]["code"]["value"]
            tree = ast.parse(code, filename=f"{nid}.py")
            compile(tree, f"{nid}.py", "exec")

            class_defs = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
            self.assertIn(node_type, class_defs, f"{nid} missing class {node_type}")
            method_names = {
                item.name
                for item in class_defs[node_type].body
                if isinstance(item, ast.FunctionDef)
            }
            for out in node["data"]["node"]["outputs"]:
                self.assertIn(
                    out["method"],
                    method_names,
                    f"{nid}.{node_type} missing output method {out['method']!r}",
                )

    def test_zero_forbidden_literals_and_industry_bias(self) -> None:
        dumped = json.dumps(self.flow, ensure_ascii=False)
        self.assertIsNone(exporter.FORBIDDEN_LITERAL_RE.search(dumped))
        self.assertIsNone(exporter.FORBIDDEN_INDUSTRY_BIAS_RE.search(dumped))
        self.assertIsNone(exporter.FORBIDDEN_MODEL_LITERAL_RE.search(dumped))
        self.assertIsNone(exporter.FORBIDDEN_STRICT_RE.search(dumped))
        self.assertEqual(exporter._find_forbidden_keys(self.flow), [])

    def test_validator_rejects_negative_mutations(self) -> None:
        bad_spacing = copy.deepcopy(self.flow)
        bad_spacing["data"]["nodes"][1]["position"]["x"] = 300
        with self.assertRaisesRegex(ValueError, "Horizontal spacing"):
            exporter.validate_flow(bad_spacing)

        bad_bias = copy.deepcopy(self.flow)
        bad_bias["description"] += " emergency roof repair"
        with self.assertRaisesRegex(ValueError, "FORBIDDEN_INDUSTRY_BIAS_RE"):
            exporter.validate_flow(bad_bias)

        bad_url = copy.deepcopy(self.flow)
        bad_url["data"]["nodes"][1]["data"]["node"]["template"]["runner_url"]["value"] = "http://127.0.0.1:8088"
        with self.assertRaisesRegex(ValueError, "FORBIDDEN_LITERAL_RE"):
            exporter.validate_flow(bad_url)

    def test_deterministic_dry_run_end_to_end_diverse_subjects(self) -> None:
        scenarios = [
            {
                "keyword": "distributed consensus algorithms",
                "location": "United Kingdom",
                "site_base_url": "https://engineering.example.org",
                "overall_site_description": "Systems engineering journal publishing peer-reviewed architecture guides.",
                "content_type_profile": "technical_deep_dive",
                "page_topics_and_outcome": "Compare Raft and Paxos quorum tradeoffs for multi-region databases.",
            },
            {
                "keyword": "cold brew coffee extraction ratios",
                "location": "Global",
                "site_base_url": "https://roastery.example.org",
                "overall_site_description": "Specialty coffee research site sharing repeatable brewing experiments.",
                "content_type_profile": "informational_blog",
                "page_topics_and_outcome": "Grind size, immersion timing, and concentration dilution tables.",
            },
        ]

        for sc in scenarios:
            instances, saved = self._instantiate_nodes(self.flow)
            try:
                b = instances["Brief_Input"]
                b.keyword = sc["keyword"]
                b.location = sc["location"]
                b.site_base_url = sc["site_base_url"]
                b.overall_site_description = sc["overall_site_description"]
                b.content_type_profile = sc["content_type_profile"]
                b.page_topics_and_outcome = sc["page_topics_and_outcome"]
                b.dry_run = True
                brief_out = b.build_brief()
                self.assertEqual(brief_out.data["keyword"], sc["keyword"])
                self.assertTrue(brief_out.data["dry_run"])

                a1 = instances["A1_Brief_Normalizer"]
                a1.brief_in = brief_out
                norm_out = a1.normalize_brief()
                self.assertEqual(norm_out.data["execution_mode"], "deterministic_dry_run")
                self.assertEqual(norm_out.data["normalized_row"]["keyword"], sc["keyword"])

                a2 = instances["A2_Waterfall_7Stage_Runner"]
                a2.normalized_brief_in = norm_out
                art_out = a2.run_waterfall_7stage()
                self.assertEqual(art_out.data["completed_stages"], [1, 2, 3, 4, 5, 6, 7])
                self.assertIn(sc["keyword"], art_out.data["deliverables"]["masterpiece_article_markdown"].lower())
                self.assertIn("<script type=\"application/ld+json\">", art_out.data["deliverables"]["masterpiece_page_ssr_html"])

                a3 = instances["A3_Prose_And_SEO_Audit"]
                a3.article_package_in = art_out
                aud_out = a3.audit_article()
                self.assertTrue(aud_out.data["audits"]["audit_passed"])
                self.assertGreaterEqual(aud_out.data["audits"]["seo_score"], 90.0)
                self.assertGreaterEqual(aud_out.data["audits"]["prose_score"], 85.0)

                a4 = instances["A4_PrePublish_Gate_And_CMS_Pack"]
                a4.audited_article_in = aud_out
                cms_out = a4.compile_gate_and_cms_pack()
                gate = cms_out.data["pre_publish_gate"]
                self.assertEqual(gate["publish_status"], "AWAITING_HUMAN_REVIEW")
                self.assertRegex(gate["content_sha256"], r"^[0-9a-f]{64}$")
                cms_pack = cms_out.data["cms_import_pack"]
                self.assertTrue(cms_pack["draft_safe"])
                self.assertEqual(
                    cms_pack["targets"],
                    ["wordpress_rest_v2", "webflow_cms_v2", "shopify_os2", "nextjs_app_router"],
                )

                out_node = instances["Article_Output"]
                out_node.cms_release_pack_in = cms_out
                final_out = out_node.emit_article_output()
                self.assertEqual(final_out.data["status"], "ok")
                self.assertEqual(final_out.data["brief"]["keyword"], sc["keyword"])
                self.assertEqual(final_out.data["summary"]["cms_target_count"], 4)
                self.assertTrue(final_out.data["summary"]["audit_passed"])
                self.assertGreater(final_out.data["summary"]["word_count"], 80)
            finally:
                self._restore_modules(saved)

    def test_runner_url_resolution_and_live_mocked_execution(self) -> None:
        instances, saved = self._instantiate_nodes(self.flow)
        env_keys = ("WATERFALL_RUNNER_URL", "SEO_WATERFALL_V2_URL", "WATERFALL_RUNNER_HOST", "WATERFALL_RUNNER_PORT")
        saved_env = {k: os.environ.get(k) for k in env_keys}
        try:
            for k in env_keys:
                os.environ.pop(k, None)

            a1 = instances["A1_Brief_Normalizer"]
            self.assertEqual(a1._resolve_runner_url(), "http://127.0.0.1:8088")

            os.environ["WATERFALL_RUNNER_URL"] = "http://127.0.0.1:9099/"
            self.assertEqual(a1._resolve_runner_url(), "http://127.0.0.1:9099")

            # Test dry_run=True + call_runner_in_dry_run=True offline fallback on URLError
            b = instances["Brief_Input"]
            b.keyword = "renewable grid storage"
            b.dry_run = True
            brief_out = b.build_brief()

            a1.brief_in = brief_out
            a1.call_runner_in_dry_run = True
            with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("connection refused")):
                fallback_out = a1.normalize_brief()
            self.assertEqual(fallback_out.data["execution_mode"], "deterministic_dry_run")
            self.assertIn("runner_unreachable", fallback_out.data["fallback_reason"])

            # Test live runner (dry_run=False) across A1 -> A2 -> A3 -> A4 -> Article_Output
            called_paths: list[str] = []

            def _fake_urlopen(req: Any, timeout: float = 60) -> _FakeHttpResponse:
                called_paths.append(req.full_url)
                if req.full_url.endswith("/v2/parse-excel-intake"):
                    return _FakeHttpResponse({
                        "status": "ok",
                        "rows": [{
                            "content_type": "informational_blog",
                            "keyword": "renewable grid storage",
                            "location": "Global",
                            "site_description": "Energy systems analysis.",
                            "topic": "Battery duration tradeoffs",
                        }],
                    })
                if req.full_url.endswith("/v2/generate-masterpiece"):
                    return _FakeHttpResponse({
                        "status": "ok",
                        "masterpiece_score": {"composite_score": 92.0, "tier": "MASTERPIECE"},
                        "deliverables": {
                            "masterpiece_article_markdown": "# Renewable Grid Storage\n\nDetailed analysis of renewable grid storage systems.",
                            "masterpiece_page_ssr_html": "<!DOCTYPE html><html><head><title>Renewable Grid Storage</title></head><body><h1>Renewable Grid Storage</h1></body></html>",
                            "entity_schema_json_ld": {"@graph": [{"@type": "Article"}]},
                        },
                        "pipeline_result": {"status": "PASSED", "fields": {"L1-001": "renewable grid storage"}},
                    })
                if req.full_url.endswith("/v2/audit-html-seo"):
                    return _FakeHttpResponse({"status": "ok", "audit": {"score": 94.0}})
                if req.full_url.endswith("/v2/audit-prose-quality"):
                    return _FakeHttpResponse({"status": "ok", "audit": {"score": 91.0}})
                if req.full_url.endswith("/v2/pre-publish-gate"):
                    return _FakeHttpResponse({
                        "status": "ok",
                        "gate": {"publish_status": "AWAITING_HUMAN_REVIEW", "passed_technical_checks": True},
                    })
                if req.full_url.endswith("/v2/compile-cms-pack"):
                    return _FakeHttpResponse({
                        "status": "ok",
                        "cms_import_pack": {"targets": ["wordpress_rest_v2"], "draft_safe": True, "payloads": {"wordpress_rest_v2": {"status": "draft"}}},
                    })
                raise AssertionError(f"Unexpected URL: {req.full_url}")

            b.dry_run = False
            live_brief = b.build_brief()
            for nid in ("A1_Brief_Normalizer", "A2_Waterfall_7Stage_Runner", "A3_Prose_And_SEO_Audit", "A4_PrePublish_Gate_And_CMS_Pack", "Article_Output"):
                instances[nid].dry_run = False

            with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                a1.brief_in = live_brief
                r1 = a1.normalize_brief()
                instances["A2_Waterfall_7Stage_Runner"].normalized_brief_in = r1
                r2 = instances["A2_Waterfall_7Stage_Runner"].run_waterfall_7stage()
                instances["A3_Prose_And_SEO_Audit"].article_package_in = r2
                r3 = instances["A3_Prose_And_SEO_Audit"].audit_article()
                instances["A4_PrePublish_Gate_And_CMS_Pack"].audited_article_in = r3
                r4 = instances["A4_PrePublish_Gate_And_CMS_Pack"].compile_gate_and_cms_pack()
                instances["Article_Output"].cms_release_pack_in = r4
                r5 = instances["Article_Output"].emit_article_output()

            self.assertEqual(r5.data["execution_mode"], "live_runner")
            self.assertTrue(r5.data["summary"]["audit_passed"])
            self.assertEqual(len(called_paths), 6)
            self.assertTrue(all(p.startswith("http://127.0.0.1:9099/v2/") for p in called_paths))
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            self._restore_modules(saved)


class TestLocalLangflowArticleGraphExecutor(unittest.TestCase):
    """Wave 2 tests for scripts/run_local_langflow_article_graph.py."""

    def test_topological_sort_order_and_cycle_rejection(self) -> None:
        flow = graph_runner.load_flow_json(FLOW_JSON_PATH)
        order = graph_runner.topological_sort_flow(flow)
        self.assertEqual(
            order,
            [
                "Brief_Input",
                "A1_Brief_Normalizer",
                "A2_Waterfall_7Stage_Runner",
                "A3_Prose_And_SEO_Audit",
                "A4_PrePublish_Gate_And_CMS_Pack",
                "Article_Output",
            ],
        )

        cyclic = copy.deepcopy(flow)
        cyclic["data"]["edges"].append(
            {
                "id": "edge-cycle",
                "source": "Article_Output",
                "target": "Brief_Input",
            }
        )
        with self.assertRaisesRegex(ValueError, "Cycle detected"):
            graph_runner.topological_sort_flow(cyclic)

    def test_execute_article_graph_dry_run_and_bundle_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "article_bundle"
            report = graph_runner.execute_article_graph(
                flow_path=FLOW_JSON_PATH,
                keyword="zero-downtime database migrations",
                location="United Kingdom",
                site_base_url="https://platform.example.org",
                overall_site_description="Cloud reliability engineering handbook.",
                content_type_profile="technical_deep_dive",
                dry_run=True,
                output_dir=out_dir,
                verbose=False,
            )
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["node_count"], 6)
            self.assertEqual(len(report["node_timings"]), 6)
            self.assertTrue(all(t["status"] == "OK" and t["elapsed_ms"] >= 0.0 for t in report["node_timings"]))
            self.assertEqual(
                [t["node_id"] for t in report["node_timings"]],
                [
                    "Brief_Input",
                    "A1_Brief_Normalizer",
                    "A2_Waterfall_7Stage_Runner",
                    "A3_Prose_And_SEO_Audit",
                    "A4_PrePublish_Gate_And_CMS_Pack",
                    "Article_Output",
                ],
            )

            expected_files = [
                "article.md",
                "article.html",
                "schema_graph.json",
                "cms_import_pack.json",
                "pre_publish_gate.json",
                "final_article_bundle.json",
                "execution_report.json",
            ]
            for fname in expected_files:
                fpath = out_dir / fname
                self.assertTrue(fpath.exists(), f"Missing output bundle file: {fname}")
                self.assertGreater(fpath.stat().st_size, 0, f"Empty output bundle file: {fname}")

            md_text = (out_dir / "article.md").read_text(encoding="utf-8")
            html_text = (out_dir / "article.html").read_text(encoding="utf-8")
            self.assertIn("zero-downtime database migrations", md_text.lower())
            self.assertIn("<html", html_text.lower())
            gate = json.loads((out_dir / "pre_publish_gate.json").read_text(encoding="utf-8"))
            self.assertEqual(gate["publish_status"], "AWAITING_HUMAN_REVIEW")
            exec_rep = json.loads((out_dir / "execution_report.json").read_text(encoding="utf-8"))
            self.assertEqual(len(exec_rep["node_timings"]), 6)

    def test_execute_article_graph_live_runner_url_mocked(self) -> None:
        called_urls: list[str] = []

        def _fake_urlopen(req: Any, timeout: float = 60) -> _FakeHttpResponse:
            called_urls.append(req.full_url)
            if req.full_url.endswith("/v2/parse-excel-intake"):
                return _FakeHttpResponse({
                    "status": "ok",
                    "rows": [{
                        "content_type": "informational_blog",
                        "keyword": "acoustic room treatment basics",
                        "location": "Global",
                        "site_description": "Audio engineering reference.",
                    }],
                })
            if req.full_url.endswith("/v2/generate-masterpiece"):
                return _FakeHttpResponse({
                    "status": "ok",
                    "masterpiece_score": {"composite_score": 91.5, "tier": "MASTERPIECE"},
                    "deliverables": {
                        "masterpiece_article_markdown": "# Acoustic Room Treatment Basics\n\nPractical absorption and diffusion guide.",
                        "masterpiece_page_ssr_html": "<!DOCTYPE html><html><head><title>Acoustic Room Treatment Basics</title></head><body><h1>Acoustic Room Treatment Basics</h1></body></html>",
                        "entity_schema_json_ld": {"@graph": [{"@type": "Article"}]},
                    },
                    "pipeline_result": {"status": "PASSED", "fields": {"L1-001": "acoustic room treatment basics"}},
                })
            if req.full_url.endswith("/v2/audit-html-seo"):
                return _FakeHttpResponse({"status": "ok", "audit": {"score": 95.0}})
            if req.full_url.endswith("/v2/audit-prose-quality"):
                return _FakeHttpResponse({"status": "ok", "audit": {"score": 90.0}})
            if req.full_url.endswith("/v2/pre-publish-gate"):
                return _FakeHttpResponse({
                    "status": "ok",
                    "gate": {"publish_status": "AWAITING_HUMAN_REVIEW", "passed_technical_checks": True},
                })
            if req.full_url.endswith("/v2/compile-cms-pack"):
                return _FakeHttpResponse({
                    "status": "ok",
                    "cms_import_pack": {
                        "targets": ["wordpress_rest_v2", "nextjs_app_router"],
                        "draft_safe": True,
                        "payloads": {"wordpress_rest_v2": {"status": "draft"}, "nextjs_app_router": {"status": "draft"}},
                    },
                })
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            report = graph_runner.execute_article_graph(
                flow_path=FLOW_JSON_PATH,
                keyword="acoustic room treatment basics",
                location="Global",
                dry_run=False,
                runner_url="http://127.0.0.1:8088",
                verbose=False,
            )

        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["final_output"]["execution_mode"], "live_runner")
        self.assertEqual(len(called_urls), 6)
        self.assertTrue(all(u.startswith("http://127.0.0.1:8088/v2/") for u in called_urls))

    def test_cli_main_dry_run_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "cli_out"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = graph_runner.main([
                    "--dry-run",
                    "--keyword",
                    "solar microinverter sizing",
                    "--location",
                    "Global",
                    "--content-type",
                    "informational_blog",
                    "--output-dir",
                    str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["status"], "ok")
            self.assertEqual(len(parsed["node_timings"]), 6)
            self.assertEqual(len(parsed["written_files"]), 7)
            self.assertTrue((out_dir / "execution_report.json").exists())


if __name__ == "__main__":
    unittest.main()

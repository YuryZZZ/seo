#!/usr/bin/env python3
"""Wave 1+2 End-to-End Local PC Integration Gatekeeper Suite (`w5-qa-gate`).

Verifies the 100% local PC Enterprise Waterfall v2 stack (zero GCP/gcloud spend):
  a) Local HTTP Server (`scripts/run_local_waterfall_server.py`) on ephemeral port 0:
     - GET /health (200, LocalStateStore, 60 active fields)
     - GET /v2/studio (200 HTML containing Studio UI from local_studio_ui)
     - GET /v2/column-wiring-audit (200, audit_passed=True, 60 active columns)
     - POST /v2/generate-masterpiece (dry_run=True, 200, local deliverables persisted)
  b) Langflow v2 Article Masterpiece Flow (`data/imports/enterprise_v2/langflow_v2_article_masterpiece_flow.json`):
     - All 6 nodes & 5 edges forming a valid connected DAG
     - Python AST parsing & compilation of every component template + output method checks
     - End-to-end deterministic dry_run=True execution across all 6 nodes
  c) Local CLI Article Generator (`scripts/local_generate_article.py --dry-run`):
     - Subprocess execution into a temporary directory
     - All 7 deliverable files verified: article.html, article.md, seo_head.json,
       schema_graph.json, deliverable_bundle.json, audit_and_score.json, summary.json
"""

from __future__ import annotations

import ast
import copy
import json
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
FLOW_JSON_PATH = (
    APP_ROOT
    / "data"
    / "imports"
    / "enterprise_v2"
    / "langflow_v2_article_masterpiece_flow.json"
)
CLI_SCRIPT_PATH = SCRIPTS_DIR / "local_generate_article.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_local_waterfall_server import create_local_server  # noqa: E402


EXPECTED_DELIVERABLE_FILES: tuple[str, ...] = (
    "article.html",
    "article.md",
    "seo_head.json",
    "schema_graph.json",
    "deliverable_bundle.json",
    "audit_and_score.json",
    "summary.json",
)

EXPECTED_FLOW_NODE_IDS: tuple[str, ...] = (
    "Brief_Input",
    "A1_Brief_Normalizer",
    "A2_Waterfall_7Stage_Runner",
    "A3_Prose_And_SEO_Audit",
    "A4_PrePublish_Gate_And_CMS_Pack",
    "Article_Output",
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


class TestLocalServerE2E(unittest.TestCase):
    """Pillar (a): Live localhost HTTP server on ephemeral port 0."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="wf2_e2e_server_")
        cls.httpd, cls.store, cls.server_mod = create_local_server(
            host="127.0.0.1",
            port=0,
            state_dir=cls._tmp.name,
            quiet=True,
        )
        cls.port = cls.httpd.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._thread.join(timeout=5)
        cls._tmp.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 120.0,
    ) -> tuple[int, dict[str, str], bytes]:
        url = f"{self.base_url}{path}"
        req_headers = dict(headers or {})
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()

    def test_health_endpoint(self) -> None:
        code, _hdrs, raw = self._request("GET", "/health")
        self.assertEqual(code, 200)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body.get("status"), "ok")
        self.assertEqual(body.get("runtime_mode"), "local")
        self.assertEqual(body.get("state_store"), "LocalStateStore")
        self.assertEqual(body.get("active_fields"), 60)

    def test_studio_ui_endpoint_serves_local_studio(self) -> None:
        code, hdrs, raw = self._request("GET", "/v2/studio")
        self.assertEqual(code, 200)
        self.assertIn("text/html", hdrs.get("content-type", ""))
        html_text = raw.decode("utf-8")
        self.assertIn("<!DOCTYPE html>", html_text)
        self.assertIn("/v2/generate-masterpiece", html_text)
        self.assertIn("Studio", html_text)
        # Wave 2-5 upgraded Studio UI v2.4.0 markers
        self.assertIn("provider_status_bar", html_text)
        self.assertIn("/v2/local-providers", html_text)
        self.assertIn("/v2/run-excel-batch", html_text)
        self.assertIn("/v2/published-artifacts", html_text)
        self.assertIn("/v2/approve-human-review", html_text)
        self.assertIn("article_metrics_strip", html_text)
        self.assertIn("spec_explorer_drawer", html_text)
        self.assertIn("panel_graphs", html_text)
        self.assertIn("local_config_badge", html_text)
        self.assertIn("cms_release_pack_card", html_text)
        self.assertIn("ev.ctrlKey", html_text)
        self.assertIn("aria-label", html_text)
        import local_studio_ui  # noqa: PLC0415
        self.assertEqual(getattr(local_studio_ui, "STUDIO_VERSION", ""), "2.4.0")

        # Also verify via JSON metadata mode that the real local_studio_ui module is active
        jcode, _jhdrs, jraw = self._request("GET", "/v2/studio?format=json")
        self.assertEqual(jcode, 200)
        jbody = json.loads(jraw.decode("utf-8"))
        self.assertEqual(jbody.get("status"), "ok")
        self.assertEqual(jbody.get("source"), "local_studio_ui")

    def test_column_wiring_audit_60_active_columns(self) -> None:
        code, _hdrs, raw = self._request("GET", "/v2/column-wiring-audit?include_columns=false")
        self.assertEqual(code, 200)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body.get("status"), "ok")
        self.assertTrue(body.get("audit_passed"))
        self.assertEqual(body.get("total_active_columns"), 60)

    def test_local_providers_endpoint_read_only_wave2(self) -> None:
        code, _hdrs, raw = self._request("GET", "/v2/local-providers")
        self.assertEqual(code, 200)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body.get("status"), "ok")
        self.assertTrue(body.get("read_only"))
        providers = body.get("providers")
        self.assertIsInstance(providers, (list, dict))
        self.assertGreaterEqual(len(providers), 9)

        pcode, _phdrs, _praw = self._request("POST", "/v2/local-providers", payload={})
        self.assertEqual(pcode, 405)

    def test_local_config_and_local_graphs_http_endpoints_wave5(self) -> None:
        # 1. GET /v2/local-config (read-only, redacted, 405 on POST)
        ccode, _chdrs, craw = self._request("GET", "/v2/local-config")
        self.assertEqual(ccode, 200, f"GET /v2/local-config failed: {craw[:300]!r}")
        cfg = json.loads(craw.decode("utf-8"))
        self.assertTrue(cfg.get("read_only"))
        self.assertTrue(cfg.get("redacted"))
        self.assertIn("secrets", cfg)
        pcode, _phdrs, _praw = self._request("POST", "/v2/local-config", payload={})
        self.assertEqual(pcode, 405)

        # 2. GET /v2/local-graphs
        gcode, _ghdrs, graw = self._request("GET", "/v2/local-graphs")
        self.assertEqual(gcode, 200, f"GET /v2/local-graphs failed: {graw[:300]!r}")
        graphs = json.loads(graw.decode("utf-8"))
        self.assertTrue(graphs.get("all_ready"))
        g_serialized = json.dumps(graphs)
        self.assertIn("article_masterpiece", g_serialized)
        self.assertIn("five_model_council", g_serialized)

        # 3. POST /v2/local-graphs/run-article (dry_run=True)
        acode, _ahdrs, araw = self._request(
            "POST",
            "/v2/local-graphs/run-article",
            payload={
                "keyword": "microgrid inverter synchronization",
                "location": "United Kingdom",
                "site_base_url": "https://grid-controls.example.org",
                "content_type_profile": "technical_deep_dive",
                "dry_run": True,
            },
        )
        self.assertEqual(acode, 200, f"POST /v2/local-graphs/run-article failed: {araw[:400]!r}")
        art_resp = json.loads(araw.decode("utf-8"))
        self.assertEqual(art_resp.get("status"), "ok")
        self.assertEqual(len(art_resp.get("node_timings", [])), 6)
        self.assertIsInstance(art_resp.get("final_output"), dict)

        # 4. POST /v2/local-graphs/run-council (field_id=L2-101, dry_run=True)
        kcode, _khdrs, kraw = self._request(
            "POST",
            "/v2/local-graphs/run-council",
            payload={"field_id": "L2-101", "dry_run": True},
        )
        self.assertEqual(kcode, 200, f"POST /v2/local-graphs/run-council failed: {kraw[:400]!r}")
        council_resp = json.loads(kraw.decode("utf-8"))
        self.assertEqual(council_resp.get("status"), "ok")
        self.assertGreaterEqual(len(council_resp.get("node_timings", [])), 10)
        verdict = council_resp.get("promotion_verdict") or {}
        self.assertTrue(verdict.get("promoted"))

    def test_generate_masterpiece_dry_run_persists_local_artifacts(self) -> None:
        job_id = "e2e-qa-gate-dryrun-01"
        payload = {
            "job_id": job_id,
            "content_type": "informational_blog",
            "keyword": "modular heat pump sizing guide",
            "location": "United Kingdom",
            "site_base_url": "https://thermal-engineering.example.org",
            "site_description": "Independent building physics publication for HVAC engineers.",
            "dry_run": True,
            "defer_media": True,
        }
        code, _hdrs, raw = self._request("POST", "/v2/generate-masterpiece", payload=payload)
        self.assertEqual(code, 200, f"Unexpected status {code}: {raw[:400]!r}")
        body = json.loads(raw.decode("utf-8"))
        self.assertIn(body.get("status"), ("ok", "PASS"))
        self.assertIsInstance(body.get("deliverables"), dict)
        self.assertIn("masterpiece_page_ssr_html", body["deliverables"])
        self.assertIn("masterpiece_page_md", body["deliverables"])
        self.assertIsInstance(body.get("local_output"), dict)

        # Verify local artifact listing reflects the persisted output
        lcode, _lhdrs, lraw = self._request("GET", "/v2/published-artifacts")
        self.assertEqual(lcode, 200)
        listing = json.loads(lraw.decode("utf-8"))
        serialized_listing = json.dumps(listing)
        self.assertIn(job_id, serialized_listing)


class TestLangflowArticleFlowE2E(unittest.TestCase):
    """Pillar (b): Langflow v2 Article Masterpiece flow JSON topology, AST & dry-run."""

    @classmethod
    def setUpClass(cls) -> None:
        if not FLOW_JSON_PATH.exists():
            raise FileNotFoundError(f"Flow JSON missing: {FLOW_JSON_PATH}")
        cls.flow = json.loads(FLOW_JSON_PATH.read_text(encoding="utf-8"))

    def test_six_nodes_five_edges_connected_dag(self) -> None:
        nodes = self.flow["data"]["nodes"]
        edges = self.flow["data"]["edges"]
        self.assertEqual(len(nodes), 6)
        self.assertEqual(len(edges), 5)

        node_ids = [n["id"] for n in nodes]
        self.assertEqual(tuple(node_ids), EXPECTED_FLOW_NODE_IDS)

        edge_pairs = [(e["source"], e["target"]) for e in edges]
        expected_pairs = list(zip(EXPECTED_FLOW_NODE_IDS[:-1], EXPECTED_FLOW_NODE_IDS[1:]))
        self.assertEqual(edge_pairs, expected_pairs)

    def test_all_node_templates_compile_cleanly_via_ast(self) -> None:
        for node in self.flow["data"]["nodes"]:
            nid = node["id"]
            node_type = node["data"]["type"]
            code = node["data"]["node"]["template"]["code"]["value"]
            tree = ast.parse(code, filename=f"{nid}.py")
            compile(tree, f"{nid}.py", "exec")

            class_defs = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
            self.assertIn(node_type, class_defs, f"{nid} missing class {node_type}")
            methods = {
                item.name
                for item in class_defs[node_type].body
                if isinstance(item, ast.FunctionDef)
            }
            for out in node["data"]["node"]["outputs"]:
                self.assertIn(
                    out["method"],
                    methods,
                    f"{nid}.{node_type} missing output method {out['method']!r}",
                )

    def test_dry_run_end_to_end_execution_all_six_nodes(self) -> None:
        stubs = _make_langflow_stubs()
        saved = {k: sys.modules.get(k) for k in stubs}
        sys.modules.update(stubs)
        try:
            instances: dict[str, Any] = {}
            for node in self.flow["data"]["nodes"]:
                nid = node["id"]
                template = node["data"]["node"]["template"]
                ns: dict[str, Any] = {}
                exec(compile(template["code"]["value"], f"<{nid}>", "exec"), ns)  # noqa: S102
                inst = ns[node["data"]["type"]]()
                for k, v in template.items():
                    if k != "code" and isinstance(v, dict) and "value" in v:
                        setattr(inst, k, copy.deepcopy(v["value"]))
                instances[nid] = inst

            b = instances["Brief_Input"]
            b.keyword = "solid state battery thermal management"
            b.location = "Global"
            b.site_base_url = "https://energy-storage.example.org"
            b.overall_site_description = "Battery engineering research portal."
            b.content_type_profile = "technical_deep_dive"
            b.page_topics_and_outcome = "Compare liquid cooling vs phase-change packs."
            b.dry_run = True
            brief_out = b.build_brief()
            self.assertEqual(brief_out.data["keyword"], "solid state battery thermal management")
            self.assertTrue(brief_out.data["dry_run"])

            a1 = instances["A1_Brief_Normalizer"]
            a1.brief_in = brief_out
            norm_out = a1.normalize_brief()
            self.assertEqual(norm_out.data["execution_mode"], "deterministic_dry_run")

            a2 = instances["A2_Waterfall_7Stage_Runner"]
            a2.normalized_brief_in = norm_out
            art_out = a2.run_waterfall_7stage()
            self.assertEqual(art_out.data["completed_stages"], [1, 2, 3, 4, 5, 6, 7])
            self.assertIn(
                "solid state battery thermal management",
                art_out.data["deliverables"]["masterpiece_article_markdown"].lower(),
            )
            self.assertIn(
                '<script type="application/ld+json">',
                art_out.data["deliverables"]["masterpiece_page_ssr_html"],
            )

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
        finally:
            for k, orig in saved.items():
                if orig is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = orig

    def test_local_langflow_graph_executor_dry_run_wave2(self) -> None:
        graph_runner = SCRIPTS_DIR / "run_local_langflow_article_graph.py"
        self.assertTrue(graph_runner.exists(), f"Missing Wave 2 graph runner: {graph_runner}")
        with tempfile.TemporaryDirectory(prefix="wf2_e2e_graph_") as tmp_dir:
            out_dir = Path(tmp_dir) / "graph_bundle"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(graph_runner),
                    "--keyword",
                    "ceramic membrane water desalination",
                    "--location",
                    "Global",
                    "--site-base-url",
                    "https://membranes.example.org",
                    "--dry-run",
                    "--json",
                    "--output-dir",
                    str(out_dir),
                ],
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Graph runner failed (rc={proc.returncode}).\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            report = json.loads(proc.stdout)
            self.assertEqual(report.get("status"), "ok")
            self.assertEqual(tuple(report.get("execution_order", [])), EXPECTED_FLOW_NODE_IDS)
            for fname in (
                "article.md",
                "article.html",
                "schema_graph.json",
                "cms_import_pack.json",
                "pre_publish_gate.json",
                "final_article_bundle.json",
                "execution_report.json",
            ):
                fpath = out_dir / fname
                self.assertTrue(fpath.exists(), f"Missing graph bundle file: {fpath}")
                self.assertGreater(fpath.stat().st_size, 0, f"Empty graph bundle file: {fpath}")

    def test_run_local_all_graphs_smoke_wave5(self) -> None:
        smoke_graphs = SCRIPTS_DIR / "run_local_all_graphs_smoke.py"
        self.assertTrue(smoke_graphs.exists(), f"Missing Wave 5 all-graphs smoke script: {smoke_graphs}")
        with tempfile.TemporaryDirectory(prefix="wf2_e2e_all_graphs_") as tmp_dir:
            out_dir = Path(tmp_dir) / "graphs_smoke"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(smoke_graphs),
                    "--json",
                    "--output-dir",
                    str(out_dir),
                ],
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"All-graphs smoke failed (rc={proc.returncode}).\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            report = json.loads(proc.stdout)
            self.assertTrue(report.get("all_passed"))
            self.assertEqual(report.get("status"), "PASS")
            self.assertTrue((out_dir / "graphs_smoke_report.json").exists())


class TestLocalCliDryRunE2E(unittest.TestCase):
    """Pillar (c): Subprocess CLI execution verifying all 7 deliverable files."""

    def test_cli_dry_run_produces_all_seven_deliverables(self) -> None:
        self.assertTrue(CLI_SCRIPT_PATH.exists(), f"Missing CLI script: {CLI_SCRIPT_PATH}")
        with tempfile.TemporaryDirectory(prefix="wf2_e2e_cli_") as tmp_dir:
            out_dir = Path(tmp_dir) / "article_out"
            cmd = [
                sys.executable,
                str(CLI_SCRIPT_PATH),
                "--keyword",
                "precision hydroponics nutrient automation",
                "--location",
                "United Kingdom",
                "--site-base-url",
                "https://hydroponics-lab.agritech.io",
                "--site-description",
                "Controlled-environment agriculture research journal.",
                "--topics-outcome",
                "EC and pH closed-loop dosing | Outcome: download dosing calculator",
                "--archetype",
                "informational_blog",
                "--output-dir",
                str(out_dir),
                "--dry-run",
            ]
            proc = subprocess.run(
                cmd,
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"CLI failed (rc={proc.returncode}).\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            stdout_summary = json.loads(proc.stdout)
            self.assertEqual(stdout_summary.get("status"), "PASS")
            self.assertTrue(stdout_summary.get("dry_run"))
            self.assertEqual(stdout_summary.get("mode"), "single")

            for fname in EXPECTED_DELIVERABLE_FILES:
                fpath = out_dir / fname
                self.assertTrue(fpath.exists(), f"Missing deliverable file: {fpath}")
                self.assertGreater(fpath.stat().st_size, 0, f"Empty deliverable file: {fpath}")

            # Validate content structure of each deliverable
            html_content = (out_dir / "article.html").read_text(encoding="utf-8")
            self.assertIn("<h1", html_content.lower())
            self.assertIn("application/ld+json", html_content)

            md_content = (out_dir / "article.md").read_text(encoding="utf-8")
            self.assertIn("#", md_content)

            seo_head = json.loads((out_dir / "seo_head.json").read_text(encoding="utf-8"))
            self.assertIn("title", seo_head)
            self.assertIn("head_tags_html", seo_head)
            self.assertRegex(seo_head.get("content_sha256", ""), r"^[0-9a-f]{64}$")

            schema_graph = json.loads((out_dir / "schema_graph.json").read_text(encoding="utf-8"))
            self.assertIsInstance(schema_graph, dict)
            self.assertIn("@graph", schema_graph)

            bundle = json.loads((out_dir / "deliverable_bundle.json").read_text(encoding="utf-8"))
            self.assertIn("cms_import_pack", bundle)
            self.assertIn("fields", bundle)
            self.assertGreaterEqual(bundle.get("fields_count", 0), 30)

            audit = json.loads((out_dir / "audit_and_score.json").read_text(encoding="utf-8"))
            self.assertIn("html_seo_audit", audit)
            self.assertIn("masterpiece_score", audit)

            summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary.get("status"), "PASS")
            self.assertEqual(len(summary.get("files", [])), 6)  # 6 files recorded before summary.json itself

            # Wave 3: Run local_cms_exporter.py on the generated article directory
            cms_exporter = SCRIPTS_DIR / "local_cms_exporter.py"
            self.assertTrue(cms_exporter.exists(), f"Missing Wave 3 CMS exporter: {cms_exporter}")
            release_dir = Path(tmp_dir) / "release_pack"
            exp_proc = subprocess.run(
                [
                    sys.executable,
                    str(cms_exporter),
                    "--input-dir",
                    str(out_dir),
                    "--output-dir",
                    str(release_dir),
                ],
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            self.assertEqual(
                exp_proc.returncode,
                0,
                f"CMS exporter failed (rc={exp_proc.returncode}).\nSTDOUT:\n{exp_proc.stdout}\nSTDERR:\n{exp_proc.stderr}",
            )
            manifest = json.loads(exp_proc.stdout)
            self.assertFalse(manifest.get("auto_publish", True))
            self.assertTrue(manifest.get("draft_safe_verified"))
            for rfname in (
                "wordpress_post.json",
                "webflow_item.json",
                "shopify_article.json",
                "nextjs_page.mdx",
                "sitemap.xml",
                "robots.txt",
                "llms.txt",
                "interlinking_graph.json",
                "release_manifest.json",
            ):
                rfpath = release_dir / rfname
                self.assertTrue(rfpath.exists(), f"Missing release pack file: {rfpath}")
                self.assertGreater(rfpath.stat().st_size, 0, f"Empty release pack file: {rfpath}")

    def test_local_quality_benchmark_four_archetypes_wave5(self) -> None:
        bench_script = SCRIPTS_DIR / "local_quality_benchmark.py"
        self.assertTrue(bench_script.exists(), f"Missing Wave 4 benchmark script: {bench_script}")
        with tempfile.TemporaryDirectory(prefix="wf2_e2e_bench_") as tmp_dir:
            out_dir = Path(tmp_dir) / "bench_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(bench_script),
                    "--dry-run",
                    "--output-dir",
                    str(out_dir),
                ],
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
                timeout=240,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Quality benchmark failed (rc={proc.returncode}).\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            scorecard = json.loads(proc.stdout)
            self.assertEqual(scorecard.get("status"), "PASS")
            self.assertEqual(scorecard.get("scenario_count"), 4)
            self.assertEqual(scorecard.get("passed_count"), 4)
            self.assertTrue(scorecard.get("zero_cross_contamination"))
            self.assertTrue(scorecard.get("all_draft_safe"))
            self.assertTrue((out_dir / "benchmark_scorecard.json").exists())
            self.assertTrue((out_dir / "benchmark_scorecard.md").exists())

    def test_local_smoke_demo_and_launch_pack_wave2(self) -> None:
        smoke_script = SCRIPTS_DIR / "local_smoke_demo.py"
        ps_launcher = APP_ROOT / "Start-WaterfallLocalStudio.ps1"
        quickstart_doc = APP_ROOT / "docs" / "LOCAL_PC_QUICKSTART.md"
        self.assertTrue(smoke_script.exists(), f"Missing Wave 2 smoke demo: {smoke_script}")
        self.assertTrue(ps_launcher.exists(), f"Missing Wave 2 PowerShell launcher: {ps_launcher}")
        self.assertTrue(quickstart_doc.exists(), f"Missing Wave 2 quickstart doc: {quickstart_doc}")

        with tempfile.TemporaryDirectory(prefix="wf2_e2e_smoke_") as tmp_dir:
            out_dir = Path(tmp_dir) / "smoke_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(smoke_script),
                    "--output-dir",
                    str(out_dir),
                ],
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
                timeout=240,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Smoke demo failed (rc={proc.returncode}).\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            summary = json.loads(proc.stdout)
            self.assertEqual(summary.get("status"), "PASS")
            self.assertEqual(summary.get("article_count"), 2)
            self.assertEqual(summary.get("passed_count"), 2)
            self.assertTrue(summary.get("distinct_content_hashes"))
            self.assertTrue((out_dir / "smoke_demo_summary.json").exists())


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Verification suite for scripts/local_graph_endpoints.py (/v2/local-graphs*)."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Unable to load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


graph_endpoints = _load_module(
    "local_graph_endpoints",
    SCRIPTS_DIR / "local_graph_endpoints.py",
)
all_graphs_smoke = _load_module(
    "run_local_all_graphs_smoke",
    SCRIPTS_DIR / "run_local_all_graphs_smoke.py",
)


class TestLocalGraphEndpoints(unittest.TestCase):
    def test_get_local_graphs_lists_both_flows_ready(self) -> None:
        code, resp = graph_endpoints.dispatch_local_graph_request("GET", "/v2/local-graphs")
        self.assertEqual(code, 200)
        self.assertEqual(resp["status"], "ok")
        self.assertTrue(resp["read_only"])
        self.assertTrue(resp["all_ready"])
        self.assertEqual(resp["graph_count"], 2)

        by_id = {g["graph_id"]: g for g in resp["graphs"]}
        self.assertIn("article_masterpiece", by_id)
        self.assertIn("five_model_council", by_id)

        art = by_id["article_masterpiece"]
        self.assertTrue(art["exists"])
        self.assertEqual(art["status"], "ready")
        self.assertEqual(art["node_count"], 6)
        self.assertEqual(art["edge_count"], 5)
        self.assertEqual(art["run_endpoint"], "/v2/local-graphs/run-article")

        ccl = by_id["five_model_council"]
        self.assertTrue(ccl["exists"])
        self.assertEqual(ccl["status"], "ready")
        self.assertEqual(ccl["node_count"], 10)
        self.assertEqual(ccl["edge_count"], 13)
        self.assertEqual(ccl["run_endpoint"], "/v2/local-graphs/run-council")

    def test_post_run_article_dry_run_returns_bundle_and_timings(self) -> None:
        code, resp = graph_endpoints.dispatch_local_graph_request(
            "POST",
            "/v2/local-graphs/run-article",
            {
                "keyword": "industrial telemetry observability",
                "location": "United Kingdom",
                "content_type_profile": "technical_deep_dive",
                "site_base_url": "https://telemetry.example.org",
                "dry_run": True,
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(resp["graph_id"], "article_masterpiece")
        self.assertEqual(resp["node_count"], 6)
        self.assertEqual(len(resp["node_timings"]), 6)
        self.assertTrue(all(t["status"] == "OK" and t["elapsed_ms"] >= 0.0 for t in resp["node_timings"]))
        final_out = resp["final_output"]
        self.assertEqual(final_out["brief"]["keyword"], "industrial telemetry observability")
        self.assertTrue(final_out["summary"]["audit_passed"])
        self.assertEqual(final_out["pre_publish_gate"]["publish_status"], "AWAITING_HUMAN_REVIEW")
        self.assertIn("industrial telemetry observability", final_out["deliverables"]["masterpiece_article_markdown"].lower())

    def test_post_run_council_dry_run_returns_verdict_and_timings(self) -> None:
        code, resp = graph_endpoints.dispatch_local_graph_request(
            "POST",
            "/v2/local-graphs/run-council",
            {"field_id": "L2-101", "dry_run": True},
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(resp["graph_id"], "five_model_council")
        self.assertEqual(resp["field_id"], "L2-101")
        self.assertEqual(resp["node_count"], 10)
        self.assertEqual(len(resp["node_timings"]), 10)
        self.assertTrue(all(t["status"] == "OK" and t["elapsed_ms"] >= 0.0 for t in resp["node_timings"]))
        verdict = resp["promotion_verdict"]
        self.assertTrue(verdict["promoted"])
        self.assertGreaterEqual(verdict["selfcheck_score"], 0.9)
        self.assertEqual(verdict["promotion_label"], "production_candidate")

    def test_method_and_input_validation_errors(self) -> None:
        code, _ = graph_endpoints.dispatch_local_graph_request("POST", "/v2/local-graphs", {})
        self.assertEqual(code, 405)

        code, _ = graph_endpoints.dispatch_local_graph_request("GET", "/v2/local-graphs/run-article")
        self.assertEqual(code, 405)

        code, _ = graph_endpoints.dispatch_local_graph_request("GET", "/v2/local-graphs/run-council")
        self.assertEqual(code, 405)

        code, _ = graph_endpoints.dispatch_local_graph_request("GET", "/v2/local-graphs/nonexistent")
        self.assertEqual(code, 404)

        code, resp = graph_endpoints.dispatch_local_graph_request(
            "POST",
            "/v2/local-graphs/run-article",
            {"content_type_profile": "invalid_archetype"},
        )
        self.assertEqual(code, 400)
        self.assertIn("Unsupported content_type_profile", resp["error"])

        code, resp = graph_endpoints.dispatch_local_graph_request(
            "POST",
            "/v2/local-graphs/run-council",
            {"field_id": "BAD-ID"},
        )
        self.assertEqual(code, 400)
        self.assertIn("Invalid field_id", resp["error"])

    def test_run_local_all_graphs_smoke_cli_and_report_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "smoke"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = all_graphs_smoke.main([
                    "--keyword",
                    "edge telemetry compression",
                    "--output-dir",
                    str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            report_path = out_dir / "graphs_smoke_report.json"
            self.assertTrue(report_path.exists())
            parsed = json.loads(buf.getvalue())
            disk = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["status"], "PASS")
            self.assertTrue(parsed["all_passed"])
            self.assertEqual(parsed["failures"], [])
            self.assertEqual(disk["article_masterpiece"]["node_count"], 6)
            self.assertEqual(len(disk["article_masterpiece"]["node_timings"]), 6)
            self.assertIn("L1-000", disk["five_model_council"])
            self.assertIn("L2-101", disk["five_model_council"])
            for fid in ("L1-000", "L2-101"):
                self.assertTrue(disk["five_model_council"][fid]["passed"])
                self.assertEqual(disk["five_model_council"][fid]["node_count"], 10)
                self.assertTrue(disk["five_model_council"][fid]["promotion_verdict"]["promoted"])


if __name__ == "__main__":
    unittest.main()

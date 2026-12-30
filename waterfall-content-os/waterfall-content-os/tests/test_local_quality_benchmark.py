#!/usr/bin/env python3
"""
Unit + End-to-End tests for `scripts/local_quality_benchmark.py`.

Verifies the 4-archetype / 4-unrelated-domain local benchmark through
`local_generate_article` + `local_cms_exporter`, cross-contamination detection,
and `benchmark_scorecard.json` + `benchmark_scorecard.md` generation.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WATERFALL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"
BENCHMARK_SCRIPT = SCRIPTS_DIR / "local_quality_benchmark.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_quality_benchmark as bench  # noqa: E402


class TestLocalQualityBenchmark(unittest.TestCase):
    def test_scenario_matrix_covers_all_four_archetypes_and_unique_domains(self) -> None:
        archetypes = {s["archetype"] for s in bench.BENCHMARK_SCENARIOS}
        domains = {s["domain"] for s in bench.BENCHMARK_SCENARIOS}
        self.assertEqual(
            archetypes,
            {"informational_blog", "landing_page_sales", "main_service_page", "technical_deep_dive"},
        )
        self.assertEqual(len(domains), 4)

    def test_cross_contamination_detector_catches_injected_leak(self) -> None:
        clean = bench.check_cross_contamination(
            "Kubernetes FinOps chargeback on CloudLedger reduces idle spend.",
            scenario_id="01_informational_blog_finops",
        )
        self.assertEqual(clean, [])

        leaked = bench.check_cross_contamination(
            "Kubernetes FinOps chargeback plus sepsis procalcitonin assay.",
            scenario_id="01_informational_blog_finops",
        )
        self.assertEqual(len(leaked), 1)
        self.assertEqual(leaked[0]["source_domain"], "Healthcare Diagnostics")
        self.assertIn("sepsis", leaked[0]["leaked_terms"])

    def test_e2e_four_archetype_benchmark_cli_pass_and_scorecards(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_quality_bench_") as tmp:
            out_dir = Path(tmp) / "bench_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(BENCHMARK_SCRIPT),
                    "--output-dir",
                    str(out_dir),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=300,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Benchmark CLI failed (rc={proc.returncode}):\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}",
            )
            scorecard = json.loads(proc.stdout)
            self.assertEqual(scorecard["status"], "PASS")
            self.assertEqual(scorecard["scenario_count"], 4)
            self.assertEqual(scorecard["passed_count"], 4)
            self.assertEqual(scorecard["failed_count"], 0)
            self.assertTrue(scorecard["zero_cross_contamination"])
            self.assertTrue(scorecard["all_draft_safe"])
            self.assertTrue(scorecard["distinct_content_hashes"])
            self.assertGreaterEqual(scorecard["avg_seo_audit_score"], 80.0)

            json_file = out_dir / "benchmark_scorecard.json"
            md_file = out_dir / "benchmark_scorecard.md"
            self.assertTrue(json_file.is_file())
            self.assertTrue(md_file.is_file())

            md_text = md_file.read_text(encoding="utf-8")
            self.assertIn("# Waterfall Content OS — Local 4-Archetype Quality Benchmark Scorecard", md_text)
            for archetype in (
                "informational_blog",
                "landing_page_sales",
                "main_service_page",
                "technical_deep_dive",
            ):
                self.assertIn(f"`{archetype}`", md_text)

            for r in scorecard["results"]:
                self.assertEqual(r["status"], "PASS")
                self.assertTrue(r["seo_audit_passed"])
                self.assertTrue(r["draft_safe_verified"])
                self.assertFalse(r["auto_publish"])
                self.assertTrue(r["retired_schema_absent"])
                self.assertEqual(r["release_file_count"], 9)
                self.assertEqual(r["cross_contamination_leaks"], [])


if __name__ == "__main__":
    unittest.main()

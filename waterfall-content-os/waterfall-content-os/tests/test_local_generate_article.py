#!/usr/bin/env python3
"""
Unit + End-to-End tests for `scripts/local_generate_article.py`.

Verifies turnkey local PC execution (`--dry-run`) across two completely
different subjects (B2B SaaS FinOps + Healthcare Diagnostics) in both
single-article mode and `--batch-csv` multi-row batch mode.
"""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

WATERFALL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"
CLI_SCRIPT = SCRIPTS_DIR / "local_generate_article.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_generate_article as cli  # noqa: E402

EXPECTED_DELIVERABLE_FILES = (
    "article.html",
    "article.md",
    "seo_head.json",
    "schema_graph.json",
    "deliverable_bundle.json",
    "audit_and_score.json",
    "summary.json",
)


class TestLocalGenerateArticleUnit(unittest.TestCase):
    def test_slugify(self) -> None:
        self.assertEqual(
            cli.slugify("Kubernetes Cloud FinOps: Cost Allocation!"),
            "kubernetes-cloud-finops-cost-allocation",
        )
        self.assertEqual(cli.slugify("   ", fallback="custom"), "custom")

    def test_parse_topics_outcome(self) -> None:
        topic, outcome = cli.parse_topics_outcome(
            "Container cost attribution | Outcome: book a FinOps audit"
        )
        self.assertEqual(topic, "Container cost attribution")
        self.assertEqual(outcome, "book a FinOps audit")

        topic2, outcome2 = cli.parse_topics_outcome(
            "Rapid PCR workflow -> request clinical validation kit"
        )
        self.assertEqual(topic2, "Rapid PCR workflow")
        self.assertEqual(outcome2, "request clinical validation kit")

        topic3, outcome3 = cli.parse_topics_outcome("Standalone technical guide")
        self.assertEqual(topic3, "Standalone technical guide")
        self.assertEqual(outcome3, "")

    def test_arg_parser_defaults(self) -> None:
        parser = cli.build_arg_parser()
        args = parser.parse_args(["--keyword", "cloud finops"])
        self.assertEqual(args.keyword, "cloud finops")
        self.assertEqual(args.location, "Global")
        self.assertEqual(args.archetype, "informational_blog")
        self.assertFalse(args.dry_run)
        self.assertTrue(args.defer_media)
        self.assertEqual(args.cms_target, "all")
        self.assertIsNone(args.batch_csv)

        args_no_defer = parser.parse_args(
            ["--keyword", "cloud finops", "--no-defer-media", "--dry-run", "--cms-target", "wordpress"]
        )
        self.assertTrue(args_no_defer.dry_run)
        self.assertFalse(args_no_defer.defer_media)
        self.assertEqual(args_no_defer.cms_target, "wordpress")

    def test_main_requires_keyword_or_batch(self) -> None:
        buf = io.StringIO()
        with mock.patch("sys.stderr", buf):
            rc = cli.main(["--dry-run"])
        self.assertEqual(rc, 2)
        self.assertIn("--keyword", buf.getvalue())

    def test_main_requires_dry_run_or_endpoint(self) -> None:
        buf = io.StringIO()
        clean_env = {k: v for k, v in os.environ.items() if k != "LLM_PROXY_URL"}
        with mock.patch.dict(os.environ, clean_env, clear=True), mock.patch("sys.stderr", buf):
            rc = cli.main(["--keyword", "cloud finops"])
        self.assertEqual(rc, 2)
        self.assertIn("--dry-run", buf.getvalue())


class TestLocalGenerateArticleEndToEnd(unittest.TestCase):
    def _assert_deliverable_dir_valid(
        self,
        out_dir: Path,
        expected_keyword: str,
        expected_cms_targets: list[str],
        expected_domain_host: str,
    ) -> dict[str, object]:
        for fname in EXPECTED_DELIVERABLE_FILES:
            fpath = out_dir / fname
            self.assertTrue(fpath.exists(), f"Missing deliverable file: {fpath}")
            self.assertGreater(fpath.stat().st_size, 0, f"Empty deliverable file: {fpath}")

        html_text = (out_dir / "article.html").read_text(encoding="utf-8")
        self.assertIn("<!DOCTYPE html>", html_text)
        self.assertIn("<h1", html_text)
        self.assertIn("application/ld+json", html_text)
        self.assertIn("</html>", html_text)

        md_text = (out_dir / "article.md").read_text(encoding="utf-8")
        self.assertTrue(md_text.startswith("---\n"), "Markdown should start with YAML frontmatter")
        self.assertIn("# ", md_text)

        seo_head = json.loads((out_dir / "seo_head.json").read_text(encoding="utf-8"))
        self.assertTrue(seo_head.get("title"))
        self.assertTrue(seo_head.get("head_tags_html"))
        self.assertTrue(seo_head.get("content_sha256"))
        self.assertIn(expected_domain_host, seo_head.get("canonical_url", ""))

        schema_graph = json.loads((out_dir / "schema_graph.json").read_text(encoding="utf-8"))
        self.assertEqual(schema_graph.get("@context"), "https://schema.org")
        self.assertIsInstance(schema_graph.get("@graph"), list)
        self.assertGreater(len(schema_graph["@graph"]), 0)
        graph_str = json.dumps(schema_graph)
        self.assertNotIn('"@type": "FAQPage"', graph_str)
        self.assertNotIn('"@type": "HowTo"', graph_str)

        bundle = json.loads((out_dir / "deliverable_bundle.json").read_text(encoding="utf-8"))
        self.assertEqual(bundle.get("keyword"), expected_keyword)
        self.assertGreater(bundle.get("fields_count", 0), 20)
        cms_pack = bundle.get("cms_import_pack") or {}
        self.assertEqual(cms_pack.get("targets"), expected_cms_targets)
        for t in expected_cms_targets:
            self.assertIn(t, cms_pack.get("payloads", {}))

        audit = json.loads((out_dir / "audit_and_score.json").read_text(encoding="utf-8"))
        self.assertIn("html_seo_audit", audit)
        self.assertTrue(audit["html_seo_audit"].get("has_title"))
        self.assertTrue(audit["html_seo_audit"].get("has_json_ld"))
        self.assertEqual(audit["html_seo_audit"].get("h1_count"), 1)
        self.assertIn("masterpiece_score", audit)
        self.assertIsInstance(audit["masterpiece_score"].get("composite_score"), (int, float))
        self.assertGreater(audit["masterpiece_score"]["composite_score"], 0)
        self.assertEqual(audit.get("retired_schema_types_in_output"), [])

        summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary.get("status"), "PASS")
        self.assertEqual(summary.get("keyword"), expected_keyword)
        self.assertTrue(summary.get("dry_run"))

        return {
            "html": html_text,
            "md": md_text,
            "seo_head": seo_head,
            "schema_graph": schema_graph,
            "bundle": bundle,
            "audit": audit,
            "summary": summary,
        }

    def test_e2e_two_completely_different_subjects_cli(self) -> None:
        """Run CLI subprocess --dry-run on B2B SaaS FinOps + Healthcare Diagnostics."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            finops_dir = tmp / "b2b_finops"
            health_dir = tmp / "healthcare_diagnostics"

            # Subject 1: B2B SaaS FinOps
            finops_cmd = [
                sys.executable,
                str(CLI_SCRIPT),
                "--keyword",
                "kubernetes cloud finops cost allocation",
                "--location",
                "United States",
                "--site-base-url",
                "https://finopsledger.io",
                "--site-description",
                "B2B SaaS FinOps platform for multi-cluster Kubernetes unit economics and showback",
                "--topics-outcome",
                "Container cost attribution and idle cluster rightsizing | Outcome: book a 30-minute FinOps review",
                "--archetype",
                "technical_deep_dive",
                "--output-dir",
                str(finops_dir),
                "--dry-run",
                "--defer-media",
                "--cms-target",
                "nextjs",
            ]
            proc1 = subprocess.run(
                finops_cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
            self.assertEqual(
                proc1.returncode,
                0,
                f"FinOps CLI failed (rc={proc1.returncode}): stderr={proc1.stderr}\nstdout={proc1.stdout}",
            )
            stdout1 = json.loads(proc1.stdout)
            self.assertEqual(stdout1["mode"], "single")
            self.assertEqual(stdout1["status"], "PASS")
            self.assertTrue(stdout1["defer_media"])

            finops_data = self._assert_deliverable_dir_valid(
                finops_dir,
                expected_keyword="kubernetes cloud finops cost allocation",
                expected_cms_targets=["nextjs_app_router"],
                expected_domain_host="finopsledger.io",
            )

            # Subject 2: Healthcare Diagnostics
            health_cmd = [
                sys.executable,
                str(CLI_SCRIPT),
                "--keyword",
                "point of care molecular diagnostics workflow",
                "--location",
                "United Kingdom",
                "--site-base-url",
                "https://helixdiagnostics.co.uk",
                "--site-description",
                "Clinical molecular diagnostics manufacturer serving outpatient clinics and hospital laboratories",
                "--topics-outcome",
                "Rapid PCR turnaround time and CLIA-waived quality controls | Outcome: request a clinical validation kit",
                "--archetype",
                "landing_page_sales",
                "--output-dir",
                str(health_dir),
                "--dry-run",
                "--defer-media",
                "--cms-target",
                "all",
            ]
            proc2 = subprocess.run(
                health_cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
            self.assertEqual(
                proc2.returncode,
                0,
                f"Healthcare CLI failed (rc={proc2.returncode}): stderr={proc2.stderr}\nstdout={proc2.stdout}",
            )
            stdout2 = json.loads(proc2.stdout)
            self.assertEqual(stdout2["mode"], "single")
            self.assertEqual(stdout2["status"], "PASS")

            health_data = self._assert_deliverable_dir_valid(
                health_dir,
                expected_keyword="point of care molecular diagnostics workflow",
                expected_cms_targets=[
                    "wordpress_rest_v2",
                    "webflow_cms_v2",
                    "shopify_os2",
                    "nextjs_app_router",
                ],
                expected_domain_host="helixdiagnostics.co.uk",
            )

            # Subject-independence assertions
            finops_md_lower = str(finops_data["md"]).lower()
            health_md_lower = str(health_data["md"]).lower()
            self.assertIn("kubernetes", finops_md_lower)
            self.assertNotIn("molecular diagnostics", finops_md_lower)
            self.assertIn("molecular diagnostics", health_md_lower)
            self.assertNotIn("kubernetes", health_md_lower)
            self.assertNotEqual(
                finops_data["seo_head"]["content_sha256"],  # type: ignore[index]
                health_data["seo_head"]["content_sha256"],  # type: ignore[index]
            )
            self.assertNotEqual(
                finops_data["summary"]["slug"],  # type: ignore[index]
                health_data["summary"]["slug"],  # type: ignore[index]
            )

    def test_e2e_batch_csv_mode(self) -> None:
        """Run CLI in --batch-csv --dry-run mode across 2 different subjects."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            csv_path = tmp / "batch_subjects.csv"
            out_dir = tmp / "batch_out"

            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(
                [
                    "overall_site_description",
                    "content_type_profile",
                    "keyword",
                    "page_topics_and_outcome",
                    "location",
                    "site_base_url",
                ]
            )
            writer.writerow(
                [
                    "B2B SaaS FinOps platform for Kubernetes unit economics",
                    "informational_blog",
                    "kubernetes cloud finops benchmarks",
                    "Cluster showback and idle pod rightsizing | Outcome: subscribe to FinOps benchmarks",
                    "United States",
                    "https://finopsledger.io",
                ]
            )
            writer.writerow(
                [
                    "Clinical molecular diagnostics provider for outpatient clinics",
                    "main_service_page",
                    "outpatient molecular diagnostics assays",
                    "Rapid respiratory PCR panels and lab QA | Outcome: schedule a clinical demo",
                    "United Kingdom",
                    "https://helixdiagnostics.co.uk",
                ]
            )
            csv_path.write_text(buf.getvalue(), encoding="utf-8")

            cmd = [
                sys.executable,
                str(CLI_SCRIPT),
                "--batch-csv",
                str(csv_path),
                "--output-dir",
                str(out_dir),
                "--dry-run",
                "--defer-media",
                "--cms-target",
                "wordpress",
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=180,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Batch CLI failed (rc={proc.returncode}): stderr={proc.stderr}\nstdout={proc.stdout}",
            )
            batch_summary = json.loads(proc.stdout)
            self.assertEqual(batch_summary["mode"], "batch")
            self.assertEqual(batch_summary["status"], "PASS")
            self.assertEqual(batch_summary["row_count"], 2)
            self.assertEqual(batch_summary["passed_row_count"], 2)
            self.assertTrue((out_dir / "summary.json").exists())
            self.assertTrue((out_dir / "batch_export.csv").exists())
            self.assertTrue((out_dir / "batch_export.xlsx").exists())

            for row in batch_summary["rows"]:
                row_dir = Path(row["output_dir"])
                for fname in EXPECTED_DELIVERABLE_FILES:
                    self.assertTrue(
                        (row_dir / fname).exists(),
                        f"Missing {fname} in batch row dir {row_dir}",
                    )


class TestLocalSmokeDemoAndLaunchPack(unittest.TestCase):
    def test_smoke_demo_e2e_generates_and_verifies_two_showcase_articles(self) -> None:
        smoke_script = SCRIPTS_DIR / "local_smoke_demo.py"
        self.assertTrue(smoke_script.exists(), f"Missing smoke demo script: {smoke_script}")

        with tempfile.TemporaryDirectory(prefix="wf_smoke_demo_") as tmp:
            out_dir = Path(tmp) / "demo_out"
            cmd = [
                sys.executable,
                str(smoke_script),
                "--output-dir",
                str(out_dir),
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=180,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Smoke demo failed (rc={proc.returncode}): stderr={proc.stderr}\nstdout={proc.stdout}",
            )
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["status"], "PASS")
            self.assertEqual(summary["article_count"], 2)
            self.assertEqual(summary["passed_count"], 2)
            self.assertTrue(summary["distinct_content_hashes"])
            self.assertTrue((out_dir / "smoke_demo_summary.json").exists())

            for art in summary["articles"]:
                self.assertEqual(art["status"], "PASS")
                self.assertTrue(art["verification"]["verified"])
                self.assertEqual(art["verification"]["file_count"], len(EXPECTED_DELIVERABLE_FILES))
                art_dir = Path(art["output_dir"])
                for fname in EXPECTED_DELIVERABLE_FILES:
                    fpath = art_dir / fname
                    self.assertTrue(fpath.exists(), f"Missing {fname} in {art_dir}")
                    self.assertGreater(fpath.stat().st_size, 0)

    def test_smoke_demo_verify_deliverable_dir_catches_missing_files(self) -> None:
        import local_smoke_demo as smoke  # noqa: E402

        with tempfile.TemporaryDirectory(prefix="wf_smoke_missing_") as tmp:
            res = smoke.verify_deliverable_dir(Path(tmp), keyword="test keyword")
            self.assertFalse(res["verified"])
            self.assertTrue(any("Missing files" in e for e in res["errors"]))

    def test_windows_launcher_and_quickstart_present(self) -> None:
        launcher = WATERFALL_ROOT / "Start-WaterfallLocalStudio.ps1"
        quickstart = WATERFALL_ROOT / "docs" / "LOCAL_PC_QUICKSTART.md"
        self.assertTrue(launcher.exists(), f"Missing Windows launcher: {launcher}")
        self.assertTrue(quickstart.exists(), f"Missing quickstart doc: {quickstart}")

        ps_text = launcher.read_text(encoding="utf-8")
        for token in (
            "$Port = 8088",
            "$OpenBrowser",
            "$GenerateDemo",
            "$RunBenchmark",
            "run_local_waterfall_server.py",
            "local_smoke_demo.py",
            "local_quality_benchmark.py",
            "/health",
            "/v2/studio",
            "/v2/local-config",
            "/v2/local-graphs",
        ):
            self.assertIn(token, ps_text, f"Launcher missing expected token: {token}")

        md_text = quickstart.read_text(encoding="utf-8")
        for token in (
            "Start-WaterfallLocalStudio.ps1",
            "-RunBenchmark",
            ".env.local",
            "local_generate_article.py",
            "local_smoke_demo.py",
            "local_cms_exporter.py",
            "local_quality_benchmark.py",
            "run_local_langflow_article_graph.py",
            "run_local_council_graph.py",
            "run_local_all_graphs_smoke.py",
            "/v2/local-config",
            "/v2/local-providers",
            "/v2/local-graphs",
        ):
            self.assertIn(token, md_text, f"Quickstart doc missing expected token: {token}")


if __name__ == "__main__":
    unittest.main()

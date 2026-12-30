#!/usr/bin/env python3
"""
Unit + End-to-End tests for `scripts/local_cms_exporter.py`.

Verifies single-article and multi-article batch CMS & Site Release Pack export,
draft-safe invariants (zero auto-publish), valid XML sitemap, robots.txt,
llms.txt, hub-and-spoke interlinking graph, SHA-256 manifest, and fail-closed
rejection of incomplete or retired-schema inputs.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

WATERFALL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"
EXPORTER_SCRIPT = SCRIPTS_DIR / "local_cms_exporter.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_cms_exporter as exporter  # noqa: E402


def _write_synthetic_article_dir(
    article_dir: Path,
    *,
    slug: str,
    keyword: str,
    title: str,
    description: str,
    canonical_url: str,
    archetype: str = "informational_blog",
    schema_graph: dict | None = None,
) -> None:
    article_dir.mkdir(parents=True, exist_ok=True)
    graph = schema_graph or {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Article",
                "headline": title,
                "url": canonical_url,
            }
        ],
    }
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{canonical_url}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(graph)}</script>
</head>
<body>
<main>
  <h1>{title}</h1>
  <h2>Overview</h2>
  <p>Detailed practitioner guide covering {keyword} with verified benchmarks and concrete trade-offs.</p>
</main>
</body>
</html>
"""
    md_doc = f"""---
title: "{title}"
slug: "{slug}"
---

# {title}

## Overview

Detailed practitioner guide covering {keyword} with verified benchmarks and concrete trade-offs.
"""
    (article_dir / "article.html").write_text(html_doc, encoding="utf-8")
    (article_dir / "article.md").write_text(md_doc, encoding="utf-8")
    (article_dir / "seo_head.json").write_text(
        json.dumps(
            {
                "title": title,
                "description": description,
                "canonical_url": canonical_url,
                "slug": slug,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (article_dir / "schema_graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")
    (article_dir / "audit_and_score.json").write_text(
        json.dumps(
            {
                "masterpiece_score": {"composite_score": 96.5, "tier": "MASTERPIECE"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (article_dir / "summary.json").write_text(
        json.dumps(
            {
                "status": "PASS",
                "keyword": keyword,
                "archetype": archetype,
                "slug": slug,
                "seo_title": title,
                "canonical_url": canonical_url,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


class TestLocalCMSExporter(unittest.TestCase):
    def test_single_article_release_pack_cli_and_draft_safety(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_cms_single_") as tmp:
            tmp_path = Path(tmp)
            article_dir = tmp_path / "finops_article"
            out_dir = tmp_path / "release_pack"

            _write_synthetic_article_dir(
                article_dir,
                slug="kubernetes-finops-cost-allocation",
                keyword="kubernetes finops cost allocation",
                title="Kubernetes FinOps Cost Allocation Architecture",
                description="Namespace chargeback and GPU telemetry guide for platform teams.",
                canonical_url="https://finops.cloudledger.io/kubernetes-finops-cost-allocation",
                archetype="technical_deep_dive",
            )

            proc = subprocess.run(
                [
                    sys.executable,
                    str(EXPORTER_SCRIPT),
                    "--input-dir",
                    str(article_dir),
                    "--output-dir",
                    str(out_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"CLI failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
            manifest = json.loads(proc.stdout)
            self.assertEqual(manifest["status"], "PASS")
            self.assertEqual(manifest["mode"], "single")
            self.assertFalse(manifest["auto_publish"])
            self.assertTrue(manifest["draft_safe_verified"])
            self.assertTrue(manifest["retired_schema_absent"])
            self.assertEqual(manifest["article_count"], 1)

            for fname in exporter.RELEASE_PACK_FILES:
                fpath = out_dir / fname
                self.assertTrue(fpath.exists(), f"Missing release pack file: {fname}")
                self.assertGreater(fpath.stat().st_size, 0, f"Empty release pack file: {fname}")

            # Verify draft-safe CMS payloads
            wp = json.loads((out_dir / "wordpress_post.json").read_text(encoding="utf-8"))
            self.assertEqual(wp["status"], "draft")
            self.assertEqual(wp["slug"], "kubernetes-finops-cost-allocation")

            wf = json.loads((out_dir / "webflow_item.json").read_text(encoding="utf-8"))
            self.assertTrue(wf["isDraft"])
            self.assertFalse(wf["isArchived"])

            sh = json.loads((out_dir / "shopify_article.json").read_text(encoding="utf-8"))
            self.assertFalse(sh["published"])

            mdx = (out_dir / "nextjs_page.mdx").read_text(encoding="utf-8")
            self.assertTrue(mdx.startswith("---\n"))
            self.assertIn("draft: true", mdx)
            self.assertEqual(mdx.count("---"), 2, "MDX should have exactly one YAML frontmatter block")

            # Verify valid XML sitemap, robots.txt, llms.txt, and SHA-256 manifest
            root = ET.fromstring((out_dir / "sitemap.xml").read_text(encoding="utf-8"))
            self.assertTrue(root.tag.endswith("urlset"))
            self.assertIn("https://finops.cloudledger.io/kubernetes-finops-cost-allocation", (out_dir / "sitemap.xml").read_text(encoding="utf-8"))

            robots = (out_dir / "robots.txt").read_text(encoding="utf-8")
            self.assertIn("Sitemap: https://finops.cloudledger.io/sitemap.xml", robots)

            llms = (out_dir / "llms.txt").read_text(encoding="utf-8")
            self.assertIn("Kubernetes FinOps Cost Allocation Architecture", llms)
            self.assertIn("https://finops.cloudledger.io/kubernetes-finops-cost-allocation", llms)

            for fmeta in manifest["files"]:
                raw = Path(fmeta["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), fmeta["sha256"])

    def test_multi_article_batch_release_pack_and_interlinking_graph(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_cms_batch_") as tmp:
            tmp_path = Path(tmp)
            batch_dir = tmp_path / "batch_in"
            out_dir = tmp_path / "batch_release"

            _write_synthetic_article_dir(
                batch_dir / "01_finops",
                slug="kubernetes-finops-cost-allocation",
                keyword="kubernetes finops cost allocation",
                title="Kubernetes FinOps Cost Allocation",
                description="FinOps cost allocation deep dive.",
                canonical_url="https://finops.cloudledger.io/kubernetes-finops-cost-allocation",
                archetype="technical_deep_dive",
            )
            _write_synthetic_article_dir(
                batch_dir / "02_platform",
                slug="cloud-cost-optimization-platform",
                keyword="cloud cost optimization platform",
                title="Cloud Cost Optimization Platform",
                description="Enterprise cloud cost optimization landing page.",
                canonical_url="https://finops.cloudledger.io/cloud-cost-optimization-platform",
                archetype="main_service_page",
            )

            manifest = exporter.export_local_cms_release_pack(
                input_dir=batch_dir,
                output_dir=out_dir,
            )
            self.assertEqual(manifest["mode"], "batch")
            self.assertEqual(manifest["article_count"], 2)
            self.assertFalse(manifest["auto_publish"])

            # Check root files + per-article files
            for fname in exporter.RELEASE_PACK_FILES:
                self.assertTrue((out_dir / fname).exists())
            for slug in ("kubernetes-finops-cost-allocation", "cloud-cost-optimization-platform"):
                self.assertTrue((out_dir / "articles" / slug / "wordpress_post.json").exists())
                self.assertTrue((out_dir / "articles" / slug / "nextjs_page.mdx").exists())

            graph = json.loads((out_dir / "interlinking_graph.json").read_text(encoding="utf-8"))
            self.assertEqual(graph["node_count"], 2)
            self.assertEqual(graph["edge_count"], 2)
            relations = {e["relation"] for e in graph["edges"]}
            self.assertEqual(relations, {"spoke_to_pillar", "pillar_to_spoke"})

    def test_fail_closed_on_missing_files_or_retired_schema(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_cms_fail_") as tmp:
            tmp_path = Path(tmp)

            # 1. Empty directory fails closed
            empty_dir = tmp_path / "empty"
            empty_dir.mkdir()
            with self.assertRaises(exporter.ReleasePackValidationError):
                exporter.export_local_cms_release_pack(input_dir=empty_dir, output_dir=tmp_path / "out1")

            # 2. Retired FAQPage schema fails closed
            bad_schema_dir = tmp_path / "bad_schema"
            _write_synthetic_article_dir(
                bad_schema_dir,
                slug="retired-schema-test",
                keyword="retired schema test",
                title="Retired Schema Test",
                description="Should fail closed.",
                canonical_url="https://finops.cloudledger.io/retired-schema-test",
                schema_graph={"@context": "https://schema.org", "@graph": [{"@type": "FAQPage"}]},
            )
            with self.assertRaises(exporter.ReleasePackValidationError) as ctx:
                exporter.export_local_cms_release_pack(input_dir=bad_schema_dir, output_dir=tmp_path / "out2")
            self.assertIn("FAQPage", str(ctx.exception))

            # 3. CLI returns exit code 2 with clean JSON error
            proc = subprocess.run(
                [sys.executable, str(EXPORTER_SCRIPT), "--input-dir", str(bad_schema_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            err = json.loads(proc.stderr)
            self.assertEqual(err["status"], "ERROR")
            self.assertIn("FAQPage", err["error"])


if __name__ == "__main__":
    unittest.main()
